"""No model access. Exercise the same selection path as review and replay."""
from copy import deepcopy
import json
import unittest

from caseweave import flow


def snippet(name, start, *lines):
    end = start + len(lines) - 1
    return dict(ref=dict(file=name, start=start, end=end, anchor=lines[0]),
                block=f"{name}:{start}-{end}\n" + "\n".join(
                    f"{n} | {line}" for n, line in enumerate(lines, start)))


def packet(sources, refs, deps=None):
    pivot = dict(question="Same transfer?", if_false="Cannot order the records", refs=refs)
    if deps is not None:
        pivot["dependencies"] = deps
    steps = dict(observe=dict(ids=[]), trace=dict(checks=[]), challenge=dict(ids=[]),
                 synthesis=dict(no_claim="literal timestamps", pivots=[pivot]))
    return dict(selection_version=2, protocol_version=4, sources=sources, steps=steps)


def render(state):
    prompt, selection = flow.select_packet("Latency?", state)
    assert len(prompt) <= 24000
    return json.loads(prompt.split("\n\n")[3]), selection


class Selection(unittest.TestCase):
    def test_covered_ref_and_numeric_operand_remap_preserving_frozen_v1(self):
        state = packet([snippet("request.txt", 2, "time=12"),
                        snippet("response.txt", 1, "time=15"),
                        snippet("request.txt", 1, "order=42", "time=12", "EUR")], [1, 3])
        state["steps"]["trace"]["checks"] = [
            dict(op="sub", args=[[2, 1, "15"], [1, 2, "12"]], result=3)]
        legacy = deepcopy(state)
        legacy.pop("selection_version")
        body, sel = render(legacy)
        self.assertEqual(sel, dict(source_ids=[1, 2, 3], check_ids=[1],
                                   local_sources=3, local_checks=1))
        self.assertEqual(body["pivots"][0]["refs"], [1, 3])
        state["steps"]["synthesis"]["pivots"][0]["dependencies"] = {
            "identity": [3, 1], "counter": [], "checks": [1]}
        frozen = deepcopy(state)
        body, sel = render(state)
        self.assertEqual(state, frozen)
        self.assertEqual(sel["source_ids"], [2, 3])
        self.assertEqual(sel["covered_by"], {"1": 3})
        self.assertEqual(body["pivots"][0]["refs"], [2])
        self.assertEqual(body["pivots"][0]["dependencies"]["identity"], [2])
        self.assertEqual(body["checks"][0]["args"], [[1, 1, "15"], [2, 2, "12"]])
        self.assertEqual(body["gaps"], [dict(pivot=1, role="counter", reason="missing")])
        self.assertEqual(sel["gaps"], body["gaps"])
        self.assertEqual(render(json.loads(json.dumps(state))), (body, sel))

    def test_disagreeing_overlaps_and_other_files_do_not_alias(self):
        state = packet([snippet("a", 2, "time=12"), snippet("a", 1, "order=42", "time=13"),
                        snippet("b", 2, "time=12"), snippet("a", 1, "secret", "time=12")],
                       [1, 2, 3])
        body, sel = render(state)
        self.assertEqual(sel["source_ids"], [1, 2, 3])
        self.assertEqual(sel["covered_by"], {})
        self.assertNotIn("secret", str(body))

    def test_budget_gaps_and_fairness(self):
        state = packet([snippet("file", i, f"time={i}") for i in range(1, 30)],
                       list(range(1, 23)), {"identity": [26, 27], "checks": [1]})
        state["steps"]["synthesis"]["pivots"].append(
            dict(question="Clock?", if_false="Unknown", refs=[2], dependencies={"identity": [29]}))
        state["steps"]["trace"]["checks"] = [
            dict(op="eq", args=[[1, 1, "1"], [25, 25, "25"]], result=False)]
        body, sel = render(state)
        self.assertEqual(sel["source_ids"], [*range(1, 23), 26, 29])
        self.assertEqual(body["checks"], [])
        self.assertEqual(body["gaps"], [dict(pivot=1, role=role, reason="budget")
                                        for role in ("identity", "checks")])
        self.assertEqual(body["pivots"][1]["dependencies"]["identity"], [24])

    def test_context_above_filler_and_late_check(self):
        state = packet([snippet("file", i, f"time={i}") for i in range(1, 41)],
                       [1], {"interpretation": [40], "checks": [8]})
        steps = state["steps"]
        steps["observe"]["ids"] = list(range(1, 41))
        steps["observe"]["materials"] = [dict(refs=[1, 39], basis="private")]
        steps["synthesis"]["rca"] = [dict(refs=[1, 38], finding="private")]
        steps["trace"]["checks"] = [
            dict(op="sub", args=[[i, i, str(i)], [1, 1, "1"]], result=i-1) for i in range(2, 10)]
        steps["trace"]["boundary"] = dict(last_good=[36], first_bad=[37])
        body, sel = render(state)
        self.assertEqual(len(body["sources"]), 24)
        self.assertTrue({36, 37, 38, 39, 40} <= set(sel["source_ids"]))
        self.assertNotIn("private", str(body))
        self.assertEqual(sel["check_ids"], [1, 2, 3, 4, 5, 8])
        self.assertEqual(body["pivots"][0]["dependencies"]["checks"], [6])

    def test_source_character_budget_and_invalid_dependencies(self):
        sources = [snippet("a", 1, "a" * 10000), snippet("b", 1, "b" * 6000)]
        for deps in (None, [], {"other": []}, {"normal": [3]}, {"checks": [1]},
                     {"identity": [True]}, {"normal": [1, 1]}):
            state = packet(sources, [1])
            state["steps"]["synthesis"]["pivots"][0]["dependencies"] = deps
            with self.subTest(deps=deps), self.assertRaises(ValueError):
                render(state)
        with self.assertRaises(ValueError):
            render(packet(sources, [1, 2]))
        body, sel = render(packet(sources, [1], dict(counter=[2])))
        self.assertEqual(sel["source_ids"], [1])
        self.assertEqual(body["gaps"][0]["reason"], "budget")

    def test_gap_survives_approval_preview_and_restart_without_dispatch(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from caseweave import dsh
        from caseweave.core import Book
        from test_flow import OBS, TRACE, CHALLENGE, FINAL

        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "trial"
            root.mkdir()
            source = root / "trial.csv"
            source.write_text("time=0x10\ntime=0.5\n")
            book = Book(root.parent / "db")
            book.register("demo", root)
            flow.start(book, "demo", "clock", "Timing?")
            pivot = dict(FINAL["pivots"][0], dependencies={"identity": [1], "counter": [], "checks": [1]})
            for i, data in enumerate([OBS, TRACE, CHALLENGE, dict(FINAL, pivots=[pivot])]):
                entry = flow.advance(book, "demo", "clock", i, data)
                self.assertTrue(entry["accepted"])
            source.unlink()
            gaps = [dict(pivot=1, role="counter", reason="missing")]
            self.assertEqual(entry["selection_gaps"], gaps)
            self.assertEqual(flow.start(book, "demo", "clock", "")["selection_gaps"], gaps)
            with book.tx() as c:
                row = book.get(c, entry["ticket"], "demo")
                card = dsh.inspect(book, c, row, dict(project="demo", root=str(root)))
            self.assertEqual(card["selection_gaps"], gaps)
            ticket = book.detail(entry["ticket"])
            self.assertEqual((ticket["status"], ticket["attempts"]), ("pending", []))
