"""Project and issue selection for the multi-project DSH Host. No model-selected roots."""
import hashlib
from pathlib import Path
import re
import subprocess

from . import flow, handoff
from .core import require, valid


class RouteError(ValueError):
    def __init__(self, status, action):
        super().__init__(action)
        self.status = status


def reject(status, action):
    raise RouteError(status, action + " 停止，勿自动重试或执行命令。")


def linux_path(workspace, windows):
    if not windows:
        return workspace

    def convert(flag, name):
        return subprocess.check_output(["/usr/bin/wslpath", flag, name], text=True,
                                       stderr=subprocess.DEVNULL, timeout=5).rstrip("\r\n")
    path = convert("-u", workspace)
    if convert("-w", path) != workspace:
        reject("path_mismatch", "Windows 和 WSL 目录映射不一致。请打开已注册目录的实际盘符路径。")
    return path


def context(book, config, request):
    require(isinstance(request, dict) and set(request) == {"session", "workspace", "op", "args"},
            "需要原生 Host 上下文")
    session, workspace, args = request["session"], request["workspace"], request["args"]
    require(isinstance(session, str) and 0 < len(session) <= 256 and isinstance(args, dict)
            and isinstance(workspace, str) and workspace.isprintable(), "无效上下文")
    try:
        path = linux_path(workspace, config["windows"])
        with book.tx() as c:
            row = c.execute("SELECT name FROM projects WHERE root=?", (path,)).fetchone()
        if not row:
            reject("unregistered_workspace", "请打开已注册项目的根目录。新项目请本人用 caseweave add 注册到此账本，随后新开对话。")
        project = row[0]
        root = book.root(project)
    except (OSError, subprocess.SubprocessError):
        reject("workspace_unavailable", "目录不存在或 WSL 路径转换失败，请检查挂载和发行版。")
    if str(root) != path or Path(config["output"]).is_relative_to(root):
        reject("unsafe_workspace", "请使用实际注册目录，并将插件放在工作区外。")
    tag = hashlib.sha256(session.encode()).hexdigest()
    return dict(config, project=project, root=path, session=tag)


def binding(c, cfg, key=None):
    """Bind at first successful start or explicit review. Never silently rebind a chat."""
    c.execute("""CREATE TABLE IF NOT EXISTS dsh_context(
        session_hash TEXT PRIMARY KEY, project TEXT NOT NULL, investigation TEXT NOT NULL)""")
    row = c.execute("SELECT project,investigation FROM dsh_context WHERE session_hash=?",
                    (cfg["session"],)).fetchone()
    if row and (row[0] != cfg["project"] or (key and row[1] != key)):
        reject("session_mismatch", "当前对话已绑定另一项目或工单。请回到原对话，或在目标项目新建对话。")
    if not row:
        if not key:
            reject("unbound_session", "当前对话尚未关联调查。请按工单号恢复调查，或指定本项目完整 D2 票号。")
        c.execute("INSERT INTO dsh_context VALUES (?,?,?)", (cfg["session"], cfg["project"], key))
    return row[1] if row else key


def linked(book, c, cfg):
    key = binding(c, cfg)
    row = book.get(c, key, cfg["project"])
    state = handoff.metadata(c, key)
    require(state.get("kind") == "investigation" and row["issue"] == state["issue"], "调查关联不一致")
    return state


def review_ticket(book, c, cfg, key):
    if key is None:
        key = linked(book, c, cfg).get("ticket")
        if not key:
            reject("not_ready", "本次调查还没有 D2，先检查综合是否完成。")
    require(isinstance(key, str) and re.fullmatch("[0-9a-f]{32}", key), "票号无效")
    if not c.execute("""SELECT 1 FROM requests r JOIN packets p ON r.id=p.id
                        WHERE r.id=? AND r.project=? AND p.kind='d2'""", (key, cfg["project"])).fetchone():
        reject("ticket_mismatch", "本项目没有该 D2，请核对当前工作区和完整票号。")
    return key


def investigation(book, cfg, op, args):
    project = cfg["project"]
    if op == "start":
        require(set(args) <= {"issue", "question"}, "仅接收工单和问题")
        question = args.get("question", "")
        require(isinstance(question, str), "问题需要文本")
        issue = args.get("issue")
        if issue is None:
            with book.tx() as c:
                issue = linked(book, c, cfg)["issue"]
        state = flow.start(book, project, valid(issue), question,
                           bind=lambda c, key: binding(c, cfg, key))
    else:
        with book.tx() as c:
            issue = linked(book, c, cfg)["issue"]
        if args.get("issue", issue) != issue:
            reject("session_mismatch", "工单号与当前对话不符，请为不同工单新建对话。")
        if op == "recover":
            require(set(args) <= {"issue", "draft", "offset"}
                    and all(type(v) is int and v >= 0 for k, v in args.items() if k != "issue"),
                    "草稿编号或偏移无效")
            return flow.recover(book, project, issue, args.get("draft", 0), args.get("offset", 0))
        require(op == "advance" and set(args) <= {"issue", "revision", "data"}
                and {"revision","data"} <= set(args), "缺少 revision 或 data")
        state = flow.advance(book, project, issue, args["revision"], args["data"])
    state["project"] = project
    state.pop("review_command", None)
    if "protocol" in state:
        state["protocol"] = state["protocol"].replace("advance_investigation", "caseweave_advance_investigation")
    state["next"] = (state["next"].replace("advance_investigation", "caseweave_advance_investigation")
                     .replace("recover_draft", "caseweave_recover_draft"))
    if (state.get("ticket") and state.get("review", {}).get("status", "pending") == "pending"
            and state.get("accepted") is not False and not state.get("local_only")):
        state["next"] = ("交付报告、限制和票号。新完成调查且用户没有要求仅本地时，或用户明确要求复审时，"
                         "仅调用一次 caseweave_review，无需参数。等待用户选择，禁止代选、轮询或自动重试。"
                         "对照复审意见与原结论，说明证据缺口。")
    return state
