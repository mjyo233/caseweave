"""Run Windows DSH from WSL without handling credentials in Python."""

import base64
import os
import json
import shutil
import subprocess
import sys
from pathlib import Path

PS = r"""
$ErrorActionPreference='Stop'
$OutputEncoding=[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$launcher=$null
foreach ($n in @('dsh.exe','dsh.cmd','dsh.bat')) {
  $c=Get-Command $n -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($c) { $launcher=$c.Source; break }
}
if (!$launcher) {
  $candidate=Join-Path $env:APPDATA 'npm\dsh.cmd'
  if (Test-Path -LiteralPath $candidate -PathType Leaf) { $launcher=$candidate }
}
if (!$launcher) { throw 'Windows dsh.exe or dsh.cmd not found. Check Windows PATH.' }
"""


SYSTEM_PS = Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")


def powershell():
    # appendWindowsPath=false can coexist with working Windows interop.
    launcher = shutil.which("powershell.exe") or shutil.which(str(SYSTEM_PS))
    if not launcher:
        raise ValueError(
            f"找不到 powershell.exe。已检查 PATH 和 {SYSTEM_PS}，请检查 Windows 驱动器挂载位置。"
        )
    return launcher


def deadline():
    seconds = int(os.environ.get("NOVA_DSH_TIMEOUT", "10800"))
    if seconds < 0:
        raise ValueError("NOVA_DSH_TIMEOUT 必须为非负秒数，0 表示不限时")
    return seconds or None


def ps(code, timeout=2700):
    cmd = base64.b64encode((PS + code).encode("utf-16le")).decode()
    launcher = powershell()
    try:
        return subprocess.run(
            [launcher, "-NoProfile", "-NonInteractive", "-EncodedCommand", cmd],
            cwd="/mnt/c" if Path("/mnt/c").is_dir() else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf8",
            errors="replace",
            timeout=timeout,
        )
    except OSError as exc:
        raise ValueError(
            f"找到 {launcher} 但无法启动（{exc.strerror}）。请检查 WSL Windows 互操作和挂载执行权限。"
        ) from exc


def quote(x):
    return "'" + str(x).replace("'", "''") + "'"


def wpath(p):
    return subprocess.check_output(["wslpath", "-w", str(p)], text=True).strip()


def probe():
    if not shutil.which("wslpath"):
        raise ValueError(
            "找不到 wslpath，请在 WSL 发行版中运行并检查 /usr/bin 是否在 PATH。"
        )
    probe = ps(r"""
$v=& $launcher --version
if ($LASTEXITCODE -ne 0) {exit 2}
@{launcher=$launcher;version=($v -join ' ');temp=[IO.Path]::GetTempPath()} | ConvertTo-Json -Compress
""")
    if probe.returncode:
        raise ValueError(
            "Windows PowerShell 调用 DSH 预检失败，请在 Windows 中检查 dsh --version 和 WSL 互操作。"
        )
    info = json.loads(probe.stdout.strip().splitlines()[-1])
    print("Windows:", info["launcher"], info["version"], flush=True)
    tmp = Path(
        subprocess.check_output(["wslpath", "-u", info["temp"]], text=True).strip()
    )
    return tmp, info["version"]


def run(home, check):
    script = (
        "$root="
        + quote(wpath(home))
        + r"""
Set-Location -LiteralPath (Join-Path $root 'testbed')
$patch=Join-Path $root 'auth-overlay.yml'
$opts=@('--profile','headless','--patch',$patch,'--permission-mode','workspace-write','--approval-policy','never','--json')
"""
    )
    h = ps(script + "\n& $launcher @opts --help\nexit $LASTEXITCODE")
    if h.returncode or "--approval-policy" not in h.stdout:
        sys.exit(
            "Windows DSH lacks the required headless options. Check dsh --profile headless --help."
        )
    if check:
        return None
    r = ps(
        script
        + r"""
Get-Content -LiteralPath (Join-Path $root 'job.txt') -Encoding UTF8 -Raw | & $launcher @opts -
exit $LASTEXITCODE
""", timeout=deadline()
    )
    return r
