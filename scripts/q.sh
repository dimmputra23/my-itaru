#!/usr/bin/env bash
# Jalankan perintah, simpan log penuh, cetak ringkasan. Pakai: bash scripts/q.sh <perintah...>
root="$(cd "$(dirname "$0")/.." && pwd)"
log="$root/.claude/tmp/last.log"; mkdir -p "$(dirname "$log")"
"$@" >"$log" 2>&1; rc=$?
n=$(wc -l <"$log")
if [ "$rc" -eq 0 ]; then
  tail -n 8 "$log"
else
  grep -nEi 'error|fail|panic|traceback|exception|assert' "$log" | awk '!s[$0]++' | head -n 60
  echo '--- tail ---'; tail -n 25 "$log"
fi
echo "[exit=$rc | $n baris | log penuh: .claude/tmp/last.log]"
exit "$rc"
