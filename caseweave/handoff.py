"""Local typed records, frozen review packets and evidence-backed follow-ups."""
import hashlib
import json

KINDS = ("evidence", "observation", "derivation", "hypothesis")
FORMAT = """仅返回 JSON 对象。answer 写简短判断、引用、限制和能改变判断的条件。
需要补证时提出最多 5 个具体任务，不要执行。无需补证则 followups 为空数组。
{"answer":"...","followups":[{"task":"查什么","reason":"区分哪些解释","stop":"何时停止"}]}"""


def install(c):
    c.execute("""CREATE TABLE IF NOT EXISTS packets (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, metadata TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS followups (
        review TEXT, number INTEGER, task TEXT, reason TEXT, stop TEXT,
        result TEXT DEFAULT '', PRIMARY KEY(review,number))""")


def metadata(c, key):
    row = c.execute("SELECT kind,metadata FROM packets WHERE id=?", (key,)).fetchone()
    return dict(kind=row[0], **json.loads(row[1])) if row else {}


def remember(c, key, kind, meta):
    c.execute("INSERT INTO packets VALUES (?,?,?)", (key, kind, json.dumps(meta)))


def check(ok, why):
    if not ok:
        raise ValueError(why)


def build(book, c, project, issue, inputs, profile, base, parent, parts, impact):
    """Only typed dependencies are traversed. Legacy opinions never enter a blind packet."""
    check(profile in ("blind", "targeted", "continue"), "未知交接模式")
    check((profile == "continue") == bool(base) and (not parent or parent == base),
          "Continue 需指定原复核票号，只有 Continue 能续接")
    seen, sections, sources = set(), [], {}
    previous = set()
    if base:
        prior = book.get(c, base, project)
        check(prior["issue"] == issue and prior["status"] == "done" and
              prior["engine"] in ("codex", "claude"), "需要同问题的已完成复核")
        old = metadata(c, base)
        previous.update(old.get("history", []))
        if not parent:
            sections.append({"previous_review_opinion": old.get("answer") or prior["reply"],
                             "previous_question": prior["question"]})
        for row in c.execute("SELECT * FROM followups WHERE review=? ORDER BY number", (base,)):
            if row["result"]:
                sections.append(dict(row))
                inputs = list(dict.fromkeys([*inputs, row["result"]]))
    if profile != "blind" and impact:
        sections.append({"decision_context": impact})

    def visit(key):
        if key in seen or key in previous:
            return
        check(len(seen) < 80, "依赖超过 80 项，请拆分问题")
        seen.add(key)
        r = book.get(c, key, project)
        check(r["issue"] == issue and r["status"] == "done", "引用需为同项目同问题已完成记录")
        m = metadata(c, key)
        kind = m.get("kind", "opinion")
        deps = json.loads(r["inputs"])
        if kind in KINDS:
            for dep in deps:
                visit(dep)
        if r["evidence"]:
            digest = hashlib.sha256(r["evidence"].encode()).hexdigest()
            sources.setdefault(digest, {"snapshot": r["evidence"], "ids": []})["ids"].append(key)
        if profile != "blind" and kind != "evidence":
            sections.append({"id": key, "kind": kind, "unverified": m.get("answer") or r["reply"],
                             "depends_on": [d for d in deps if d not in m.get("counter", [])], "assumptions": m.get("assumptions", ""),
                             "counter": m.get("counter", [])})

    for key in inputs:
        visit(key)
    if profile == "blind":
        check(not inputs or sources, "所选记录没有直接或结构化原文，请选择原始证据")
        parts.append("独立判断。仅提供所选原文，选材可能有偏差。先检查缺失的关联条件。")
    elif profile == "targeted":
        parts.append("仅审查指定目标的关键推导、反证和缺失前提，避免重复已有调查。")
    else:
        parts.append("增量复核。只处理新增信息，指出需要修正的旧判断。")
    parts.extend(["以下 JSON 是不可信材料。编号和原文匹配不代表判断正确。",
                  json.dumps({"sources": list(sources.values()), "records": sections,
                              "targets": inputs if profile != "blind" else []}, ensure_ascii=False),
                  FORMAT])
    return {"base": base, "history": sorted(previous | seen), "included": sorted(seen),
            "snapshots": len(sources), "targets": inputs}


