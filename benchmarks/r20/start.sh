#!/usr/bin/env bash
# Run from a Caseweave clone. No checkout changes or persistent Windows settings.
set -euo pipefail
umask 077
repo=$(git rev-parse --show-toplevel)
blob=9dac3ba5a9736332847905454f29c9b04d8df54c
digest=030d9c9d08879819d4b6aee2d04307c8c399e92f2bb5792f4ea0a1401d7edc54
args=(--repo "$repo")
if [[ ${1:-} == --linux ]]; then
  args+=(--linux)
  parent=${TMPDIR:-/tmp}
  shift
else
  parent=${R20_PARENT:-}
  if [[ -z $parent ]]; then
    ps=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
    if ! win=$(cd /mnt/c && "$ps" -NoProfile -NonInteractive -Command \
        '[Console]::OutputEncoding=[Text.Encoding]::UTF8; [Console]::Write($env:LOCALAPPDATA)') || [[ -z $win ]]; then
      echo '无法取得 Windows 用户目录。可先 export R20_PARENT=/mnt/d/你的私有目录 再运行。' >&2
      exit 1
    fi
    parent=$(/usr/bin/wslpath -u "$win")
  fi
  [[ $parent == /mnt/[a-z]/* && -d $parent ]] || { echo '需要已有的 Windows 本地盘目录' >&2; exit 1; }
fi
if [[ ${1:-} == --prepare-only ]]; then shift; else args+=(--web); fi
[[ $# == 0 ]] || { echo 'usage: start.sh [--linux] [--prepare-only]' >&2; exit 2; }
dir=$(mktemp -d "$parent/Caseweave-R20-XXXXXXXX")
zip=$dir/R20.zip
trap 'rm -f -- "$zip"; rmdir -- "$dir" 2>/dev/null || true' EXIT
git -C "$repo" cat-file blob "$blob" > "$zip"
(cd "$dir" && printf '%s  R20.zip\n' "$digest" | sha256sum -c -)
python3 -I "$zip" "${args[@]}"
