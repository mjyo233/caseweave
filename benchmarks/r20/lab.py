#!/usr/bin/env -S python3 -IB
"""R20 lab for native Linux / WSL. Never send a chat turn or approve a review."""
import argparse
from contextlib import closing
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import select
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from benchmarks.r20 import launcher
from caseweave import delivery
from caseweave.core import Book, require, valid

BASE = Path.home() / ".local/state/caseweave-lab"
PRIVATE = Path.home() / ".local/share/caseweave-lab/dsh"
HOST = "127.0.0.1"
PATCH = ("live.patch.yml", "start.mjs", "live.mjs")
TOKENS = {"input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens",
          "cache_read_input_tokens", "cache_write_input_tokens", "cache_creation_input_tokens", "total_tokens"}


def linux_path():
    # Do not pick up Windows npm shims, even with appendWindowsPath enabled.
    return os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p)
                           and not str(Path(p).resolve()).startswith("/mnt/"))


def web_path():
    return str(PRIVATE / "node_modules/.bin") + os.pathsep + linux_path()


def client(name):
    path = web_path() if name in ("dsh", "node") else linux_path()
    exe = shutil.which(name, path=path)
    if exe and not str(Path(exe).resolve()).startswith("/mnt/"):
        return exe


def install():
    npm = client("npm")
    require(npm and client("node"), "先准备 Linux Node 和 npm")
    require(not client("dsh"), "已有 Linux DSH，未重复安装")
    print("将通过 npm 联网安装独立 Node 24、@deepseek-ai/dsh 及依赖至", PRIVATE)
    if input("仅供测试，不导入 Windows 凭据。输入 YES 安装 > ") != "YES":
        return
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    cmd = [npm, "install", "--prefix", str(PRIVATE), "--no-audit", "--no-fund"]
    # Use the private Node for the second install and DSH, even on older WSL distributions.
    for package in (["node@24"], ["--engine-strict", "@deepseek-ai/dsh"]):
        subprocess.run(cmd + package, check=True, cwd=PRIVATE, env=dict(os.environ, PATH=web_path()))
    require(client("dsh"), "未找到本地 dsh 入口，请检查 npm 输出")
    print("请用 3 检查，首次使用需自行在 Linux DSH 登录。")


def port_for_web():
    for port in range(3081, 3101):
        with socket.socket() as sock:
            try:
                sock.bind((HOST, port))
            except OSError:
                continue
            return port
    raise ValueError("3081–3100 均不可用。未停止任何进程。")


def preflight():
    for name in ("node", "dsh"):
        require(client(name), f"缺少 Linux {name}，请先检查依赖。")
    exe = client("dsh")
    probe = subprocess.run([exe, "web", "--help"], env=dict(os.environ, PATH=web_path()),
                           capture_output=True, timeout=20)
    require(probe.returncode == 0 and all(flag in probe.stdout + probe.stderr
            for flag in (b"--host", b"--port", b"--no-open")), "无法确认 DSH Web 的本机监听参数。")
    return exe, port_for_web()


def fingerprint(files):
    digest = hashlib.sha256()
    for f in files:
        require(f.resolve(strict=True) == f and f.is_file(), "发现缺失文件或路径替换")
        digest.update(hashlib.sha256(f.read_bytes()).digest())
    return digest.hexdigest()


