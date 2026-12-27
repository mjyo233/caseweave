import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

root = Path(sys.argv[1]).resolve()
files = {
    p.relative_to(root).as_posix(): p
    for p in root.rglob("*")
    if p.is_file() and not p.is_symlink() and p.name != "replay"
}
m = FastMCP("nova", log_level="WARNING")


@m.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, openWorldHint=False
    )
)
def tree(prefix: str = "") -> str:
    """List project paths and line counts starting with prefix. For profiles, pass a specific filename or prefix."""
    return "\n".join(
        f"{n} {sum(1 for _ in p.open())}"
        for n, p in sorted(files.items())
        if n.startswith(prefix) and (prefix or not n.startswith("profiles/"))
    ) + (" plus profiles/board_NNN.c for 000..215" if not prefix and "profiles/board_000.c" in files else "")


@m.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, openWorldHint=False
    )
)
def read(paths: list[str], start: int = 1, end: int = 120) -> str:
    """Read one or more files by relative path and optional inclusive 1-based range. Total 12000 character cap."""
    s = []
    for name in paths[:16]:
        if name not in files:
            s.append("Missing " + name)
            continue
        s.append(name)
        for n, l in enumerate(files[name].open(), 1):
            if n > end:
                break
            if n >= start:
                s.append(str(n) + " " + l.rstrip())
            if len(s) >= 350:
                break
    return "\n".join(s)[:12000]


@m.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, openWorldHint=False
    )
)
def grep(
    terms: list[str], prefix: str = "", limit: int = 16, last: bool = False
) -> str:
    """Literal search, AND across all terms on one line, optional path prefix. Returns count, first or last matches. For OR issue separate calls."""
    matches = []
    for name, p in sorted(files.items()):
        if name.startswith(prefix):
            for n, l in enumerate(p.open(), 1):
                if all(t in l for t in terms):
                    matches.append(f"{name}:{n} {l.rstrip()}")
    k = max(1, min(60, limit))
    return (
        str(len(matches))
        + " matches\n"
        + "\n".join(matches[-k:] if last else matches[:k])
    )


if __name__ == "__main__":
    m.run(transport="stdio")
