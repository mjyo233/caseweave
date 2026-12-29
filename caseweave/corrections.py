"""One human-confirmed correction to local decision labels. No client or review dispatch."""
from pathlib import Path
import secrets
import time

from . import assessment, delivery, flow, handoff, quick, routing
from .core import now, require


def _preview(book, c, cfg, args):
    project = cfg["project"]
    key = routing.binding(c, cfg)
    root = c.execute("SELECT root FROM projects WHERE name=?", (project,)).fetchone()
    require(root and root[0] == cfg["root"] == str(Path(root[0]).resolve(strict=True)), "工程目录已变化")
    state = handoff.metadata(c, key)
    state.pop("kind", None)
    saved = delivery.read(c, key, project)
    amendment = state.get("amendment")
    require(saved["status"] == "revised" and amendment and amendment.get("structured")
            and state.get("protocol_version") == assessment.VERSION, "需要已验收的结构化修订")
    require("decision_correction" not in amendment, "该调查已更正一次，不可重复更正")
    require(set(args) == {"revision","changes"} and type(args["revision"]) is int
            and args["revision"] == state["revision"] == amendment["base_revision"] + 1,
            "核对当前 revision 和 changes，禁止重放旧版本")
    review, meta = flow.review_context(book, c, project, key, state)
    require(meta.get("source_revision") == amendment["base_revision"]
            and meta.get("protocol_version") == assessment.VERSION
            and amendment["verdicts"] == flow.local_verdicts(meta)
            and (review["prompt"], meta["selection"]) == flow.select_packet(review["question"], state),
            "原 D2 关联或冻结简报已改变")
    changes = args["changes"]
    positions = [dict(x) for x in amendment["decisions"]]
    require(isinstance(changes, list) and 1 <= len(changes) <= len(positions) <= 3,
            "一次列出全部待更正题目，最多三题")
    rows, seen = [], set()
    for change in changes:
        require(isinstance(change, dict) and set(change) == {"id", "previous", "decision"},
                "每项只允许 id、previous、decision，不能更改报告、理由或引用")
        i = change["id"]
        require(type(i) is int and 1 <= i <= len(positions) and i not in seen, "题号越界或重复")
        seen.add(i)
        current = positions[i-1]
        comparison = saved["reconciliation"][i-1]
        require(comparison["claim"] and comparison["decision"] and comparison["review"],
                "只能更正已有明确命题和有效逐题判断的记录")
        require(current["decision"] == change["previous"] and change["decision"] != change["previous"],
                "原取舍不符或没有变动")
        current["decision"] = change["decision"]
        rows.append(dict(**change, claim=quick.display(comparison["claim"]["statement"]),
                         review=comparison["review"]["status"]))
    assessment.validate_decision_rows(positions, state, meta)
    card = dict(project=project, issue=state["issue"], investigation=key, ticket=state["ticket"],
                revision=state["revision"], rows=rows)
    return card, state, positions


def handle(book, cfg, args, receive, emit):
    """Release the SQLite lock for native consent, then recheck under the writer lock."""
    try:
        with book.tx() as c:
            preview, original, _ = _preview(book, c, cfg, args)
        nonce = secrets.token_hex(16)
        expires = time.monotonic() + 200
        emit(dict(status="correction_preview", nonce=nonce, **preview))
        choice = receive()
        if time.monotonic() > expires or choice != {"nonce": nonce, "choice": "correct"}:
            return dict(status="cancelled", action="未确认，保留原取舍，不自动重试。")
        with book.tx() as c:
            current, state, positions = _preview(book, c, cfg, args)
            require(current == preview and state == original, "确认期间调查已变化")
            key = current["investigation"]
            record = dict(base_revision=state["revision"], changes=args["changes"],
                          ticket=state["ticket"], at=now())
            state["amendment"].update(decisions=positions, decision_correction=record)
            state["revision"] += 1
            c.execute("UPDATE packets SET metadata=? WHERE id=?", (flow.dump(state), key))
            book.event(c, key, "本机用户", "更正原命题取舍", flow.dump(record))
            saved = delivery.read(c, key, cfg["project"])
            return dict(status="corrected", revision=state["revision"], investigation=key,
                        decision_correction=record,
                        reconciliation_summary=[dict(pivot=r["pivot"], status=r["status"],
                            review=(r["review"] or {}).get("status"),
                            decision=(r["decision"] or {}).get("decision")) for r in saved["reconciliation"]],
                        action="交付更正后的取舍及剩余分歧。保留原稿，未发起复审，不再更正。")
    except routing.RouteError:
        raise
    except ValueError as exc:
        return dict(status="correction_blocked", action=str(exc) + "。未更正，停止并核对原工单。")
