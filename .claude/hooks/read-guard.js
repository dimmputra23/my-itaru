// PreToolUse(Read): tolak Read utuh file teks > 24 KB tanpa offset/limit. Fail-open.
const fs = require('fs');
try {
  const ev = JSON.parse(fs.readFileSync(0, 'utf8'));
  const i = ev.tool_input || {};
  const p = i.file_path;
  if (!p || i.offset != null || i.limit != null) process.exit(0);
  if (/\.(png|jpe?g|gif|webp|svg|pdf|ipynb)$/i.test(p)) process.exit(0);
  const size = fs.statSync(p).size;
  if (size <= 24 * 1024) process.exit(0);
  const n = fs.readFileSync(p, 'utf8').split('\n').length;
  process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny',
    permissionDecisionReason: `${p}: ${n} baris / ${size} byte. Jangan baca utuh. Jalankan node scripts/outline.mjs "${p}" atau Grep -n simbolnya, lalu Read offset/limit <=200 baris. Jika benar-benar perlu utuh, ulangi Read dengan limit eksplisit.` } }));
} catch {}
process.exit(0);
