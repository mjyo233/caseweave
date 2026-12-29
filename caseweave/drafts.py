"""Materialize a draft from immutable, investigation-scoped submissions."""
import json
from .core import require

MAX_CHAIN = 128


def load(c, key, draft, revision):
    require(type(draft) is int and 0 < draft < 2**63, "草稿编号无效")
    row = c.execute("SELECT body FROM events WHERE id=? AND n=? AND action='原始提交'",
                    (key, draft)).fetchone()
    require(row, "找不到本调查的原稿")
    obj = json.loads(row[0])
    require(isinstance(obj, dict) and type(obj.get("revision")) is int
            and obj["revision"] == revision and isinstance(obj.get("data"), dict),
            "草稿版本或类型不符")
    return obj["data"]


def _apply(base, patch, revision_mode):
    data = {**base, **patch}
    data.pop("reuse_draft", None)
    if not revision_mode or "changed_assessments" not in patch:
        return data
    changes = data.pop("changed_assessments")
    require(isinstance(changes, list), "changed_assessments 必须是数组，不改判断时可省略")
    # Empty edits are a no-op. The full or inherited RCA still goes through validation.
    if not changes:
        return data
    require("rca" not in patch, "整体替换只传 rca，局部替换只传 changed_assessments，非空补丁不能同时传 rca")
    require(isinstance(base.get("rca"), list), "局部替换需已有 rca，否则请提交完整 rca")
    rows = list(base["rca"])
    seen = set()
    for item in changes:
        require(isinstance(item, dict) and set(item) == {"index", "value"}
                and isinstance(item["value"], dict) and type(item["index"]) is int
                and 1 <= item["index"] <= len(rows) and item["index"] not in seen,
                "changed_assessments 每项为 {index:不重复的原判断序号（从1起）,value:完整替换判断}")
        seen.add(item["index"])
        rows[item["index"] - 1] = item["value"]
    return dict(data, rca=rows)


def merge(c, key, draft, revision, data):
    if not isinstance(data, dict):
        return data
    # Strictly descending event numbers exclude cycles, self/future references.
    chain = [data]
    while "reuse_draft" in chain[-1]:
        prior = chain[-1]["reuse_draft"]
        require(type(prior) is int and 0 < prior < draft, "原稿编号错误")
        require(len(chain) < MAX_CHAIN, "草稿链过长，请提交完整对象")
        chain.append(load(c, key, prior, revision))
        draft = prior

    row = c.execute("SELECT metadata FROM packets WHERE id=? AND kind='investigation'", (key,)).fetchone()
    state = json.loads(row[0]) if row else {}
    # Backfill can expand a pre-review submission at an earlier revision.
    revising = (state.get("phase") == "done" and state.get("ticket")
                and state.get("revision") == revision and "amendment" not in state)
    base = {}
    if len(chain) > 1 and state.get("revision") == revision:
        last = c.execute("SELECT max(n) FROM events WHERE id=? AND action='已验收'", (key,)).fetchone()[0]
        require(last is None or last < draft, "原稿早于本次验收版本")
    if revising:
        original = state["steps"]["synthesis"]
        base = dict(ticket=state["ticket"], report=original["report"], rca=original.get("rca"))
        if len(chain) > 1:
            # A guessed future revision, or a draft submitted before the review
            # returned, must never be promoted as a post-review decision.
            reply = c.execute("SELECT max(n) FROM events WHERE id=? AND action='模型答复'",
                              (state["ticket"],)).fetchone()[0]
            require(reply is not None and reply < draft, "只能复用本次复审答复之后的修订草稿")
    for patch in reversed(chain):
        base = _apply(base, patch, revising)
    return base
