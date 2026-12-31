"""Read a single investigation and its associated review without running either."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from . import assessment, attempts, facts, handoff, reconciliation
from .core import Book, require


def _usage(c, row):
    from .dsh import usage_summary
    records = []
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_attempts'").fetchone():
        records = attempts.history(c, row["id"])
    if not records and row["status"] in ("done", "failed", "running"):
        records = [row]  # Legacy ledger. No fabricated times or attempt number.
    result = []
    for item in records:
        try:
            usage = usage_summary(item["usage"]) if item["usage"] else None
        except (ValueError, TypeError, AttributeError, KeyError):
            usage = None
        result.append(dict(number=item.get("number"), engine=item["engine"], model=item["model"],
                           status=item["status"], reserve_cents=item["reserve"], actual_cents=item["actual"],
                           started=item.get("started"), finished=item.get("finished"), usage=usage))
        if "override" in item:
            result[-1]["override"] = item["override"]
    return result


def _candidate(c, result, state, meta):
    """Only post-reply submissions at the current revision can be amendments."""
    from .drafts import merge
    first = c.execute("SELECT MAX(n) FROM events WHERE id=? AND action='模型答复'",
                      (result["ticket"],)).fetchone()[0]
    if first is None:
        return
    key, rev = result["investigation"], result["revision"]
    fields = ("report", "gaps", "next_test", "rca", "decisions", "boundary_correction")
    rejected = {}
    for entry in c.execute("SELECT body FROM events WHERE id=? AND n>? AND action='未验收' ORDER BY n",
                           (key, first)):
        match = re.fullmatch(r"提交 (\d+) · (.*)", entry[0], re.S)
        if match:
            rejected[int(match[1])] = match[2]
    for n, body in c.execute("SELECT n,body FROM events WHERE id=? AND n>? AND action='原始提交' ORDER BY n DESC",
                             (key, first)):
        try:
            sub = json.loads(body)
            if type(sub["revision"]) is not int or sub["revision"] != rev:
                continue
            if n in rejected:
                result["errors"].append(dict(draft_id=n, reason=rejected[n]))
            if result["draft"] is not None:
                continue
            patch = sub["data"]
            if not isinstance(patch, dict) or not set(patch).intersection((*fields, "changed_assessments", "reuse_draft")):
                raise ValueError("草稿没有修订字段")
            data = merge(c, key, n, rev, patch)
            if not isinstance(data, dict) or data.get("ticket", result["ticket"]) != result["ticket"]:
                raise ValueError("草稿关联不一致")
            # Never include arbitrary extra keys in the export of an unvalidated submission.
            draft = {k: data[k] for k in fields if k in data}
            if not draft:
                raise ValueError("草稿没有修订字段")
            result.update(draft=draft, draft_id=n)
            if state.get("protocol_version") == assessment.VERSION:
                # Keep historical rejection text separate from today's diagnostics.
                _, issues, repairs = assessment.validate_revision(data, state, meta)
                result["validation"] = dict(errors=issues, repairs=repairs)
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
            if n not in rejected:
                result["errors"].append(dict(draft_id=n, reason="原稿无法展开，请在审计记录核对。"))
    if result["errors"] and (not result["draft_id"] or result["errors"][0]["draft_id"] >= result["draft_id"]):
        result["status"] = "reviewed_with_gaps"
    elif result["draft_id"]:
        result["status"] = "revision_draft"


def read(c, key, project=None):
    """Use the caller's current SQLite snapshot. Approval and delivery are independent."""
    row = Book.get(c, key, project)
    state = handoff.metadata(c, key)
    require(state.get("kind") == "investigation" and state["issue"] == row["issue"]
            and state["phase"] == row["status"] == "done", "需要已完成的本项目调查")
    ticket = state.get("ticket")
    result = dict(project=row["project"], issue=row["issue"], investigation=key,
                  revision=state["revision"], ticket=ticket, status="investigated",
                  report=row["reply"], review_status=None, review=None, usage=[],
                  facts=facts.catalog(state), reconciliation=[],
                  draft_id=None, draft=None, draft_accepted=False, validation=None, errors=[], amendment=None)
    if not ticket:
        return result
    review = Book.get(c, ticket, row["project"])
    meta = handoff.metadata(c, ticket)
    require(meta.get("kind") == "d2" and meta.get("investigation") == key
            and review["issue"] == row["issue"] and review["question"] == row["question"],
            "复审关联不一致")
    result.update(review_status=review["status"], usage=_usage(c, review))
    if meta.get("selection", {}).get("material_coverage"):
        result["material_coverage"] = meta["selection"]["material_coverage"]
    if meta.get("fact_repairs"):
        result["fact_repairs"] = meta["fact_repairs"]
    if review["status"] == "done":
        result.update(status="reviewed", review=review["reply"])
        if "amendment" in state:
            require(state["amendment"]["ticket"] == ticket, "修订关联不一致")
            result.update(status="revised", amendment=state["amendment"])
        else:
            _candidate(c, result, state, meta)
    result["reconciliation"] = reconciliation.compare(state, meta, result)
    return result


