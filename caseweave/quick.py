"""Local, interactive D2 approval. Never expose this command as an MCP tool."""
import re
import shutil
import sys
import unicodedata

from . import agents
from .core import require


def display(value):
    # Untrusted project text must not overwrite the approval line or hide controls.
    return "".join(ch if ch.isprintable() and unicodedata.category(ch) != "Cf"
                   else ascii(ch)[1:-1] for ch in str(value))


def cents(value):
    require(re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,2})?",value), "请输入美元金额，最多两位小数")
    dollars, _, fraction = value.partition(".")
    amount = int(dollars)*100 + int(fraction.ljust(2, "0"))
    require(0 < amount <= 100000000, "预留金额超出范围")
    return amount


def add_parser(sub):
    p = sub.add_parser("review", help="在终端选择并批准一次 D2，无需 Web 服务")
    p.add_argument("ticket", nargs="?", help="可选，复审票号或唯一前缀")
    p.add_argument("--project", help="只列出此项目")
    p.add_argument("--codex-model", help="本次 Codex 模型 ID")
    p.add_argument("--claude-model", help="本次 Claude Code 模型 ID")
    p.add_argument("--usd", help="覆盖本次预留美元数，默认沿用同项目该客户端上次成功的 D2 设置")


def choose(book, args):
    with book.tx() as c:
        rows = c.execute("""SELECT r.id,r.project,r.issue,r.question,r.status
            FROM requests r JOIN packets p ON p.id=r.id
            WHERE p.kind='d2' AND (? IS NULL OR r.project=?)
              AND ((? IS NULL AND r.status='pending') OR
                   (? IS NOT NULL AND instr(r.id,?)=1))
            ORDER BY r.rowid DESC""", (args.project,args.project,args.ticket,args.ticket,args.ticket)).fetchall()
    if args.ticket is not None:
        require(bool(args.ticket) and len(rows)==1, "票号不存在或前缀不唯一")
        require(rows[0]["status"]=="pending", "该票已处理，不会重复调用")
    if not rows:
        print("没有待审批的 D2。")
        return
    if len(rows)==1:
        return rows[0]["id"]
    for n,row in enumerate(rows,1):
        print(f"{n}. {row['project']} / {row['issue']}  {row['id'][:12]}  {display(row['question'][:72])}")
    choice = input("选择序号，回车退出 > ").strip()
    if choice:
        require(choice.isdecimal() and 1 <= int(choice) <= len(rows), "序号无效")
        return rows[int(choice)-1]["id"]


def defaults(book, project, engine, model, amount):
    with book.tx() as c:
        prev = c.execute("""SELECT r.model,r.reserve FROM requests r JOIN packets p ON p.id=r.id
                WHERE p.kind='d2' AND r.project=? AND r.engine=? AND r.status='done'
                ORDER BY (SELECT max(n) FROM events WHERE id=r.id AND action='模型答复') DESC, r.rowid DESC LIMIT 1""",(project,engine)).fetchone()
    if model is None:
        model = prev["model"] if prev else ""
    return model, amount or (prev["reserve"] if prev else 300)


def run(book, args):
    require(sys.stdin.isatty() and sys.stdout.isatty(), "请在本人交互终端运行，禁止管道批准")
    key = choose(book,args)
    if not key:
        return
    r = book.detail(key)
    require(r["packet"]["kind"]=="d2" and not r["parent"] and r["status"]=="pending",
            "仅允许待审批的独立 D2")
    amount = cents(args.usd) if args.usd is not None else None
    options = {
        "1": ["codex", *defaults(book,r["project"],"codex",args.codex_model,amount)],
        "2": ["claude", *defaults(book,r["project"],"claude",args.claude_model,amount)]
    }
    print(f"\n{r['project']} / {r['issue']} · {key[:12]} · D2 独立简报")
    print("问题（材料内容）", display(r["question"]))
    print(f"{r['packet']['snapshots']} 段证据，{r['packet']['pivot_count']} 个问题，{len(r['prompt'])} 字符")
    from .selection import material_notice
    notice = material_notice(r["packet"].get("selection", {}).get("material_coverage", []))
    if notice:
        print(notice)
    parent = book.detail(r["packet"]["investigation"])
    for n, pivot in enumerate(parent["packet"]["steps"]["synthesis"]["pivots"], 1):
        print(f"  Q{n} {display(pivot['question'])}")
        if "claim" in pivot:
            print("     待验命题", display(pivot["claim"]["statement"]))
    print("只发送冻结简报。预留沿用账本，实际费用需对账。")
    while True:
        with book.tx() as c:
            budget = book.budget(c)
        print(f"本月可预留 ${budget['remaining']/100:.2f}")
        for number,(engine,model,reserve) in options.items():
            label = "Codex" if engine=="codex" else "Claude Code"
            print(f"[{number}] {label} · {display(model) or 'CLI 默认模型'} · 预留 ${reserve/100:.2f}")
        choice = input("输入 1/2 批准并调用一次，p 看全文，m 修改，回车退出 > ").strip().lower()
        if choice=="p":
            print("\n".join(display(line) for line in r["prompt"].split("\n")))
            continue
        if choice=="m":
            n = input("修改哪项 [1/2] > ").strip()
            if n in options:
                model = input("模型 ID（回车保留，- 恢复 CLI 默认）> ").strip()
                usd = input("预留美元（回车保留）> ").strip()
                if model:
                    options[n][1] = "" if model=="-" else model
                if usd:
                    options[n][2] = cents(usd)
            continue
        if choice not in options:
            print("未调用，保留待审批票。")
            return
        engine,model,reserve = options[choice]
        require(shutil.which(engine), f"当前 PATH 找不到 {engine}，未批准")
        # Recheck status and budget atomically against Web/other terminal approvals.
        book.decide(key,engine,reserve,note="终端 D2 单次审批",scope="brief",model=model)
        print("已批准，等待结果。中断后请先核对进程与用量。",flush=True)
        agents.execute(book,key)
        result = book.detail(key)
        print("复审状态",result["status"])
        print("\n".join(display(line) for line in
                        (result["packet"].get("answer") or result["reply"]).split("\n")))
        for task in result["followups"]:
            print("补证", display(task["task"]))
        if result["status"]!="done":
            raise SystemExit(1)
        print(f"回到 DSH 发送「读取 {r['issue']} 的复审结果」。")
        return
