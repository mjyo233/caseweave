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
