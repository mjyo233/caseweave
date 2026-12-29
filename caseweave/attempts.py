"""D2 execution history. All mutations share the ticket's SQLite write transaction."""
import hashlib


def install(c):
    c.execute("""CREATE TABLE IF NOT EXISTS review_attempts (
        ticket TEXT NOT NULL, number INTEGER NOT NULL, digest TEXT NOT NULL,
        engine TEXT NOT NULL, model TEXT NOT NULL, month TEXT NOT NULL,
        reserve INTEGER NOT NULL, actual INTEGER, status TEXT NOT NULL,
        approved TEXT, started TEXT, finished TEXT, category TEXT, usage TEXT DEFAULT '',
        PRIMARY KEY(ticket,number))""")
    # Keep the existing attempt schema readable by older clients. Overrides
    # are immutable snapshots, not extra charges or a second reservation.
    c.execute("""CREATE TABLE IF NOT EXISTS review_overrides (
        ticket TEXT NOT NULL, number INTEGER NOT NULL,
        limit_cents INTEGER NOT NULL, remaining_before INTEGER NOT NULL,
        overrun_cents INTEGER NOT NULL, reason TEXT NOT NULL,
        PRIMARY KEY(ticket,number))""")


def history(c, ticket):
    records = [dict(row) for row in c.execute(
        "SELECT * FROM review_attempts WHERE ticket=? ORDER BY number", (ticket,))]
    if records and c.execute("SELECT 1 FROM sqlite_master WHERE name='review_overrides'").fetchone():
        overrides = {row["number"]: dict(row) for row in c.execute(
            "SELECT number,limit_cents,remaining_before,overrun_cents,reason FROM review_overrides WHERE ticket=?",
            (ticket,))}
        for row in records:
            if row["number"] in overrides:
                row["override"] = overrides[row["number"]]
    return records


def digest(row):
    return hashlib.sha256(row["prompt"].encode()).hexdigest()


def previous(c, row):
    records = history(c, row["id"])
    if records:
        return records[-1]
    if row["status"] != "failed":
        return None
    # A pre-upgrade failure still counts against its original month. Do not
    # invent a start time or an original approval digest when none was stored.
    events = c.execute("SELECT at,action,body FROM events WHERE id=? ORDER BY n", (row["id"],)).fetchall()
    approvals = [e for e in events if e["action"] == "批准 · " + row["engine"]]
    failures = [e for e in events if e["action"] == "调用失败"]
    if len(approvals) != 1 or len(failures) != 1:
        raise ValueError("旧票审批记录不完整")
    if "SHA256 " in approvals[0]["body"] and digest(row) not in approvals[0]["body"]:
        raise ValueError("旧票审批摘要不一致")
    return dict(ticket=row["id"], number=1, digest=digest(row), engine=row["engine"],
                model=row["model"], month=row["month"], reserve=row["reserve"], actual=row["actual"],
                status="failed", approved=approvals[0]["at"], started=None, finished=failures[0]["at"],
                category="legacy", usage=row["usage"])


def approve(c, row, engine, model, month, amount, timestamp, retry):
    last = previous(c, row)
    if retry is not None:
        if not last or last != retry or last["status"] != "failed" or last["digest"] != digest(row):
            raise ValueError("审批已过期，拒绝重复执行")
        if last["category"] in ("policy", "permission"):
            raise ValueError("需先核对数据授权和复审范围")
        if last["category"] == "legacy" and not history(c, row["id"]):
            c.execute("""INSERT INTO review_attempts VALUES
                (:ticket,:number,:digest,:engine,:model,:month,:reserve,:actual,:status,
                 :approved,:started,:finished,:category,:usage)""", last)
    elif last:
        raise ValueError("已有执行记录")
    number = last["number"]+1 if last else 1
    c.execute("""INSERT INTO review_attempts
        (ticket,number,digest,engine,model,month,reserve,status,approved)
        VALUES (?,?,?,?,?,?,?,'running',?)""",
        (row["id"], number, digest(row), engine, model, month, amount, timestamp))
    return number


def claim(book, row, number, timestamp):
    with book.tx() as c:
        changed = c.execute("""UPDATE review_attempts SET started=?
            WHERE ticket=? AND number=? AND digest=? AND engine=? AND model=?
              AND status='running' AND started IS NULL""",
            (timestamp, row["id"], number, digest(row), row["engine"], row["model"]))
        if changed.rowcount != 1:
            raise ValueError("批准已失效或本次客户端已启动")


def finish(c, key, number, timestamp, category, usage, error):
    records = history(c, key)
    if not records:  # Non-D2 or an interrupted pre-upgrade run
        return
    if records[-1]["number"] != number or records[-1]["status"] != "running":
        raise ValueError("调用编号已变更，拒绝覆盖当前结果")
    c.execute("""UPDATE review_attempts SET finished=?,status=?,category=?,usage=?
                 WHERE ticket=? AND number=?""",
              (timestamp, "failed" if error else "done", category, usage, key, number))


def settle(c, key, number, amount):
    records = history(c, key)
    if number is None and len(records) == 1:
        number = 1
    if type(number) is not int or number < 1:
        raise ValueError("请指定结算的调用编号")
    changed = c.execute("""UPDATE review_attempts SET actual=? WHERE ticket=? AND number=?
                          AND actual IS NULL AND status IN ('failed','done')""", (amount, key, number))
    if changed.rowcount != 1:
        raise ValueError("该次调用不可结算或已登记")
    if number == records[-1]["number"]:
        c.execute("UPDATE requests SET actual=? WHERE id=?", (amount, key))
    return number
