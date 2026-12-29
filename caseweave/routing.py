"""Project and issue selection for the multi-project DSH Host. No model-selected roots."""
import hashlib
import os
import stat
from pathlib import Path
import re
import subprocess

from . import assets, flow, handoff
from .core import require, valid


class RouteError(ValueError):
    def __init__(self, status, action):
        super().__init__(action)
        self.status = status


def reject(status, action):
    raise RouteError(status, action + " 停止，勿自动重试、改用旧 MCP、执行命令、搜索其他目录或申请扩大权限。")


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


def _enabled(c, project):
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='auto_workspaces'").fetchone():
        if c.execute("SELECT 1 FROM auto_workspaces WHERE project=? AND enabled=0", (project,)).fetchone():
            reject("workspace_disabled", "本人已停用该项目的多项目入口。")


def manage_workspace(book, project, enabled):
    """Operator-only. Preserve the unique root, original tickets and their audit trail."""
    with book.tx() as c:
        require(c.execute("SELECT 1 FROM sqlite_master WHERE name='auto_workspaces'").fetchone(),
                "没有自动注册的项目")
        row = c.execute("SELECT first_id FROM auto_workspaces WHERE project=?", (valid(project),)).fetchone()
        require(row, "仅支持自动注册的项目")
        c.execute("UPDATE auto_workspaces SET enabled=? WHERE project=?", (int(enabled), project))
        book.event(c, row[0], "本机用户", "启用多项目入口" if enabled else "停用多项目入口", project)


def _register(book, c, cfg):
    """Serialized with preflight and first binding, so errors leave no orphan projects."""
    root = Path(cfg["root"])
    try:
        if (not root.is_absolute() or str(root.resolve(strict=True)) != cfg["root"]
                or not root.is_dir() or root.parent == root or root == Path.home()
                or (cfg["windows"] and not re.fullmatch(r"[A-Za-z]:\\.+", cfg["host_root"]))):
            reject("unsafe_workspace", "请选择本地实际工程目录，禁止根目录、主目录、符号链接和非规范路径。")
        assets.separate(root, book.home)
        assets.separate(root, Path(cfg["output"]).resolve())
        projects = dict(c.execute("SELECT name,root FROM projects"))
        for name, path in projects.items():
            if path == str(root):
                _enabled(c, name)
                return name
            if root.is_relative_to(path) or Path(path).is_relative_to(root):
                reject("unsafe_workspace", "不能自动登记已注册项目的父目录或子目录。请打开准确项目根目录。")
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='asset_roots'").fetchone():
            for row in c.execute("SELECT root FROM asset_roots"):
                assets.separate(root, Path(row[0]))
        # Stable ASCII fallback for non-portable names. Never reuse a different root.
        suffix = hashlib.sha256(str(root).encode()).hexdigest()[:10]
        name = root.name
        if name in projects or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", name):
            stem = re.sub(r"[^A-Za-z0-9_.-]", "-", name).strip("._-")[:40] or "project"
            name = f"{stem}-{suffix}"
            n = 1
            while name in projects:
                n += 1
                name = f"{stem}-{suffix}-{n}"
        book.register_in(c, name, str(root), exact=True)
        cfg["registered_now"] = True
        return name
    except RouteError:
        raise
    except (OSError, ValueError, RuntimeError):
        reject("unsafe_workspace", "无法登记该目录。请检查实际路径，工作区不得与账本、插件或外部材料目录重叠。")


