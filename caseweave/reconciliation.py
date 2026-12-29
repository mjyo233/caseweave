"""Compare explicit positions on the same proposition. Never infer truth from prose."""
from . import assessment, selection


def _decision(source, index, count, sent, *, draft_id=None):
    """Rejected submissions are untrusted, including their IDs and extra fields."""
    rows = source.get("decisions") if source else None
    if not isinstance(rows, list) or len(rows) < index:
        return None
    row = rows[index-1]
    if (not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] != index
            or sum(isinstance(item, dict) and item.get("id") == index for item in rows) != 1
            or row.get("decision") not in ("accept", "reject", "unresolved")
            or not assessment.text(row.get("reason"))):
        return None
    try:
        assessment.refs(row.get("refs"), count, empty=row["decision"] == "unresolved")
    except ValueError:
        return None
    view = {k: row[k] for k in ("decision", "reason", "refs")}
    view["unsent_refs"] = sorted(set(row["refs"]) - sent) if sent is not None else None
    if draft_id is not None:
        view.update(draft_id=draft_id, accepted=False)
    elif "fact_refs" in row:
        view["fact_refs"] = row["fact_refs"]
    return view


def _status(done, claim, review, decision):
    if not done:
        return "awaiting_review", "保留本地报告。当前没有已完成的复审，不自动派发。"
    if review is None:
        return "unstructured", "核对复审原文和格式，无法取得有效的逐题判断，保持未决。"
    if not claim:
        return "no_claim", "未登记明确命题，核对问题和原文，不推断双方立场。"
    if review["status"] == "unknown" or (decision and decision["decision"] == "unresolved"):
        return "unresolved", "保持未决，先核对缺失前提，再按命题的证伪条件区分解释。"
    if not decision:
        return "review_only", "仅有复审意见。核对所引原文和适用范围，不将其当作本地裁决。"
    if (review["status"] == "support") != (decision["decision"] == "accept"):
        position = "接受原命题（成立）" if decision["decision"] == "accept" else "否定原命题（不成立）"
        return "conflict", f"本地{position}，与复审 {review['status']} 相反。核对双方依据，保留真实分歧。"
    return "agreement", "仅表示两份判断方向一致。引用与适用范围仍须核实。"


def compare(state, meta, saved):
    """Read only frozen IDs. Local decisions and reviewer E numbers use different spaces."""
    pivots = state.get("steps", {}).get("synthesis", {}).get("pivots", [])
    packet = meta.get("selection") or {}
    mapping = packet.get("source_ids")
    sent = set(mapping) | {int(i) for i in packet.get("covered_by", {})} if mapping else None
    coverage = selection.coverage(state, packet)
    count = len(state.get("sources", []))
    done = saved["review_status"] == "done"
    verdicts = meta.get("verdicts", []) if done else []
    results = []
    for i, pivot in enumerate(pivots, 1):
        claim = pivot.get("claim")
        scope = coverage[i-1]
        problems = [e for e in meta.get("fact_errors", []) if e["pivot"] == i]
        review = None
        if len(verdicts) == len(pivots) and not problems:
            v = verdicts[i-1]
            ids = v["refs"]
            # Legacy records may lack a selection map. Never assume E1 = local 1.
            local = [mapping[j-1] for j in ids] if mapping else None
            review = dict(status=v["status"], refs=ids, local_refs=local)
            if meta.get("protocol_version") == assessment.VERSION:
                review["reason"] = v["reason"]
                if "fact_refs" in v:
                    review["fact_refs"] = v["fact_refs"]
        decision = _decision(saved["amendment"], i, count, sent)
        candidate = _decision(saved["draft"], i, count, sent, draft_id=saved["draft_id"])
        status, action = _status(done, claim, review, decision)
        amendment = saved.get("amendment") or {}
        if status == "conflict":
            action += ("本次调查已用过一次更正，保留分歧。" if amendment.get("decision_correction") else
                       "如为误填，待用户明确要求后用 DSH 多项目工具 caseweave_correct_decisions 一次更正，勿自动改判。")
        if problems:
            action = "复审事实引用未通过核验。先对照事实编号、对象和原文，保持未决。"
        if candidate:
            candidate["comparison"] = _status(done, claim, review, candidate)[0]
            if candidate["comparison"] == "conflict":
                action += "未验收草稿与复审相反，不能代替正式取舍。"
        if decision and decision["unsent_refs"]:
            action += "优先核对本地取舍引用但未送审的原文。"
        elif candidate and candidate["unsent_refs"]:
            action += "先核对未验收草稿引用但未送审的原文，不采信草稿结论。"
        elif scope["status"] != "declared_covered":
            action += scope["next"]
        results.append(dict(pivot=i, question=pivot["question"], claim=claim, refs=pivot["refs"],
                            coverage=scope, review=review, decision=decision, candidate=candidate,
                            fact_errors=problems, status=status, next=action))
    return results
