"""Run Windows DSH from WSL without handling credentials in Python."""

import base64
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


def ps(code):
    cmd = base64.b64encode((PS + code).encode("utf-16le")).decode()
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", cmd],
        cwd="/mnt/c" if Path("/mnt/c").is_dir() else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf8",
        errors="replace",
        timeout=2700,
    )


def quote(x):
    return "'" + str(x).replace("'", "''") + "'"


def wpath(p):
    return subprocess.check_output(["wslpath", "-w", str(p)], text=True).strip()


def probe():
    if not all(shutil.which(x) for x in ["powershell.exe", "wslpath"]):
        sys.exit("Requires WSL with Windows interop and powershell.exe on PATH.")
    probe = ps(r"""
$v=& $launcher --version
if ($LASTEXITCODE -ne 0) {exit 2}
@{launcher=$launcher;version=($v -join ' ');temp=[IO.Path]::GetTempPath()} | ConvertTo-Json -Compress
""")
    if probe.returncode:
        sys.exit("Cannot launch Windows DSH. Check in Windows: where.exe dsh")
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
"""
    )
    return r
