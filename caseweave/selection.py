"""Deterministic, dependency-aware D2 selection over frozen snapshots only."""
from collections import Counter
from itertools import zip_longest

from .core import require

ROLES = ("identity", "interpretation", "normal", "abnormal", "counter", "checks")


def validate(dependencies, sources, checks):
    require(isinstance(dependencies, dict) and set(dependencies) <= set(ROLES),
            "dependencies 仅支持 " + ", ".join(ROLES))
    for role, ids in dependencies.items():
        limit = checks if role == "checks" else sources
        require(isinstance(ids, list) and all(type(i) is int and 1 <= i <= limit for i in ids)
                and len(ids) == len(set(ids)),
                f"dependencies.{role} 需不重复的编号数组（1–{limit}），缺证填 []")


def _coverage(sources):
    """Same path and range alone cannot establish that two snapshots agree."""
    lines = [s["block"].split("\n")[1:] for s in sources]
    parents = {}
    for i, source in enumerate(sources, 1):
        ref = source["ref"]
        parents[i] = []
        for j, other in enumerate(sources, 1):
            outer = other["ref"]
            if ref["file"] != outer["file"]:
                continue
            start = ref["start"] - outer["start"]
            if (start >= 0 and ref["end"] <= outer["end"]
                    and lines[i-1] == lines[j-1][start:start + len(lines[i-1])]):
                parents[i].append(j)
        # Only use containers which are themselves selected. Never widen a
        # mandatory excerpt to a larger unselected block during deduplication.
        parents[i].sort(key=lambda j: (-len(lines[j-1]), j))
    return parents


def remap(pivots, mapping, indices):
    """Keep local IDs out of the prompt. An incomplete role is never silently dropped."""
    checks = {index+1: pos for pos, index in enumerate(indices, 1)}
    result, gaps = [], []
    for n, pivot in enumerate(pivots, 1):
        view = dict(pivot, refs=list(dict.fromkeys(mapping[i] for i in pivot["refs"])))
        if "dependencies" in pivot:
            view["dependencies"] = {}
            for role, ids in pivot["dependencies"].items():
                table = checks if role == "checks" else mapping
                view["dependencies"][role] = list(dict.fromkeys(table[i] for i in ids if i in table))
                if not ids or any(i not in table for i in ids):
                    gaps.append(dict(pivot=n, role=role, reason="budget" if ids else "missing"))
        result.append(view)
    return result, gaps


def select(state, build):
    steps = state["steps"]
    sources = state["sources"]
    pivots = steps["synthesis"]["pivots"]
    checks = steps["trace"]["checks"]
    operands = [{a[0] for a in check["args"]} for check in checks]
    parents = _coverage(sources)
    selected = {i for p in pivots for i in p["refs"]}
    chosen = []
    prompt = None
    aliases = {}

    def add(ids, indices):
        nonlocal selected, chosen, prompt, aliases
        if prompt and ids <= aliases.keys() and indices == chosen:
            return
        trial = selected | ids
        # Each source maps to the largest selected agreeing snapshot.
        covers = {i: next(j for j in parents[i] if j in trial)
                  for i in trial}
        retained = set(covers.values())
        if len(retained) > 24 or sum(len(sources[i-1]["block"]) for i in retained) > 16000:
            return
        covers = {i: next(j for j in group if j in retained)
                  for i, group in parents.items() if any(j in retained for j in group)}
        candidate = build(retained, indices, covers)
        if candidate:
            prompt, selected, chosen, aliases = candidate, retained, indices, covers

    def add_check(j):
        if len(chosen) < 6 and j not in chosen:
            add(operands[j], sorted([*chosen, j]))

    add(selected, [])
    require(prompt, "问题、命题或必需原文超出 D2 预算，请精简命题或缩小 pivots.refs；本地证据仍保留")

    # Give every declared dependency a first turn before taking another
    # excerpt for the same question and role. A calculation travels atomically
    # with both operands. Direct pivot refs are never sacrificed.
    queues = [(role, p["dependencies"][role]) for role in ROLES for p in pivots
              if role in p.get("dependencies", {})]
    for batch in zip_longest(*(ids for _, ids in queues)):
        for (role, _), i in zip(queues, batch):
            if i is not None:
                if role == "checks":
                    add_check(i-1)
                else:
                    add({i}, chosen)

    boundary = steps["trace"].get("boundary", {})
    for pair in zip_longest(boundary.get("last_good", []), boundary.get("first_bad", [])):
        add({i for i in pair if i is not None}, chosen)
    # Favor arithmetic already supported by the packet.
    for j in sorted(range(len(checks)), key=lambda k: len(operands[k] - aliases.keys())):
        add_check(j)
    # Infer context for unannotated questions from co-citations. Weight each
    # group by distinct D2 excerpts already present (not repeated local
    # aliases). Never include the local diagnoses/rankings themselves.
    groups = [row["refs"] for row in steps["observe"].get("materials", [])]
    groups.extend(row["refs"] for row in steps["synthesis"].get("rca", []))
    scores = Counter()
    for group in [*groups, *operands]:
        weight = len({aliases[i] for i in group if i in aliases})
        for i in group:
            scores[i] += weight
    for i in sorted(scores, key=lambda k: (-scores[k], len(sources[k-1]["block"]), k)):
        if scores[i] and i not in aliases:
            add({i}, chosen)
    # Finally prefer candidate counterexamples and observations to arbitrary
    # local files. Keep unrelated sources out, even if space remains.
    groups = [steps[phase].get("ids", []) for phase in ("challenge", "trace", "observe")]
    for batch in zip_longest(*groups):
        for i in batch:
            if i is not None and i not in aliases:
                add({i}, chosen)

    order = sorted(selected)
    mapping = {i: order.index(parent)+1 for i, parent in aliases.items()}
    _, gaps = remap(pivots, mapping, chosen)
    return prompt, dict(version=2, source_ids=order, check_ids=[j+1 for j in chosen],
                        local_sources=len(sources), local_checks=len(checks),
                        covered_by={str(i): j for i, j in aliases.items() if i != j}, gaps=gaps)