@dataclass(frozen=True)
class Run:
    base: Path

    @property
    def root(self):
        return self.base / "lab/IVI-8421"

    @property
    def db(self):
        return self.base / "state/cases.sqlite3"

    @property
    def patch(self):
        return self.base / "host/live.patch.yml"

    @property
    def prepare(self):
        return self.base / "runtime/integrations/dsh/prepare.py"

    def files(self):
        profiles = list(self.db.parent.glob("host-*.json"))
        require(len(profiles) == 1, "Host 配置缺失或不唯一")
        return [profiles[0], *(self.patch.parent / p for p in PATCH),
                *sorted((self.base / "runtime").rglob("*.py")), self.prepare.with_name("live.mjs")]

    def verify(self):
        require(self.base.resolve(strict=True) == self.base and self.root.resolve(strict=True) == self.root
                and self.db.resolve(strict=True) == self.db, "测试目录或账本已变化")
        meta = json.loads((self.base / "lab.json").read_text())
        require(meta["schema"] == 1 and isinstance(meta["commit"], str)
                and re.fullmatch(r"[0-9a-f]{40}", meta["commit"]) and meta["limit"] in (0, 300)
                and meta["hash"] == fingerprint(self.files()),
                "补丁、运行时或配置已变化，停止启动")
        return meta

    def probe(self):
        profile = self.files()[0]
        request = dict(op="status", session="lab-probe", workspace=str(self.root), args={})
        raw = launcher.run([sys.executable, "-I", "-B", str(self.prepare), "--bridge", str(profile)],
                           input=json.dumps(request)+'\n', timeout=20, stderr=subprocess.DEVNULL)
        result = json.loads(raw)
        require(result.get("status") == "ok" and result["project"] == "r20"
                and not result["soft_budget"] and not result["auto_register"], "桥接预检失败")
        return result

    def snapshot(self):
        meta = self.verify()
        with closing(sqlite3.connect(self.db.as_uri()+"?mode=ro", uri=True, timeout=2)) as c:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("BEGIN")
            require(dict(c.execute("SELECT name,root FROM projects")) == {"r20": str(self.root)},
                    "工作区与账本不匹配")
            rows = c.execute("""SELECT r.id,r.issue,p.metadata FROM requests r JOIN packets p ON r.id=p.id
                                WHERE r.project='r20' AND p.kind='investigation'""").fetchall()
            require(len(rows) <= 1, "多调查账本，停止自动选择")
            count = c.execute("SELECT COUNT(*) FROM requests").fetchone()[0]
            report = dict(commit=meta["commit"], limit_cents=meta["limit"], phase="empty",
                          revision=0, sources=0, rejected=0, review=None, attempts=[])
            if not rows:
                require(not count, "存在未关联工单")
                return report, None, None
            key, issue, raw = rows[0]
            state = json.loads(raw)
            require(count == 1 + bool(state.get("ticket")), "工单数量不符")
            require(state["phase"] in ("observe", "trace", "challenge", "synthesis", "done")
                    and type(state["revision"]) is int, "调查阶段异常")
            report.update(phase=state["phase"], revision=state["revision"], sources=len(state["sources"]),
                          rejected=c.execute("SELECT count(*) FROM events WHERE id=? AND action='未验收'",
                                             (key,)).fetchone()[0])
            detail = None
            if state["phase"] == "done":
                detail = delivery.read(c, key, "r20")
                require(detail["review_status"] in (None, "pending", "running", "failed", "done", "rejected"),
                        "复审状态异常")
                report.update(review=detail["review_status"], delivery=detail["status"],
                              revision_errors=len(detail["errors"]), facts=len(detail["facts"]),
                              disagreements=sum(x["status"] == "conflict" for x in detail["reconciliation"]))
                report["attempts"] = [accounting(a) for a in detail["usage"]]
            return report, valid(issue), detail


def accounting(item):
    usage = item["usage"] or {}
    rows = usage.get("codex_usage_reports", [usage.get("claude_usage") or {}])
    return dict(engine=item["engine"] if item["engine"] in ("codex", "claude") else None,
                status=item["status"] if item["status"] in ("running", "failed", "done") else None,
                reserve_cents=item["reserve_cents"] if type(item["reserve_cents"]) is int else None,
                actual_cents=item["actual_cents"] if type(item["actual_cents"]) is int else None,
                reports=[{k: v for k, v in row.items() if k in TOKENS and type(v) is int}
                         for row in rows if row] or None)


def create(parent, limit):
    require(limit in (0, 300) and limit <= int(os.getenv("CASEWEAVE_CENTS", "300")),
            "当前限额不足，未提高预算。可选仅 DS。")
    rev = launcher.run(["git", "-C", str(REPO), "rev-parse", "HEAD"])
    require(launcher.run(["git", "-C", str(REPO), "rev-parse", rev+":benchmarks/r20/R20.zip"])
            == launcher.BLOB, "测试包版本不匹配")
    require(not str(parent.resolve()).startswith("/mnt/"), "请使用 Linux 文件系统")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    run = Run(Path(tempfile.mkdtemp(dir=parent, prefix="lab-")).resolve())
    launcher.seed(REPO, run.base, True)
    launcher.checkout(REPO, run.base / "runtime", rev)
    Book(run.db.parent).register("r20", run.root)
    subprocess.run([sys.executable, "-I", "-B", str(run.prepare), "--all-projects",
                    "--registered-only", "--hard-budget", "--home", str(run.db.parent),
                    "--output", str(run.patch.parent), "--codex-model", "gpt-6-astra", "--usd", "3"],
                   env=dict(os.environ, CASEWEAVE_CENTS=str(limit), PATH=linux_path()),
                   check=True, capture_output=True, timeout=20)
    meta = dict(schema=1, commit=rev, limit=limit, hash=fingerprint(run.files()))
    (run.base / "lab.json").write_text(json.dumps(meta))
    return run


