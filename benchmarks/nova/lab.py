"""Offline recovery and export for Nova runs. No model clients."""
import argparse
import hashlib
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("nova_runner", HERE / "__main__.py")
nova = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nova)
require = nova.require


def load(root, name):
    return json.loads(nova.checked_output(root, name, 8_000_000))


def find_run(base, case, arm, failed):
    hits = []
    for src in base.glob("nova-*"):
        try:
            meta = load(src, "run.json")
            if (meta.get("case", "R7") != case or meta.get("order") != arm
                    or meta.get("check") is not False or (failed and meta.get("repair"))):
                continue
            usage = load(src, "usage.json")
            if failed:
                if usage["DS"]["status"] != "invalid-evidence" or arm in usage:
                    continue
            elif usage.get(arm, {}).get("status") != "ok":
                continue
            hits.append(((src / "usage.json").stat().st_mtime_ns, src))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    require(hits, f"没有匹配的 {case} {arm} 记录")
    return max(hits)[1]


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def propose(ref, lines):
    """Allow nearby unique literal expansion or unique in-range whitespace repair."""
    a, b, anchor = ref["start"], ref["end"], ref["anchor"]
    require(type(a) is int and type(b) is int and 1 <= a <= b < a + 50
            and isinstance(anchor, str) and 4 <= len(anchor.strip()) <= 100,
            "引用格式无效")
    if b > len(lines):
        return None
    if any(anchor in s for s in lines[a-1:b]):
        return ref
    hits = [i for i, s in enumerate(lines, 1) if anchor in s]
    if len(hits) == 1 and a-3 <= hits[0] <= b+3:
        start, end = min(a, hits[0]), max(b, hits[0])
        if end-start < 50:
            return dict(ref, start=start, end=end)
    # No token substitution, case folding, numeric correction or fuzzy matching.
    if not hits:
        same = [s.strip() for s in lines[a-1:b] if s.split() == anchor.split()]
        if len(same) == 1 and len(same[0]) <= 100:
            return dict(ref, anchor=same[0])
    return None


def repair(src):
    with nova.offline_check(src.parent) as check:
        return _repair(src, check)


def _repair(src, check):
    meta = load(src, "run.json")
    usage = load(src, "usage.json")
    require(meta["order"] == "D2" and meta.get("review_origin") == "cold"
            and meta.get("check") is False and nova.matches(meta)
            and usage["DS"]["status"] == "invalid-evidence" and "D2" not in usage,
            "仅支持同题冷启动 D2 在初审前的引用失败")
    names = ["ds-report.md", "ds-refs.json", "ds-review.json", "job.txt"]
    inputs = {n: nova.checked_output(src, n) for n in names}
    require(all(meta["input_sha256"][n] == digest(v) for n, v in inputs.items()),
            "原始交接文件摘要不一致")
    changes, blocked = [], []
    with tempfile.TemporaryDirectory(dir=src.parent, prefix="work-") as tmp:
        dst = Path(tmp)
        manifest = nova.fixture(dst, True)
        for name, expected in manifest.items():
            p = src / "testbed" / name
            require(p.resolve() == p and hashlib.sha256(p.read_bytes()).hexdigest() == expected,
                    "原始材料变更 " + name)
        refs = json.loads(inputs["ds-refs.json"])
        for i, ref in enumerate(refs, 1):
            require(ref["file"] in manifest, "引用路径无效")
            lines = (dst / "testbed" / ref["file"]).read_text().splitlines()
            new = propose(ref, lines)
            if new == ref:
                continue
            print(f"#{i}", ref, "=>", new or "未找到唯一安全修正")
            if not new:
                blocked.append(i)
                for n in range(max(1, ref["start"]-2), min(len(lines), ref["end"]+2)+1):
                    print(n, repr(lines[n-1][:180]))
                continue
            changes.append(dict(index=i, before=ref, after=new))
            refs[i-1] = new
        require(not blocked and changes, "无法无歧义修复或未发现可修复项")
        for n, text in inputs.items():
            (dst / n).write_text(text)
        nova.write(dst / "ds-refs.json", refs)
        audit = dict(source=str(src), original=meta["input_sha256"]["ds-refs.json"],
                     changes=changes, policy="nearby-v1")
        meta["repair"] = audit
        meta["input_sha256"]["ds-refs.json"] = digest(nova.checked_output(dst, "ds-refs.json"))
        nova.write(dst / "run.json", meta)
        nova.write(dst / "usage.json", usage)
        nova.write(dst / "repair.json", audit)
        nova.restore(dst, check, meta["model"], "D2")
        shutil.copyfile(Path(check) / "validation.json", dst / "validation.json")
        final = dst.with_name("fixed-" + dst.name)
        require(not final.exists(), "目标已存在")
        dst.rename(final)
        return final


