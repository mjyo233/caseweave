"""Build a private single- or multi-project DSH patch. Also used as the isolated Host entry point."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from caseweave import assets, dsh, flow, handoff, quick
from caseweave.core import Book, now, require, valid


VERSION = "0.4.4"


def load_source(home, key):
    db = (home / "cases.sqlite3").resolve(strict=True)
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA trusted_schema=OFF")
        c.execute("BEGIN")
        if not c.execute("SELECT 1 FROM requests WHERE id=?", (key,)).fetchone():
            return None
        row = Book.get(c, key)
        state = handoff.metadata(c, key)
        require(state.pop("kind") == "investigation" and row["status"] == state["phase"] == "done"
                and row["issue"] == state["issue"] and state["steps"]["synthesis"]["report"] == row["reply"],
                "需要已完成的调查")
        old = state.pop("ticket")
        link = handoff.metadata(c, old)
        require(link["kind"] == "d2" and link["investigation"] == key, "旧票关联不一致")
        prompt = c.execute("SELECT prompt FROM requests WHERE id=? AND project=? AND issue=?",
                           (old, row["project"], row["issue"])).fetchone()[0]
        require(flow.select_packet(row["question"], state)[0] == prompt, "重建简报与原票不同，停止")
        state.pop("drafts", None)
        if "amendment" in state:
            state["revision"] = state.pop("amendment")["base_revision"]
        return row, state, old, prompt


def replay(book, workspace, source):
    row, state, old, prompt = source
    project, key = valid(row["project"]), secrets.token_hex(16)
    book.register(project, workspace)
    with book.tx() as c:
        c.execute("""INSERT INTO requests(id,project,issue,question,evidence,prompt,created,status,mode,inputs,engine,reply)
                     VALUES(?,?,?,?,'',?,?,'done','investigate','[]','DSH',?)""",
                  (key, project, row["issue"], row["question"], row["question"], now(), row["reply"]))
        ticket = flow.queue(book, c, project, key, row["question"], state)
        require(book.get(c, ticket)["prompt"] == prompt, "简报重建失败")
        state["ticket"] = ticket
        handoff.remember(c, key, "investigation", state)
        book.event(c, key, "Caseweave", "只读复用调查", row["id"] + " / D2 " + old)
    (book.home / "D2.prompt.txt").write_bytes(prompt.encode())
    return project, ticket


def windows_path(path):
    return subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip()


def prepare(args):
    out = args.output.expanduser().resolve()
    home = args.home.expanduser().resolve()
    require(not out.exists(), "输出目录必须是新目录")
    if args.windows:
        require(os.environ.get("WSL_DISTRO_NAME"), "请在 WSL 内运行")
    pin = None
    if args.replay:
        require(args.source and not home.exists() and not home.is_relative_to(out)
                and not out.is_relative_to(home), "复用必须指定来源及独立的新账本目录")
        require(re.fullmatch("[0-9a-f]{32}", args.replay), "需要完整调查 ID")
        matches = [item for path in args.source if (item := load_source(path.expanduser(), args.replay))]
        require(len(matches) == 1, "请指定唯一含原调查的 --source 账本目录")
        workspace = out / ("CW-" + valid(matches[0][0]["project"]) + "-D2-" + secrets.token_hex(3))
        workspace.mkdir(parents=True, mode=0o700)
        book = Book(home)
        project, pin = replay(book, workspace, matches[0])
        print("独立测试票", pin, "简报", home / "D2.prompt.txt")
    else:
        require(args.all_projects or (home / "cases.sqlite3").is_file(), "请先注册项目")
        book = Book(home)
        with book.tx() as c:
            assets.outside_assets(c, out)
            roots = [Path(r[0]) for r in c.execute("SELECT root FROM projects")]
            if args.resume_test:
                rows = c.execute("""SELECT r.id,r.project FROM requests r JOIN packets p ON p.id=r.id
                    WHERE p.kind='d2'""").fetchall()
                require(len(rows) == len(roots) == 1 and
                        c.execute("SELECT 1 FROM events WHERE action='只读复用调查'").fetchone(),
                        "仅能恢复独立复用测试账本")
                pin, args.project = rows[0]
                print("沿用独立测试票", pin)
        require(not any(out.is_relative_to(root) for root in roots), "插件须放在项目目录外")
        project = None if args.all_projects else valid(args.project)
        workspace = book.root(project) if project else None
        out.mkdir(parents=True, mode=0o700)
    # Save only executable search directories, never a shell script, credentials or full environment.
    paths = [p for p in os.get_exec_path() if os.path.isabs(p) and (not workspace or not Path(p).resolve().is_relative_to(workspace))]
    config = dict(project=project, root=str(workspace) if workspace else None, home=str(home), pin=pin,
                  multi=args.all_projects, recovery=True, version=VERSION, compact=True, windows=args.windows, output=str(out),
                  auto_register=args.all_projects and not args.registered_only,
                  soft_budget=not args.hard_budget and not pin,
                  path=os.pathsep.join(paths), limit=book.limit, reserve=args.usd,
                  models={"codex": args.codex_model, "claude": args.claude_model})
    profile = home / ("host-" + secrets.token_hex(8) + ".json")
    profile.write_text(json.dumps(config), encoding="utf8")
    cmd = [sys.executable, "-I", "-X", "utf8", "-u", str(HERE / "prepare.py"), "--bridge", str(profile)]
    if args.windows:
        cmd = [r"C:\Windows\System32\wsl.exe", "-d", os.environ["WSL_DISTRO_NAME"],
               "--cd", str(home), "--exec", *cmd]
    settings = dict(version=VERSION, command=cmd[0], args=cmd[1:], multi=args.all_projects, replay=bool(pin))
    if workspace:
        settings["workspace"] = windows_path(workspace) if args.windows else str(workspace)
    shutil.copyfile(HERE / "live.mjs", out / "live.mjs")
    (out / "start.mjs").write_text(
        "import { register } from './live.mjs'\nexport { name, inject } from './live.mjs'\n"
        "export function apply(ctx) { register(ctx, " + json.dumps(settings) + ") }\n", encoding="utf8")
    patch = out / "live.patch.yml"
    patch.write_text("- insert:\n    - id: caseweave-live\n      name: ./start.mjs\n", encoding="utf8")
    print("Caseweave", VERSION, "· 仅加载本补丁，请停用旧 Caseweave MCP 和模拟插件。")
    print("新调查自动注册", config["auto_register"], "允许本人单次超预算批准", config["soft_budget"])
    print("DSH 工作区", settings.get("workspace", "按当前会话动态匹配此账本的项目根目录"))
    print('dsh web --patch "' + (windows_path(patch) if args.windows else str(patch)) + '"')
    print("账本", home, "月限额（美分）", book.limit, "PATH 检测",
          [e for e in dsh.ENGINES if shutil.which(e, path=config["path"])])


def main():
    os.umask(0o077)
    if len(sys.argv) == 3 and sys.argv[1] == "--bridge":
        dsh.serve(sys.argv[2])
        return
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--project")
    group.add_argument("--all-projects", action="store_true", help="按当前本地工作区路由，新调查默认自动注册")
    parser.add_argument("--registered-only", action="store_true", help="多项目模式只允许已注册根目录")
    parser.add_argument("--hard-budget", action="store_true", help="禁止在 DSH 卡片上超月预留额度批准")
    group.add_argument("--resume-test", action="store_true", help="为已有的独立测试账本重新生成补丁，保留原票")
    group.add_argument("--replay", help="已有 D2 的完整调查 ID，创建全新测试环境")
    parser.add_argument("--source", type=Path, nargs="+", help="原账本目录，可传多个候选")
    parser.add_argument("--home", type=Path, default=Path("~/.local/state/caseweave"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--windows", action="store_true")
    parser.add_argument("--usd", type=quick.cents)
    for engine in dsh.ENGINES:
        parser.add_argument("--" + engine + "-model", type=valid_model)
    try:
        prepare(parser.parse_args())
    except (ValueError, KeyError, TypeError, sqlite3.Error, OSError) as error:
        parser.error(str(error))


def valid_model(value):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,119}", value), "模型 ID 无效")
    return value


if __name__ == "__main__":
    main()