def prompt(report, issue):
    if issue is None:
        return ("请用 Caseweave 调查 ISSUE.md 中的问题。" if report["limit_cents"]
                else "请用 Caseweave 仅本地调查 ISSUE.md，不申请复审。")
    base = f"仅用 Caseweave 恢复已有工单 {issue}，不新建，工具不可用就停止。"
    if report["phase"] != "done":
        return base + "按已验收进度继续，复用已有草稿。" + ("" if report["limit_cents"] else "仅本地，不复审。")
    if report["review"] == "pending" and report["limit_cents"]:
        return base + "只打开原 D2 卡等我选择，不重新调查。"
    return base + "只读交付现有结果和缺口，不再提交或复审。"


def export(run, detailed=False):
    report, _, detail = run.snapshot()
    require(not detailed or detail, "调查未完成，仅可导出统计")
    folder = run.base / "exports"
    folder.mkdir(mode=0o700, exist_ok=True)
    require(folder.resolve(strict=True) == folder, "导出路径异常")
    prefix = "PRIVATE-review-" if detailed else "summary-"
    with tempfile.NamedTemporaryFile(dir=folder, prefix=prefix, suffix=".zip", delete=False) as out:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("summary.json", json.dumps(report, ensure_ascii=False, indent=2))
            if detailed:
                z.writestr("delivery.json", json.dumps(detail, ensure_ascii=False, indent=2))
    return Path(out.name)


def describe(run):
    report, issue, _ = run.snapshot()
    print(f"{run.base.name} · {report['commit'][:8]} · {report['phase']} r{report['revision']} · "
          f"证据 {report['sources']} · 未验收 {report['rejected']} · D2 {report['review'] or '—'} · "
          f"尝试 {len(report['attempts'])} · {report.get('delivery', '')}")
    print("工作区", run.root, "\n聊天句", prompt(report, issue))
    return report


def web_args(exe, port, run):
    return [exe, "web", "--patch", str(run.patch), "--host", HOST, "--port", str(port), "--no-open"]


def serve(run, exe, port):
    report = describe(run)
    require(report["review"] != "running", "复审执行中，先核对原实例，禁止重复启动")
    status = run.probe()
    print("桥接", status["version"], "客户端", status["clients"], "剩余预留空间（美分）",
          status["budget"]["remaining"], "未检查登录。")
    print(f"目标 http://{HOST}:{port} ，在 Windows 浏览器打开 DSH 输出的完整本机链接。"
          "勿分享链接或令牌。返回菜单前请保留此终端。", flush=True)
    print("运行中按回车查看进度，r 本机只读结果，s 打包统计，d 导出交付正文，q 停止本次 Web。均需回车确认。", flush=True)
    with subprocess.Popen(web_args(exe, port, run), cwd=run.root, env=dict(os.environ, PATH=web_path()),
                          stdin=subprocess.DEVNULL, start_new_session=True) as child:
        while child.poll() is None:
            try:
                if not select.select([sys.stdin], [], [], 0.5)[0]:
                    continue
                line = sys.stdin.readline()
                if not line:
                    return child.wait()
                op = line.strip().lower()
                if op == "q":
                    if run.snapshot()[0]["review"] == "running":
                        print("D2 仍在运行，暂不停止。")
                        continue
                    # Signal only this launcher’s live DSH group. Never kill a port owner.
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGINT)
                        return child.wait()
                elif op in ("s", "d", "r"):
                    package(run, op)
                else:
                    describe(run)
            except KeyboardInterrupt:
                print("输入 q 回车结束本次服务。")
            except ERRORS as exc:
                warn(exc)
        print("DSH 已退出，现场保留。退出码", child.returncode)
        return child.returncode


def show_result(run):
    _, _, saved = run.snapshot()
    require(saved, "调查还未完成，请先查看进度")
    page = 1
    while True:
        view = delivery.presentation(saved, page)
        print(view["text"])
        if page >= view["pages"] or input("回车下一页，其他键回车返回 > "):
            return
        page += 1


def package(run, op):
    if op == "r":
        return show_result(run)
    if op == "d" and input("正文含模型输出、草稿和来源信息，可能有敏感内容，仅限合成现场。输入 YES 导出 > ") != "YES":
        return
    name = export(run, op == "d")
    print("已保存", name)
    distro = os.getenv("WSL_DISTRO_NAME", "")
    if re.fullmatch(r"[A-Za-z0-9._-]+", distro):
        print("Windows 文件管理器", "\\\\wsl.localhost\\" + distro + str(name.parent).replace("/", "\\"))