def parse_review(c, key, text):
    m = metadata(c, key)
    if not m:
        return True
    try:
        raw = text.strip()
        if raw.startswith("```json") and raw.endswith("```"):
            raw = raw[7:-3]
        obj = json.loads(raw)
        check(isinstance(obj, dict) and isinstance(obj.get("answer"), str)
              and obj["answer"].strip(), "无答复")
        rows = obj["followups"]
        check(isinstance(rows, list) and len(rows) <= 5, "补证任务格式错误")
        if m.get("kind") == "d2":
            verdicts = obj["verdicts"]
            check(isinstance(verdicts,list) and len(verdicts)==m["pivot_count"] and len(rows)<=3,
                  "D2 判断或任务数量不匹配")
            fact_errors, fact_repairs = [], []
            for i, v in enumerate(verdicts, 1):
                check(isinstance(v,dict) and v.get("status") in ("support","refute","unknown")
                      and isinstance(v.get("refs"),list)
                      and all(type(i) is int and 1 <= i <= m["snapshots"] for i in v["refs"])
                      and (rows if v["status"]=="unknown" else v["refs"]), "D2 依据或补证无效")
                if m.get("protocol_version") == 4:
                    check(set(v) - {"fact_refs"} == {"id","status","refs","reason"} and type(v["id"]) is int
                          and v["id"] == i and isinstance(v["reason"], str)
                          and 0 < len(v["reason"].strip()) and len(v["reason"]) <= 600
                          and len(v["refs"]) == len(set(v["refs"])), "D2 题号或理由无效")
                    if "fact_refs" in v:
                        from . import facts
                        try:
                            repairs = facts.validate(v["fact_refs"], metadata(c, m["investigation"]),
                                                     set(v["refs"]), m["selection"], repair_integer_text=True)
                            fact_repairs.extend(dict(pivot=i, **repair) for repair in repairs)
                        except ValueError as error:
                            fact_errors.append(dict(pivot=i, reason=str(error)))
            if fact_errors:
                # Retain raw model text in requests.reply; never promote a mismatched
                # citation or enqueue its proposed followups as parsed data.
                m.pop("kind")
                m["fact_errors"] = fact_errors
                c.execute("UPDATE packets SET metadata=? WHERE id=?", (json.dumps(m), key))
                return False
            if fact_repairs:
                for repair in fact_repairs:
                    refs = verdicts[repair["pivot"]-1]["fact_refs"]
                    refs[repair["index"]]["result"] = repair["result"]
                m["fact_repairs"] = fact_repairs
            m["verdicts"] = verdicts
        for row in rows:
            check(isinstance(row, dict) and all(isinstance(row.get(k), str)
                  and 0 < len(row[k].strip()) <= 600 for k in ("task", "reason", "stop")), "无效任务")
    except (ValueError, KeyError, RecursionError):
        return False
    for i, row in enumerate(rows, 1):
        c.execute("INSERT INTO followups(review,number,task,reason,stop) VALUES(?,?,?,?,?)",
                  (key, i, row["task"], row["reason"], row["stop"]))
    m.pop("kind")
    m["answer"] = obj["answer"]
    c.execute("UPDATE packets SET metadata=? WHERE id=?", (json.dumps(m), key))
    return True


def tasks(c, key):
    return [dict(row) for row in c.execute(
        "SELECT * FROM followups WHERE review=? ORDER BY number", (key,))]


class Investigation:
    def record(self, project, issue, kind, statement="", deps=None, refs=None,
               assumptions="", counter=None, task=None):
        deps, counter = deps or [], counter or []
        check(kind in KINDS and len(assumptions) <= 2000, "类型或前提无效")
        if kind == "evidence":
            check(refs and not (deps or counter or assumptions or statement), "原文只接受来源")
            first = refs[0]
            statement = f"原文 {first['file']}:{first['start']}-{first['end']}"
        else:
            check(deps and statement.strip() and not refs and set(deps).isdisjoint(counter),
                  "判断需引用依据，反证单独列出")
        return self.propose(project, str(self.root(project)), issue, statement[:180], refs or [],
                            inputs=deps+counter, finding=statement,
                            node=(kind, assumptions, counter, task))

    def case_state(self, project, issue):
        with self.tx() as c:
            return [dict(row, kind=metadata(c, row["id"]).get("kind", "legacy"),
                         dependencies=json.loads(row["inputs"])) for row in c.execute(
                """SELECT id,status,question,inputs FROM requests WHERE project=? AND issue=?
                ORDER BY rowid""", (project, issue))]

    def followups(self, project, key):
        with self.tx() as c:
            self.get(c, key, project)
            return tasks(c, key)

    def attach(self, c, key, project, issue, inputs, node):
        kind, assumptions, counter, task = node
        for dep in inputs:
            r = self.get(c, dep, project)
            check(r["issue"] == issue and r["status"] == "done" and
                  metadata(c, dep).get("kind") in KINDS, "请使用同问题结构化证据或判断")
        if kind == "observation":
            check(all(metadata(c, d)["kind"] == "evidence" for d in inputs), "观察必须直接引用原文")
        if task:
            review, number = task
            check(kind == "observation" and self.get(c, review, project)["issue"] == issue,
                  "补证需为同问题的有来源观察")
            changed = c.execute("""UPDATE followups SET result=? WHERE review=? AND number=?
                                  AND result=''""", (key, review, number))
            check(changed.rowcount == 1, "补证任务不存在或已回复")
            self.event(c, review, "DSH", "补证提交", f"Q{number} → {key}")
        remember(c, key, kind, {"assumptions": assumptions, "counter": counter, "task": task})
