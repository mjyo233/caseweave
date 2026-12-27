"""Durable local DSH deliverables, independent of handoff admission."""
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import threading
import time

import windows
import diagnostics

PRIMARY = ("ds-report.md", "ds-refs.json", "ds-review.json")
HINT = """
长任务先写 ds-report.md 初稿。每完成一个调查里程碑就更新报告和已有引用，先保存可核实的观察、位置、限制及未完成项。
不要输出内部思考过程。最后补全所需交接文件。若无法完成格式要求也要保留已有报告和引用，不要清空文件。
"""


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        name = f.name
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
    os.replace(name, path)


class Store:
    def __init__(self, out, work, stage, names):
        self.root = out / "checkpoints" / stage
        self.root.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.work, self.names = work, names
        self.start = time.monotonic()
        self.seen = {}
        self.info = dict(stage=stage, state="running", latest={}, errors={},
                         timeout_s=windows.deadline(), workspace=str(work))
        self.update()

    def update(self):
        self.info["elapsed_s"] = round(time.monotonic()-self.start, 2)
        atomic(self.root/"index.json", json.dumps(self.info, indent=2).encode())

    def keep(self, name, stream):
        # Stream even oversized artifacts. Only validation and export impose size limits.
        h, size = hashlib.sha256(), 0
        with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as f:
            pending = Path(f.name)
            try:
                while chunk := stream.read(1024 * 1024):
                    h.update(chunk)
                    size += len(chunk)
                    f.write(chunk)
                f.flush()
                os.fsync(f.fileno())
            except BaseException:
                pending.unlink(missing_ok=True)
                raise
        sha = h.hexdigest()
        last = self.info["latest"].get(name, {})
        if not size or sha == last.get("sha256"):
            pending.unlink()
            return
        target = self.root / (name + "." + sha)
        if not target.exists():
            pending.replace(target)
        else:
            pending.unlink()
        item = dict(name=name, bytes=size, sha256=sha, time=time.time())
        self.info["latest"][name] = item
        with (self.root/"versions.jsonl").open("a") as log:
            print(json.dumps(item), file=log)

    def poll(self):
        for name in self.names:
            p = self.work/name
            try:
                if p.resolve() != p or not stat.S_ISREG(p.lstat().st_mode):
                    self.info["errors"][name] = "unsafe file"
                    continue
                fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as f:
                    s = os.fstat(f.fileno())
                    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
                        self.info["errors"][name] = "unsafe file"
                        continue
                    key = (s.st_ino, s.st_size, s.st_mtime_ns)
                    if self.info["state"] == "running" and self.seen.get(name) == key:
                        continue
                    self.keep(name, f)
                    self.seen[name] = key
                self.info["errors"].pop(name, None)
            except FileNotFoundError:
                continue
            except OSError as exc:
                self.info["errors"][name] = exc.errno
        self.update()

    def finish(self, output):
        if isinstance(output, bytes):
            output = output.decode("utf8", errors="replace")
        for line in (output or "").splitlines():
            try:
                e = json.loads(line.lstrip("\ufeff"))
            except (ValueError, RecursionError):
                continue
            if not isinstance(e, dict) or e.get("type") != "final":
                continue
            text = e.get("text")
            if isinstance(text, str) and text.strip():
                self.keep("final.txt", BytesIO(text.encode("utf8", errors="replace")))


def verify_delivery(out, stage, folder, names):
    """Only admit files that still match the last durable snapshot byte for byte."""
    root = out / "checkpoints" / stage
    index = json.loads((root / "index.json").read_text())
    for name in names:
        entry = index["latest"].get(name)
        path = folder / name
        if (not entry or name in index["errors"] or path.resolve() != path
                or not path.is_file() or path.stat().st_nlink != 1):
            raise ValueError(f"{stage} 缺少有效检查点 {name}")
        sha = entry["sha256"]
        if not re.fullmatch("[a-f0-9]{64}", sha):
            raise ValueError("检查点摘要错误")
        saved = root / (name + "." + sha)
        for file in (saved, path):
            if file.resolve() != file or not file.is_file():
                raise ValueError("检查点路径变化")
            h = hashlib.sha256()
            with file.open("rb") as stream:
                while block := stream.read(1024 * 1024):
                    h.update(block)
            if h.hexdigest() != sha:
                raise ValueError(f"{stage} 交付物与检查点不一致 {name}")


def category(stderr, stdout):
    errors = [stderr or ""]
    for line in stdout.splitlines():
        try:
            e = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(e, dict) and e.get("type") in ("error", "failure"):
            errors.append(line)
    text = "\n".join(errors)
    return diagnostics.classify(text)


def run(out, win, stage, names, interval=5, *, known=()):
    store = Store(out, win/"testbed", stage, names)
    stop = threading.Event()

    lock = threading.Lock()

    def snapshot():
        with lock:
            store.poll()

    def pressure():
        snapshot()
        if "milestone.json" in names:
            # A cooperative signal, never stop a writer in mid-update.
            with (store.work/"context-warning.txt").open("x") as f:
                f.write("请立即提交当前可核验部分，标明未决项，结束本阶段。")

    monitor = diagnostics.Monitor(store.root, pressure, known)

    def backup():
        while not stop.wait(interval):
            try:
                snapshot()
            except OSError as exc:
                print("检查点写入失败", exc.errno, flush=True)

    thread = threading.Thread(target=backup, daemon=True)
    token = windows.observer.set(monitor)
    thread.start()
    state, output = "interrupted", None
    try:
        proc = windows.run(win, False)
        output = proc.stdout
        for channel, stream in (("stdout", output), ("stderr", proc.stderr)):
            if channel not in monitor.channels:
                for line in (stream or "").splitlines():
                    monitor(channel, line)
        state = "failed" if proc.returncode else "returned"
        store.info["exit"] = proc.returncode
        if proc.returncode:
            store.info["category"] = category(proc.stderr, output)
        return proc
    except subprocess.TimeoutExpired as exc:
        state, output = "timeout", exc.stdout
        raise
    finally:
        windows.observer.reset(token)
        stop.set()
        thread.join()
        store.info["state"] = state
        store.info["diagnostics"] = monitor.summary()
        if store.info.get("category") == "unknown":
            store.info["category"] = monitor.reason
        snapshot()
        store.finish(output)
        store.update()
        print("DS 本地存档", store.root, list(store.info["latest"]), flush=True)
