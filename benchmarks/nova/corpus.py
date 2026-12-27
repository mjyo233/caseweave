"""Offline catalogue and content-addressed blind fixture validation, no model clients."""
import hashlib
import json
from io import BytesIO
from pathlib import Path, PurePosixPath
import zipfile

HERE = Path(__file__).resolve().parent
# name, pinned archive digest, storage format, cases
PACKS = (
    ("Relay10", "46f0aa07a2361a08e3ad1aa9d34ace9d7b7d45353cc8ff1efb12a6fe48f9aad2",
     "paths", tuple(f"R{i:02}" for i in range(1, 11))),
    ("Delta", "2d12d760b636c5b9ec36d9c481dd691a731d426ff169f7ee9a3d7d4effcc7030",
     "paths", ("R11", "R12", "R13")),
    ("Mosaic", "008038473ce1f91872c3e065ffbada09d0268fe2247853a8119c16c64654ab12",
     "objects", ("R14", "R15", "R16")),
    ("Harbor", "4286e4783f91084e7ed9e1a53d6a60c73bb55e812ac8131fe26a6ae691f19fcc",
     "objects", ("R17", "R18", "R19")),
)
INDEX = {case: pack for pack in PACKS for case in pack[3]}
if len(INDEX) != sum(len(p[3]) for p in PACKS):
    raise ValueError("duplicate case ID")


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def valid_path(name):
    path = PurePosixPath(name)
    banned = {"judge", "answers", "solution", "oracle", "manifest.json", "job.txt"}
    return (name == str(path) and bool(path.parts) and not path.is_absolute()
            and all(part.isprintable() and not part.startswith(".")
                    and part.lower() not in banned and not part.endswith((" ", "."))
                    and not any(c in part for c in '\\:*?"<>|') for part in path.parts))


def digest(b):
    return hashlib.sha256(b).hexdigest()


def read(case):
    family, expected, mode, cases = INDEX[case]
    raw = (HERE / (family + "-blind.zip")).read_bytes()
    need(digest(raw) == expected, family + " 盲测包摘要不符")
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        index = json.loads(archive.read("manifest.json"))
        need(set(index) == set(cases), "题号不符")
        names = {"manifest.json"}
        for key, entries in index.items():
            need("ISSUE.md" in entries, "缺少题面")
            need(len(set(n.casefold() for n in entries)) == len(entries), "Windows 路径冲突")
            for n, h in entries.items():
                need(valid_path(n), "非法路径 " + n)
                names.add(f"objects/{h}" if mode == "objects" else f"{key}/{n}")
        need(names == set(archive.namelist()) and len(names) == len(archive.namelist()),
             "重复、缺失或未登记文件")
        files = {}
        for n, h in index[case].items():
            data = archive.read(f"objects/{h}" if mode == "objects" else f"{case}/{n}")
            need(digest(data) == h and b"\0" not in data, "材料摘要或内容异常 " + n)
            data.decode("utf-8")
            files[n] = data
        return index[case], files


def stage(case, root):
    manifest, files = read(case)
    for name, data in files.items():
        dest = root / name
        need(root.resolve() in dest.resolve().parents, "目录越界")
        dest.parent.mkdir(exist_ok=True, parents=True)
        with dest.open("xb") as stream:
            stream.write(data)
    return manifest


def stats(case):
    manifest, files = read(case)
    code = [n for n in files if n.endswith((".py", ".c", ".h", ".cpp", ".rs"))]
    logs = [n for n in files if n.endswith(".log")]
    return dict(case=case, family=INDEX[case][0], files=len(files), source_files=len(code),
                source_lines=sum(len(files[n].splitlines()) for n in code),
                vendor_lines=sum(len(files[n].splitlines()) for n in code if n.startswith("vendor/")),
                log_lines=sum(len(files[n].splitlines()) for n in logs),
                bytes=sum(map(len, files.values())),
                snapshot=digest(json.dumps(manifest, sort_keys=True).encode()))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*")
    args = parser.parse_args()
    for key in args.cases or INDEX:
        if key not in INDEX:
            parser.error("unknown case " + key)
        print(json.dumps(stats(key)))
