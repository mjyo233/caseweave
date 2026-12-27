"""Sequential cold D2 experiments. Dry by default, journal before each launch."""
import argparse
import fcntl

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile

from lab import HERE, export, load, nova, open_folder, require


def batch(args):
    require(len(set(args.cases)) == len(args.cases), "重复题号")
    for case in args.cases:
        nova.CASE = case
        with tempfile.TemporaryDirectory() as tmp:
            files = nova.fixture(Path(tmp), True)
            print(case, len(files), "files OK")
    if not args.run:
        print("仅离线校验。正式执行每题最多启动一次 DSH 和一次 Codex。")
        return
    folder = Path.home() / "caseweave-exports" / args.name
    folder.mkdir(parents=True, exist_ok=True)
    journal = folder / "batch.json"
    with (folder / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        data = load(folder, journal.name) if journal.exists() else dict(
            cases=args.cases, model=args.model, runs={})
        require(data["cases"] == args.cases and data["model"] == args.model,
                "批次参数已改变，请核对批次名")

        def save():
            tmp = folder / "batch.tmp"
            nova.write(tmp, data)
            tmp.replace(journal)

        def pack():
            dest = folder / "results.zip"
            with zipfile.ZipFile(dest, "w") as archive:
                archive.write(journal, journal.name)
                for case_id in args.cases:
                    for p in folder.glob(case_id + "-D2-nova-*.zip"):
                        archive.write(p, p.name)
            print(dest, flush=True)

        for case in args.cases:
            nova.CASE = case
            if case in data["runs"]:
                print("跳过已启动项", case, data["runs"][case]["status"])
                continue
            row = data["runs"][case] = dict(status="started", archive=nova.archive_sha())
            save()
            start = time.monotonic()
            cmd = [sys.executable, str(HERE), "--case", case, "--order", "D2",
                   "--model", args.model, "--run"]
            with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as p:
                for line in p.stdout:
                    print(line, end="", flush=True)
                    if line.startswith("结果目录 "):
                        row["dir"] = line.strip().split(" ", 1)[1]
                        save()
            row.update(wall_s=round(time.monotonic()-start, 2), exit=p.returncode,
                       status="failed")
            save()
            if row.get("dir") and (Path(row["dir"]) / "usage.json").is_file():
                src = Path(row["dir"])
                meta = load(src, "run.json")
                require(nova.matches(meta) and meta["order"] == "D2", "批次材料不匹配")
                usage = load(src, "usage.json")
                d2 = usage.get("D2", {})
                ds = usage["DS"]
                row.update(status=d2.get("status", ds["status"]) if p.returncode else "ok",
                           ds_observed=ds["audit"]["fields"]["total"]["observed"],
                           ds_total=ds["total"], ds_tools=ds["tools"],
                           astra={k: d2.get(k) for k in
                                  ("input", "cached", "uncached_input", "output", "reasoning", "total")})
                if p.returncode and row["status"] == "ok":
                    row["status"] = "failed"
                save()
                export(src, folder, compact=True)
            pack()
            if p.returncode:
                print("本次已停止。同名批次再次运行只处理从未启动的题，失败项请单独处理。")
                break
        pack()
        if args.open:
            open_folder(folder)
        return int(any(r["status"] != "ok" for r in data["runs"].values()))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="+", choices=nova.CASES[1:])
    parser.add_argument("--model", default="gpt-6-astra")
    parser.add_argument("--name")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    if args.run and not (args.name and args.name.replace("-", "").isalnum()):
        parser.error("--run 必须指定唯一批次名 --name（字母、数字、短横线）")
    try:
        sys.exit(batch(args))
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(str(exc))