def export(home, key, project=None):
    db = Path(home).expanduser().resolve() / "cases.sqlite3"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA trusted_schema=OFF")
        c.execute("BEGIN")
        return read(c, key, project)


def presentation(saved, page=1):
    """Bounded local display for human readers, independent of chat completion."""
    require(type(page) is int and page > 0, "页码必须为正整数")
    revision = saved["amendment"]
    label = "已验收修订" if revision else "无已验收修订"
    if saved["draft_id"] is not None or saved["errors"]:
        label += " · 有未验收草稿或拒绝记录"
    header = (f"{saved['issue']} · r{saved['revision']} · 原调查已保存 · {label}\n"
              f"D2 {saved['review_status'] or '无'} · 尝试记录 {len(saved['usage'])} · "
              "聊天送达状态未知 · 只读")
    parts = []

    def section(title, value):
        if value is None or value == []:
            return
        if not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False, indent=2)
        # Untrusted material: strip terminal control codes and prefix every data line.
        value = re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", value)
        parts.append(title + "\n│ " + value.replace("\n", "\n│ "))

    if revision:
        section("已验收修订", revision.get("report"))
        section("剩余缺口", revision.get("gaps"))
        section("下一步", revision.get("next_test"))
        section("当前取舍", revision.get("decisions"))
        section("人工更正", revision.get("decision_correction"))
    section("原始调查", saved["report"])
    section("复审意见（待核实）", saved["review"])
    section("复审用量（null 表示未知）", saved["usage"])
    section("未验收草稿，不能作为正式结论", saved["draft"])
    section("拒绝记录", saved["errors"])
    section("校验", saved["validation"])
    section("逐题对账", saved["reconciliation"])
    section("材料覆盖", saved.get("material_coverage"))
    section("本地核算", saved["facts"])
    body = "\n\n".join(parts)
    size = 5000
    pages = max(1, (len(body) + size - 1) // size)
    require(page <= pages, "超出结果页数")
    return dict(status="saved", page=page, pages=pages,
                text=f"{header} · 第 {page}/{pages} 页\n\n" + body[(page-1)*size:page*size])


def readout(c, project, bound, args):
    """Use an existing binding or an explicit issue in this project. Never bind by reading."""
    from .core import valid
    require(set(args) <= {"issue", "page"}, "参数错误")
    if "issue" in args:
        matches = c.execute("""SELECT r.id FROM requests r JOIN packets p ON p.id=r.id
            WHERE r.project=? AND r.issue=? AND p.kind='investigation'""",
                            (project, valid(args["issue"]))).fetchall()
        if len(matches) != 1 or (bound and matches[0][0] != bound[1]):
            return dict(status="mismatch", action="工单与项目或会话不匹配，请检查工作区和工单号。")
        key = matches[0][0]
    elif bound:
        key = bound[1]
    else:
        return dict(status="unbound_session", action="当前会话未绑定，请使用 /cw-result 工单号。")
    row = Book.get(c, key, project)
    if row["status"] != "done":
        return dict(status="incomplete", action="调查尚未完成，未启动或恢复调查。")
    try:
        return presentation(read(c, key, project), args.get("page", 1))
    except ValueError:
        return dict(status="invalid_result", action="请核对结果关联或页码，未启动或恢复调查。")