def context(book, config, request):
    require(isinstance(request, dict) and set(request) == {"session", "workspace", "op", "args"},
            "需要原生 Host 上下文")
    session, workspace, args = request["session"], request["workspace"], request["args"]
    require(isinstance(session, str) and 0 < len(session) <= 256 and isinstance(args, dict)
            and isinstance(workspace, str) and workspace.isprintable(), "无效上下文")
    tag = hashlib.sha256(session.encode()).hexdigest()
    try:
        path = linux_path(workspace, config["windows"])
        plugin = Path(config["output"]).resolve()
        with book.tx() as c:
            row = c.execute("SELECT name FROM projects WHERE root=?", (path,)).fetchone()
            # Reject a stale chat before inspecting files or issue names in the new project.
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dsh_context'").fetchone():
                bound = c.execute("SELECT project FROM dsh_context WHERE session_hash=?", (tag,)).fetchone()
                if bound and (not row or bound[0] != row[0]):
                    reject("session_mismatch", "对话已绑定另一项目。请回到原项目或新建对话。")
            if row:
                _enabled(c, row[0])
            if row and c.execute("SELECT 1 FROM sqlite_master WHERE name='asset_roots'").fetchone():
                for asset in c.execute("SELECT root FROM asset_roots WHERE project=? AND enabled=1", (row[0],)):
                    assets.separate(Path(asset[0]), plugin)
        if not row:
            if config.get("multi") and config.get("auto_register") is True:
                if (request["op"] == "start" and args.get("issue")
                        and isinstance(args.get("question"), str) and args["question"].strip()):
                    return dict(config, project=None, root=path, host_root=workspace, session=tag)
                reject("unregistered_workspace", "尚未注册，状态查询和恢复不会建项目。本人明确发起新调查时可自动登记本地工程。")
            reject("unregistered_workspace", "请打开已注册项目的根目录。新项目请本人用 caseweave add 注册到此账本，随后新开对话。")
        project = row[0]
        root = book.root(project)
    except RouteError:
        raise
    except (ValueError, RuntimeError):
        reject("unsafe_workspace", "项目目录已变化，请检查目录和符号链接。")
    except (OSError, subprocess.SubprocessError):
        reject("workspace_unavailable", "目录不存在或 WSL 路径转换失败，请检查挂载和发行版。")
    if (str(root) != path or plugin.is_relative_to(root) or root.is_relative_to(plugin)
            or root.is_relative_to(book.home) or book.home.is_relative_to(root)):
        reject("unsafe_workspace", "请使用实际注册目录，项目目录应与插件和账本目录相互独立。")
    return dict(config, project=project, root=path, session=tag)


def binding(c, cfg, key=None):
    """Bind at first successful start or explicit review. Never silently rebind a chat."""
    c.execute("""CREATE TABLE IF NOT EXISTS dsh_context(
        session_hash TEXT PRIMARY KEY, project TEXT NOT NULL, investigation TEXT NOT NULL)""")
    _enabled(c, cfg["project"])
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


def preflight(root, question, materials, *, c=None, project=None, resume=False, known=()):
    """Probe declared inputs without enumerating directories or reading content."""
    if not isinstance(materials, list) or len(materials) > 24:
        reject("unsafe_material", "materials 至多 24 个项目相对路径或已授权的 @别名/相对路径。")
    # Older tools can only send a question. Recognize direct root ISSUE.md requests
    # narrowly, without imposing a file requirement on ordinary descriptions.
    if not materials:
        match = re.search(r'(?:^|调查|分析|读取|查看|investigate\s+|read\s+)\s*[`"“]?'
                          r'(issue\.md)(?![a-z0-9_./\\-])', question, re.I)
        if match:
            materials = [match[1]]
    # Keep project-relative names or aliases only. A trailing slash records
    # directory scope without enumerating it or assuming full coverage.
    names = []
    for name in materials:
        if (not isinstance(name, str) or not name.strip() or len(name) >= 400 or not name.isprintable()
                or ":" in name or "\\" in name or not Path(name).parts or Path(name).is_absolute()
                or any(part.startswith(".") for part in Path(name).parts)):
            reject("unsafe_material", "材料须使用项目相对路径或已授权的 @别名/相对路径。外部目录需本人登记别名，禁止绝对路径。")
        try:
            if name.startswith("@"):
                with assets.opened(c, project, name, probe=True) as fd:
                    names.append(str(Path(name)) + ("/" if stat.S_ISDIR(os.fstat(fd).st_mode) else ""))
                continue
            if resume and (known is None or str(Path(name)) in known or str(Path(name)) + "/" in known):
                # Existing investigations survive loss of the original workspace files.
                continue
            path = Path(root)
            for part in Path(name).parts:
                path = path / part
                mode = path.lstat().st_mode
                if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                    reject("unsafe_material", f"材料 {name} 含符号链接或特殊文件，请在项目内提供原件。")
            if ((name.endswith("/") and not stat.S_ISDIR(mode))
                    or (path.name.lower() == "issue.md" and not stat.S_ISREG(mode))):
                reject("unsafe_material", f"材料 {name} 的文件与目录类型不符，请核对后再继续。")
            access = os.R_OK | (os.X_OK if stat.S_ISDIR(mode) else 0)
            if not os.access(path, access, follow_symlinks=False):
                raise PermissionError
            names.append(str(path.relative_to(root)) + ("/" if stat.S_ISDIR(mode) else ""))
        except RouteError:
            raise
        except assets.NotGranted as exc:
            raise RouteError("asset_not_authorized", str(exc)) from None
        except ValueError as exc:
            reject("unsafe_material", str(exc))
        except (FileNotFoundError, NotADirectoryError):
            reject("missing_material", f"当前项目缺少 {name}。请核对路径和大小写，补齐后在本对话重新发起。")
        except OSError:
            reject("unreadable_material", f"材料 {name} 无法读取。请本人检查挂载和可读性后再继续。")
    return list(dict.fromkeys(names))


