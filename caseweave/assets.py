"""Operator-managed, project-scoped read-only evidence directories."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import os
import stat

from .core import require, valid


class NotGranted(ValueError):
    pass


def install(c):
    c.execute("""CREATE TABLE IF NOT EXISTS asset_roots(
        project TEXT, alias TEXT, root TEXT NOT NULL, device TEXT, inode TEXT,
        enabled INTEGER NOT NULL, PRIMARY KEY(project, alias))""")


def separate(root, other):
    require(not root.is_relative_to(other) and not other.is_relative_to(root),
            "外部材料目录不得与账本、项目或插件目录重叠")


def outside_assets(c, path):
    for row in c.execute("SELECT root FROM asset_roots WHERE enabled=1"):
        separate(Path(row[0]), path)


def manage(book, action, project, alias=None, directory=None):
    """Only the operator CLI configures roots. No model-facing mutation API."""
    valid(project)
    with book.tx() as c:
        projects = dict(c.execute("SELECT name,root FROM projects"))
        require(project in projects, "未注册的项目")
        if action == "list":
            return dict(c.execute("SELECT alias,root FROM asset_roots WHERE project=? AND enabled=1",
                                  (project,)))
        valid(alias)
        if action == "revoke":
            changed = c.execute("UPDATE asset_roots SET enabled=0 WHERE project=? AND alias=? AND enabled=1",
                                (project, alias))
            require(changed.rowcount == 1, "本项目无此授权")
            return
        require(action == "grant", "未知操作")
        path = Path(directory).expanduser()
        require(path.is_absolute() and path.parent != path and path.resolve(strict=True) == path
                and path != Path.home() and path.is_dir() and str(path).isprintable(),
                "请指定限定范围的实际绝对目录，不得使用符号链接、根目录或主目录")
        separate(path, book.home)
        for root in projects.values():
            separate(path, Path(root))
        info = path.stat()
        identity = str(path), str(info.st_dev), str(info.st_ino)
        previous = c.execute("SELECT root,device,inode FROM asset_roots WHERE project=? AND alias=?",
                             (project, alias)).fetchone()
        # Never reassign a name that may appear in frozen snapshots.
        require(not previous or tuple(previous) == identity, "该别名曾绑定其他目录，请换新别名")
        c.execute("""INSERT INTO asset_roots VALUES(?,?,?,?,?,1)
                     ON CONFLICT(project, alias) DO UPDATE SET enabled=1""", (project, alias, *identity))


@contextmanager
def opened(c, project, name, *, probe=False):
    """Pin each parent and open the final file without following links."""
    alias, *parts = name[1:].split("/")
    valid(alias)
    if parts and not parts[-1] and probe:
        parts.pop()
    require((parts or probe) and all(p and not p.startswith(".") and ":" not in p and "\\" not in p
                                      for p in parts), "请用 @别名/非隐藏相对路径 引用外部材料")
    row = c.execute("SELECT root,device,inode FROM asset_roots WHERE project=? AND alias=? AND enabled=1",
                    (project, alias)).fetchone() if c is not None else None
    if not row:
        raise NotGranted(f"@{alias} 未授权。停止读取该资产，说明所需目录和用途，请本人登记别名并按宿主能力限定只读范围。"
                         "拒绝时记录缺口，不扩大范围、不搜索账本、不提权。")
    require(os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"),
            "系统不支持安全目录读取，请在 Linux 或 WSL 注册外部材料")
    root = Path(row[0])
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        with ExitStack() as opened_dirs:
            def descend(part, parent):
                fd = os.open(part, flags | os.O_DIRECTORY, dir_fd=parent)
                opened_dirs.callback(os.close, fd)
                return fd

            fd = None
            for part in root.parts:
                fd = descend(part, fd)
            info = os.fstat(fd)
            require((str(info.st_dev), str(info.st_ino)) == tuple(row[1:]), "授权目录已变化，请本人核对")
            for part in parts[:-1]:
                fd = descend(part, fd)
            if parts:
                mode = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False).st_mode
                require(stat.S_ISREG(mode) or (probe and stat.S_ISDIR(mode)),
                        "外部引用须为普通文件或预检目录，禁止链接和特殊文件")
                fd = os.open(parts[-1], flags, dir_fd=fd)
                opened_dirs.callback(os.close, fd)
                info = os.fstat(fd)
            if stat.S_ISDIR(info.st_mode):
                require(probe and (not parts or parts[-1].lower() != "issue.md"),
                        "外部引用需要文件，目录仅可用于预检")
            else:
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not name.endswith("/"),
                        "外部引用需要无硬链接的普通文件")
            yield fd
    except FileNotFoundError:
        raise FileNotFoundError(f"外部材料 {name} 不存在") from None
    except OSError:
        raise ValueError(f"外部材料 {name} 无法安全读取，请检查路径、授权和符号链接") from None
