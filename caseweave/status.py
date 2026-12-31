"""Offline and Host diagnostics. Do not initialize the ledger or start a CLI."""
import os
import shutil
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import routing
from .core import Book, LIMIT, require

VERSION = "0.4.4"


class Snapshot(Book):
    def __init__(self, home, limit):
        self.home = Path(home).expanduser().resolve()
        self.db = self.home / "cases.sqlite3"
        self.limit = min(int(os.environ.get("CASEWEAVE_CENTS", LIMIT)), limit)
        require(self.limit >= 0, "预算不能为负")

    @contextmanager
    def tx(self):
        yield self.connection


def client_path(path, roots):
    return os.pathsep.join(p for p in path.split(os.pathsep) if os.path.isabs(p)
                           and not any(Path(p).resolve().is_relative_to(root) for root in roots))


def inspect(config, request=None, project=None):
    host = request is not None
    data = dict(version=VERSION, mode="multi" if host else "doctor",
                ledger="unavailable", authentication="unchecked")
    if host:
        if request.get("op") == "readout":
            require(isinstance(request.get("args"), dict), "结果查询需要参数对象")
        else:
            require(request.get("args") == {}, "状态查询不接受参数")
        if config.get("version") != VERSION:
            return dict(data, status="version_mismatch", action="请重新生成补丁并重启 DSH。")
    book = Snapshot(config["home"], config["limit"])
    if not book.db.is_file():
        return dict(data, status="no_ledger", action="请核对 --home，首次使用请本人注册工程。")
    try:
        c = sqlite3.connect(book.db.as_uri()+"?mode=ro", uri=True, timeout=2)
        book.connection = c
        try:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("BEGIN")
            roots = [Path(x[0]) for x in c.execute("SELECT root FROM projects")]
            path = client_path(config["path"], roots)
            clients = {e: bool(path and shutil.which(e, path=path)) for e in ("codex","claude")}
            data.update(budget=book.budget(c), ledger="readable", clients=clients)
            if host:
                data.update(auto_register=config.get("auto_register") is True,
                            soft_budget=config.get("soft_budget") is True)
                cfg = routing.context(book, config, request)
                project = cfg["project"]
            if project:
                book.root(project)
                data["project"] = project
            if not host:
                return dict(data, status="ok", action="仅检查当前 Python 环境，未检测 Host 加载状态、登录或额度。")
            bound = None
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dsh_context'").fetchone():
                bound = c.execute("SELECT project,investigation FROM dsh_context WHERE session_hash=?",
                                  (cfg["session"],)).fetchone()
            if request.get("op") == "readout":
                from . import delivery
                return delivery.readout(c, project, bound, request["args"])
            if not bound:
                issues = [r[0] for r in c.execute("""SELECT issue FROM requests r JOIN packets p ON r.id=p.id
                    WHERE project=? AND p.kind='investigation' ORDER BY r.rowid DESC LIMIT 8""",(project,))]
                return dict(data, status="ok", binding="unbound", recent_issues=issues,
                            action="尚未绑定。新调查可直接启动，恢复时由用户指定本项目工单，勿猜测。")
            if bound[0] != project:
                routing.reject("session_mismatch","对话已绑定其他项目，请新开对话。")
            from .handoff import metadata
            state = metadata(c,bound[1])
            source = book.get(c,bound[1],project)
            require(state["kind"]=="investigation" and state["issue"]==source["issue"],"调查状态异常")
            data.update(binding="bound",issue=source["issue"],phase=state["phase"],revision=state["revision"],
                        revised="amendment" in state)
            action = "可继续调查。" if state["phase"]!="done" else "可读取已保存的结论。"
            if state.get("ticket"):
                ticket = book.get(c,state["ticket"],project)
                require(metadata(c,ticket["id"]).get("investigation")==source["id"],"复审关联异常")
                data["review"] = ticket["status"]
                action = {"running":"仍在执行，勿重复派发。","pending":"等待本人决定是否复审。",
                          "failed":"查看失败原因，确认计费与权限后由本人决定是否恢复。短时间勿自动重试。",
                          "done":"可读取修订结果。" if data["revised"] else "已复审，恢复本地调查查看下一步。"}.get(ticket["status"],action)
            if state["phase"] == "done":
                from . import delivery
                saved = delivery.read(c, bound[1], project)
                data.update(delivery_status=saved["status"], draft_id=saved["draft_id"])
                if saved["status"] in ("revision_draft", "reviewed_with_gaps"):
                    action = "原报告与复审已保存。可用 caseweave_delivery 读取未验收草稿和缺口，勿重新复审。"
            return dict(data,status="ok",action=action+" 本次只报告状态，不执行其他操作。")
        finally:
            c.close()
    except routing.RouteError as e:
        return dict(data,status=e.status,action=str(e))
    except sqlite3.Error:
        return dict(data,status="ledger_unavailable",action="请检查账本版本、权限或占用状态，勿重复派发。")
    except (OSError,KeyError,ValueError,TypeError):
        return dict(data,status="workspace_unavailable",action="请核对注册项目、实际路径和调查关联。")
