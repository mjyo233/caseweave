"""Recover a cold D2 investigation offline. --run authorizes one Codex review."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import zipfile

from lab import HERE, load, nova, require
from checkpoint import PRIMARY

BASE = ("run.json", "usage.json", "job.txt")


def import_files(src, dst):
    if src.is_dir():
        root = src / "checkpoints" / "DS"
        info = load(root, "index.json")
        require(info["state"] != "running", "任务尚在运行或异常中断，请先核对进程")
        for n in BASE:
            (dst/n).write_text(nova.checked_output(src, n, 8_000_000))
        for n in PRIMARY:
            entry = info["latest"].get(n)
            require(entry, "缺少 " + n)
            h = entry["sha256"]
            require(isinstance(h, str) and len(h)==64 and all(c in "0123456789abcdef" for c in h),
                    "检查点摘要格式错误")
            p = root/(n+"."+h)
            require(p.resolve() == p and p.is_file(), "检查点路径异常")
            data = p.read_bytes()
            require(hashlib.sha256(data).hexdigest() == h, "检查点内容已变化")
            (dst/n).write_bytes(data)
        return "checkpoints/DS"
    with zipfile.ZipFile(src) as archive:
        entries = archive.namelist()
        require(len(set(entries)) == len(entries), "压缩包中存在重名文件")
        groups = {n[:-len("ds-report.md")] for n in entries
                  if n.split("/")[-1] == "ds-report.md"}
        complete = [g for g in groups if all(g+n in entries for n in PRIMARY)]
        require(len(complete) == 1, "需要且只允许一套完整 DS 成果，禁止混用不同调查")
        group = complete[0]
        for n in (*BASE, *PRIMARY):
            path = n if n in BASE else group+n
            require(path in entries and archive.getinfo(path).file_size <= 8_000_000,
                    "缺少或超过交接导入上限 " + n)
            (dst/n).write_bytes(archive.read(path))
        return group


def prepare(src, base):
    with nova.offline_check(base) as check:
        return _prepare(src, base, check)


def _prepare(src, base, check):
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=base, prefix="import-") as tmp:
        dst = Path(tmp).resolve()
        group = import_files(src, dst)
        meta = load(dst,"run.json")
        usage = load(dst,"usage.json")
        status = usage["DS"]["status"]
        case = meta["case"]
        require(case in nova.CASES[1:] and meta["order"] == "D2" and meta["check"] is False
                and not meta.get("from_ds") and "D2" not in usage
                and status in ("failed","timeout","unverified","invalid-evidence"),
                "仅支持初审前停止的新题冷启动 D2")
        nova.CASE = case
        require(nova.matches(meta), "题包不一致")
        job = nova.checked_output(dst,"job.txt")
        hashes = {n: hashlib.sha256(nova.checked_output(dst,n).encode()).hexdigest()
                  for n in (*PRIMARY,"job.txt")}
        for name, old in meta.get("input_sha256", {}).items():
            require(hashes.get(name) == old, "原始摘要不一致 " + name)
        nova.fixture(dst,True)
        (dst/"job.txt").write_text(job)
        recovery = dict(source=src.name, group=group, original_status=status,
                        scope="revalidated artifacts only", hashes=hashes)
        nova.write(dst/"recovery.json", recovery)
        meta.update(recovery=recovery, review_plan=True, review_origin="cold", input_sha256=hashes)
        nova.write(dst/"run.json",meta)
        usage["DS"].update(status="unverified", original_status=status)
        nova.write(dst/"usage.json", usage)
        nova.restore(dst, check, meta["model"], "D2")
        for n in ("validation.json", "review.json"):
            (dst/n).write_bytes((Path(check)/n).read_bytes())
        target = dst.with_name("recovered-"+dst.name)
        require(not target.exists(),"恢复目录冲突")
        dst.rename(target)
        return target,case,meta["model"]


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("--run",action="store_true")
    args = parser.parse_args()
    try:
        dst,case,model = prepare(args.source.expanduser().resolve(strict=True),
                                 Path.home()/".local/state/caseweave-bench")
        cmd = [sys.executable,str(HERE),"--case",case,"--order","D2",
               "--model",model,"--from-ds",str(dst),"--run"]
        print("已离线核验交接材料，保留原始失败记录",dst,flush=True)
        if args.run:
            sys.exit(subprocess.call(cmd))
        print("只运行一次 Codex 复审",shlex.join(cmd))
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        sys.exit(f"停止恢复，原件未修改。{exc}")