def choose(parent):
    runs = sorted((Run(p.parent) for p in parent.glob("lab-*/lab.json") if not p.is_symlink()),
                  key=lambda r: r.base.stat().st_mtime, reverse=True)
    require(runs, "暂无本入口创建的现场。")
    for i, run in enumerate(runs, 1):
        try:
            r = run.snapshot()[0]
            print(i, run.base.name, r["commit"][:8], r["phase"], "r"+str(r["revision"]),
                  "D2", r["review"] or "—", "限额", r["limit_cents"])
        except ERRORS:
            print(i, run.base.name, "不可用")
    index = input("选择现场编号（回车取消）> ").strip()
    if index:
        require(index.isdecimal() and 1 <= int(index) <= len(runs), "编号无效")
        return runs[int(index)-1]


def start(parent, run=None, limit=0):
    exe, port = preflight()
    if run is None:
        require(client("git"), "未发现 Linux Git")
        if limit:
            require(client("codex"), "未发现 Linux Codex。请检查 PATH 或选择仅 DS 模式。")
        run = create(parent, limit)
    # One Web per ledger across simultaneous menus. Never claim an existing listener.
    run.verify()
    with (run.base / "lab.json").open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("此现场已在运行，请回原终端。") from None
        return serve(run, exe, port)


def check(full):
    require(client("git"), "需要 Linux Git 及完整检出的 R20 材料")
    node = client("node")
    require(node, "离线模拟需要 Linux Node。")
    python = sys.executable
    if full:
        import importlib.util
        require(importlib.util.find_spec("mcp"), "全量回归需在已有 mcp 的 Python 环境启动。可先用 1 运行独立模拟。")
    suites = [
        [python, "-B", "-m", "unittest", "discover", "-s", "tests",
         "-p", "test_*.py" if full else "test_lab*.py", "-v"],
        [node, "--test", *map(str, sorted((REPO / "integrations/dsh").glob("*.test.mjs")))],
    ]
    failed = []
    with tempfile.TemporaryDirectory(prefix="cw-check-") as home:
        env = dict(HOME=home, PATH=web_path(), LANG="C.UTF-8", PYTHONDONTWRITEBYTECODE="1")
        for cmd in suites:
            print("离线回归", Path(cmd[0]).name, flush=True)
            if subprocess.run(cmd, cwd=REPO, env=env).returncode:
                failed.append(Path(cmd[0]).name)
    print("FAIL " + ", ".join(failed) if failed else "PASS · 离线模拟，不代表真实 Web 或模型通过")
    return int(bool(failed))


ERRORS = (ValueError, KeyError, TypeError, OSError, sqlite3.Error, subprocess.SubprocessError, zipfile.BadZipFile)


def warn(exc):
    print("暂停", str(exc) if type(exc) is ValueError else type(exc).__name__, "不会自动重试。")


def menu():
    while True:
        print("\nCaseweave · Linux / WSL · R20")
        print("1 快速离线模拟    2 全部 Python / Node 回归    3 环境检查")
        print("4 新建仅 DS       5 新建 DS + 手动 D2         6 恢复现场")
        print("7 进度 / 结果 / 导出     8 安装独立 Linux DSH        0 退出")
        choice = input("> ").strip()
        try:
            if choice == "0":
                return
            if choice in ("1", "2"):
                check(choice == "2")
            elif choice == "3":
                for name in ("git", "node", "npm", "dsh", "codex", "claude"):
                    print(name, "已发现" if client(name) else "未发现")
                print("DSH 参数检查通过，候选回环端口", preflight()[1], "登录及连通性未验证")
            elif choice in ("4", "5"):
                if choice == "5":
                    print("独立账本每月最多预留 $3，不与其他现场共享。仅在原生卡片本人批准后调用。")
                start(BASE, limit=300 if choice == "5" else 0)
            elif choice in ("6", "7"):
                run = choose(BASE)
                if run and choice == "6":
                    start(BASE, run)
                elif run:
                    describe(run)
                    op = input("r 本机只读结果，s 统计包，d 交付正文，回车返回 > ").strip().lower()
                    if op in ("s", "d", "r"):
                        package(run, op)
            elif choice == "8":
                install()
        except ERRORS as exc:
            warn(exc)


def main():
    os.umask(0o077)
    os.environ["PATH"] = linux_path()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", choices=["quick", "full"])
    args = parser.parse_args()
    require(sys.version_info >= (3, 10), "需要 Linux Python 3.10+")
    if args.check:
        return check(args.check == "full")
    return menu()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit(130)
    except ERRORS as exc:
        warn(exc)
        sys.exit(1)