def export(src, folder, compact=False):
    meta = load(src, "run.json")
    case, arm = meta["case"], meta["order"]
    require(case in nova.CASES and arm in nova.SINGLE_ARMS and nova.matches(meta), "题包不符")
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{case}-{arm}-{src.name}.zip"
    names = ["run.json", "usage.json", "usage.csv", "comparison.json", "validation.json",
             "repair.json", "ds-refs.json", "ds-review.json", "job.txt", "ds-report.md",
             "chain-job.txt", "ds-chain.json", "review.json", "d2-baseline.json",
             "chain-error.json", "dispatch.json", "acceptance.json", "evidence-bank.json",
             "ds-audit.json", "ds-target.json", "rca.json", arm+".answer.txt", arm+".prompt.txt"]
    with zipfile.ZipFile(file, "w", compression=zipfile.ZIP_DEFLATED) as z:
        # Include only named public deliverables. Never export client streams or local paths.
        for root in sorted((src/"checkpoints").glob("*")):
            if root.is_symlink() or not root.is_dir():
                continue
            index = load(root, "index.json")
            index.pop("workspace", None)
            z.writestr("checkpoints/"+root.name+"/index.json", json.dumps(index))
            for n, item in index["latest"].items():
                if n not in {"ds-report.md","ds-refs.json","ds-review.json","ds-chain.json",
                             "ds-target.json","ds-audit.json"} or (src/n).exists():
                    continue
                h = item["sha256"]
                if not (len(h)==64 and all(c in "0123456789abcdef" for c in h)):
                    continue
                try:
                    text = nova.checked_output(root,n+"."+h,8_000_000)
                except (OSError, ValueError):
                    print("产物仅在本地检查点保留",n)
                    continue
                z.writestr("checkpoints/"+root.name+"/"+n,text)
        for n in names:
            if (src / n).is_file():
                try:
                    z.writestr(n, nova.checked_output(src, n, 8_000_000))
                except (ValueError, OSError):
                    print("未导出，仅本地保存",n)
        if not compact:
            with tempfile.TemporaryDirectory() as tmp:
                for n, expected in nova.fixture(Path(tmp), True).items():
                    p = src / "testbed" / n
                    require(p.resolve() == p and hashlib.sha256(p.read_bytes()).hexdigest() == expected,
                            "题包文件不一致")
                    z.write(p, "testbed/" + n)
    print(file)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["repair", "pack"])
    parser.add_argument("case", choices=nova.CASES[1:])
    parser.add_argument("arm", choices=nova.SINGLE_ARMS, nargs="?", default="D2")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    nova.CASE = args.case
    base = Path.home() / ".local/state/caseweave-bench"
    folder = Path.home() / "caseweave-exports"
    src = (args.source or find_run(base, args.case, args.arm, args.action == "repair")).resolve()
    meta = load(src, "run.json")
    require(nova.matches(meta) and meta["order"] == args.arm, "来源题号或组别不符")
    print("来源", src)
    if args.action == "repair":
        try:
            dst = repair(src)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            print("已停止修复，原目录不变", exc)
            export(src, folder, True)
            if args.open:
                open_folder(folder)
            return 1
        print("离线校验通过，未调用模型。请核对修改。仅复审命令如下")
        print(shlex.join([sys.executable, "benchmarks/nova", "--case", args.case, "--order",
                          "D2", "--from-ds", str(dst), "--model", meta["model"], "--run"]))
    else:
        export(src, folder, args.compact)
        if args.open:
            open_folder(folder)


def open_folder(folder):
    subprocess.Popen(["/mnt/c/Windows/explorer.exe",
                      subprocess.check_output(["wslpath", "-w", str(folder)], text=True).strip()])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError) as exc:
        sys.exit(str(exc))
