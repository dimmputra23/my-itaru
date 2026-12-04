// PreToolUse(Bash): (1) tolak dump file besar, (2) bungkus test/build/lint berisik ke scripts/q.sh. Fail-open.
const fs = require('fs');
const MODE = process.env.TOKEN_GUARD_MODE || 'ask'; // 'ask' aman; 'allow' hanya jika perintah ini memang sudah Anda allow
const BIG = 16 * 1024;
const out = (o) => { process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', ...o } })); process.exit(0); };
try {
  const ev = JSON.parse(fs.readFileSync(0, 'utf8'));
  const ti = ev.tool_input || {};
  const cmd = String(ti.command || '').trim();
  if (!cmd || /scripts\/q\.sh/.test(cmd)) process.exit(0);
  const m = cmd.match(/^(?:cat|type|Get-Content|gc)\s+("?)([^\s|;&>"]+)\1\s*$/i);
  if (m) {
    let s = 0; try { s = fs.statSync(m[2]).size; } catch {}
    if (s > BIG) out({ permissionDecision: 'deny', permissionDecisionReason: `${m[2]} = ${s} byte. Jangan dump utuh. Pakai: grep -n 'POLA' ${m[2]} | head -50, lalu Read dengan offset/limit.` });
  }
  const cd = cmd.match(/^(cd\s+\S+\s*&&\s*)(.+)$/);
  const pre = cd ? cd[1] : '';
  const body = cd ? cd[2] : cmd;
  const c = body.replace(/^npx\s+/, '');
  const noisy = /^((npm|pnpm|yarn)\s+(run\s+)?(test|build|lint|typecheck|check)\b|(python\s+-m\s+)?pytest\b|cargo\s+(test|build|clippy|check)\b|php\s+artisan\s+test\b|vendor\/bin\/(phpunit|pest)\b|composer\s+(install|update)\b|tsc\b|vitest\b|jest\b|eslint\b|ruff\b|mypy\b)/;
  if (noisy.test(c) && !/[|>;]|&&/.test(body)) {
    const root = String(process.env.CLAUDE_PROJECT_DIR || ev.cwd || '.').replace(/\\/g, '/');
    out({ permissionDecision: MODE, permissionDecisionReason: 'token-guard: output diringkas via scripts/q.sh (log penuh di .claude/tmp/last.log)', updatedInput: { ...ti, command: `${pre}bash "${root}/scripts/q.sh" ${body}` } });
  }
} catch {}
process.exit(0);