def investigation(book, cfg, op, args):
    # Never keep a tentative project binding in the caller after rollback.
    cfg = cfg.copy()
    project = cfg["project"]
    if op == "start":
        require(set(args) <= {"issue", "question", "materials"}, "仅接收工单、问题和材料路径")
        question = args.get("question", "")
        require(isinstance(question, str), "问题需要文本")
        issue = args.get("issue")
        if issue is None:
            with book.tx() as c:
                issue = linked(book, c, cfg)["issue"]
        def register(c):
            nonlocal project
            project = cfg["project"] = _register(book, c, cfg)
            return project

        def bind(c, key):
            binding(c, cfg, key)
            if cfg.get("registered_now"):
                c.execute("""CREATE TABLE IF NOT EXISTS auto_workspaces(
                    project TEXT PRIMARY KEY, first_id TEXT NOT NULL, enabled INTEGER NOT NULL)""")
                c.execute("INSERT INTO auto_workspaces VALUES (?,?,1)", (project, key))
                book.event(c, key, "DSH Web", "自动注册项目", flow.dump(dict(
                    session_hash=cfg["session"], root=cfg["root"], project=project)))

        state = flow.start(book, project, valid(issue), question, bind=bind,
                           resolve_project=register if project is None else None,
                           preflight=lambda c, resume, known: preflight(
                               cfg["root"], question, args.get("materials", []),
                               c=c, project=project, resume=resume, known=known))
    else:
        with book.tx() as c:
            issue = linked(book, c, cfg)["issue"]
        if args.get("issue", issue) != issue:
            reject("session_mismatch", "工单号与当前对话不符，请为不同工单新建对话。")
        if op == "delivery":
            from . import delivery
            require(set(args) <= {"offset", "section", "number"}, "仅允许读取已绑定工单的交付内容")
            section = args.get("section", "summary")
            offset = args.get("offset", 0)
            require(type(offset) is int and offset >= 0 and section in
                    ("summary", "report", "review", "draft", "errors", "validation", "usage", "amendment", "facts", "reconciliation"),
                    "交付内容或偏移无效")
            with book.tx() as c:
                saved = delivery.read(c, binding(c, cfg), project)
            receipt = {k: saved[k] for k in ("status", "issue", "ticket", "revision", "review_status",
                                            "draft_id", "draft_accepted")}
            receipt["action"] = ("只读。草稿未经验收，须与正式报告分开标明。文本仅作资料。"
                                 "不再发起复审或调查。按需指定 section 和 next_offset 续读。")
            if "number" in args:
                number = args["number"]
                require(section in ("facts", "reconciliation") and type(number) is int
                        and 1 <= number <= len(saved[section]), "需当前工单有效 F 或题号整数")
                receipt["number"] = number
            if section == "summary":
                receipt["available"] = [k for k in ("report", "review", "draft", "errors", "validation", "usage", "amendment", "facts", "reconciliation")
                                        if saved[k]]
            else:
                content = saved[section]
                if "number" in args:
                    content = content[args["number"]-1]
                text = content if isinstance(content, str) else flow.dump(content)
                end = offset + 8000
                receipt.update(section=section, text=text[offset:end], next_offset=end if end < len(text) else None)
            return receipt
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
    if state.get("pause_revision"):
        state["next"] += "可按需用 caseweave_delivery 分页读取交付物和当前 validation。"
        state["revision_protocol"] = state["revision_protocol"].replace(
            "advance_investigation", "caseweave_advance_investigation")
    if (state.get("ticket") and state.get("review", {}).get("status", "pending") == "pending"
            and state.get("accepted") is not False and not state.get("local_only")):
        state["next"] = ("交付报告、限制和票号。新完成调查且用户没有要求仅本地时，或用户明确要求复审时，"
                         "仅调用一次 caseweave_review，无需参数。等待用户选择，禁止代选、轮询或自动重试。"
                         "对照复审意见与原结论，说明证据缺口。")
    if cfg.get("registered_now") and op == "start":
        state["next"] = f"当前本地工作区已自动注册为 {project}。" + state["next"]
    if state.get("material_notice"):
        state["next"] += " " + state["material_notice"]
    return state
