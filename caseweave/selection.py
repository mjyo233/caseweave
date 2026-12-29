"""Deterministic, dependency-aware D2 selection over frozen snapshots only."""
from collections import Counter
from itertools import combinations, zip_longest
from pathlib import PurePosixPath

from .core import require

ROLES = ("identity", "interpretation", "normal", "abnormal", "counter", "checks")


def material_coverage(state, sent=None):
    """Check for excerpts, not semantic completeness. Never reopen project files."""
    names = state.get("requested_materials", [])
    if not names:
        return []
    paths = {i: str(PurePosixPath(s["ref"]["file"])) for i, s in enumerate(state["sources"], 1)}
    rows = []
    for name in names:
        ids = {i for i, path in paths.items()
               if (path.startswith(name) if name.endswith("/") else path == name)}
        status = "unrecorded"
        if ids:
            status = "recorded" if sent is None else ("sent" if ids.intersection(sent) else "unsent")
        rows.append(dict(path=name, status=status))
    return rows


def material_notice(rows):
    counts = Counter(row["status"] for row in rows)
    if not (counts["unrecorded"] or counts["unsent"]):
        return ""
    return (f"点名材料中 {counts['unrecorded']} 项未取证，{counts['unsent']} 项已取证但未送审。"
            "已声明依赖的覆盖情况不能证明材料完整。")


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


def remap(pivots, mapping, indices, version=2):
    """Keep local IDs out of the prompt. An incomplete role is never silently dropped."""
    checks = {index+1: pos for pos, index in enumerate(indices, 1)}
    result, gaps = [], []
    for n, pivot in enumerate(pivots, 1):
        view = dict(pivot, refs=list(dict.fromkeys(mapping[i] for i in pivot["refs"])))
        if version == 3 and not pivot.get("dependencies"):
            gaps.append(dict(pivot=n, role="dependencies", reason="undeclared"))
        if "dependencies" in pivot:
            view["dependencies"] = {}
            for role, ids in pivot["dependencies"].items():
                table = checks if role == "checks" else mapping
                view["dependencies"][role] = list(dict.fromkeys(table[i] for i in ids if i in table))
                if not ids or any(i not in table for i in ids):
                    gaps.append(dict(pivot=n, role=role, reason="budget" if ids else "missing"))
        result.append(view)
    return result, gaps


def coverage(state, selection_meta):
    """Local receipt only. Never add these original IDs to the reviewer prompt.

    Rebuild against the actual frozen selection, including older packets. A
    missing declaration stays unknown even if all local excerpts happened to fit.
    """
    steps = state.get("steps", {})
    checks = steps.get("trace", {}).get("checks", [])
    pivots = steps.get("synthesis", {}).get("pivots", [])
    if not selection_meta or not selection_meta.get("source_ids"):
        return [dict(pivot=n, status="unavailable", refs=[], dependencies={}, undeclared_roles=[],
                     gaps=[dict(pivot=n, role="selection", reason="unavailable")],
                     next="无冻结选证映射，无法判定送审覆盖。请核对原简报。")
                for n in range(1, len(pivots)+1)]
    sent = {i: n for n, i in enumerate(selection_meta.get("source_ids", []), 1)}
    calculations = {i: n for n, i in enumerate(selection_meta.get("check_ids", []), 1)}
    aliases = selection_meta.get("covered_by", {})

    def source(i):
        parent = aliases.get(str(i))
        return dict(source_id=i, packet_id=sent.get(parent or i), covered_by=parent)

    def check(i):
        return dict(check_id=i, packet_id=calculations.get(i),
                    inputs=[source(arg[0]) for arg in checks[i-1]["args"]])

    rows = []
    for n, pivot in enumerate(pivots, 1):
        declared = pivot.get("dependencies", {})
        refs = [source(i) for i in pivot["refs"]]
        roles = {role: [check(i) if role == "checks" else source(i) for i in ids]
                 for role, ids in declared.items()}
        gaps = []
        if not declared:
            gaps.append(dict(pivot=n, role="dependencies", reason="undeclared"))
        for role, entries in [("refs", refs), *roles.items()]:
            if not entries:
                gaps.append(dict(pivot=n, role=role, reason="missing"))
            elif any(not e["packet_id"] or any(not a["packet_id"] for a in e.get("inputs", []))
                     for e in entries):
                gaps.append(dict(pivot=n, role=role, reason="budget"))
        reasons = {gap["reason"] for gap in gaps}
        hints = []
        if "undeclared" in reasons:
            hints.append("依赖未声明，覆盖情况未知，先核对命题需要的材料和计算。")
        if "missing" in reasons:
            hints.append("本地声明缺证，核对能否取得原文，不可得时保留未决。")
        if "budget" in reasons:
            hints.append("本地已有未送审项，按原编号核对，勿将送审缺口视作本地缺证。")
        rows.append(dict(pivot=n, refs=refs, dependencies=roles, gaps=gaps,
                         undeclared_roles=[role for role in ROLES if role not in declared],
                         status="undeclared" if not declared else "partial" if gaps else "declared_covered",
                         next="".join(hints) or "已覆盖声明的依赖，仍需核对命题前提与反例。"))
    return rows


def _bundles(pivots, operands):
    """Try subsets of at most three complete declarations, largest count first."""
    groups = []
    for pivot in pivots:
        roles = pivot.get("dependencies")
        if not roles or not all(roles.values()):
            continue  # missing local evidence: try the available parts later
        ids = {i for role, values in roles.items() if role != "checks" for i in values}
        indices = {i-1 for i in roles.get("checks", [])}
        for j in indices:
            ids.update(operands[j])
        groups.append((ids, indices))
    for size in range(len(groups), 0, -1):
        for group in combinations(groups, size):
            indices = set().union(*(row[1] for row in group))
            if len(indices) <= 6:
                yield set().union(*(row[0] for row in group)), sorted(indices)


def select(state, build):
    version = state.get("selection_version", 2)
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

    if version == 3:
        # Keep all mandatory refs. Before taking isolated excerpts, maximize
        # the number of fully declared questions we can send in one packet.
        # The build callback enforces the final serialized prompt limit too.
        for ids, indices in _bundles(pivots, operands):
            add(ids, indices)
            if prompt:
                break
    if not prompt:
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
    _, gaps = remap(pivots, mapping, chosen, version=version)
    meta = dict(version=version, source_ids=order, check_ids=[j+1 for j in chosen],
                local_sources=len(sources), local_checks=len(checks),
                covered_by={str(i): j for i, j in aliases.items() if i != j}, gaps=gaps)
    if version == 3:
        meta["coverage"] = coverage(state, meta)
    if state.get("requested_materials"):
        meta["material_coverage"] = material_coverage(state, order)
    return prompt, meta
