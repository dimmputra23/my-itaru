// node scripts/token-audit.mjs <transcript.jsonl> [...]  ->  total token + 10 turn termahal
import fs from 'node:fs';
const byId = new Map();
for (const file of process.argv.slice(2)) for (const line of fs.readFileSync(file, 'utf8').split('\n')) {
  if (!line) continue; let e; try { e = JSON.parse(line); } catch { continue; }
  const m = e.message; if (m && m.id && m.usage) byId.set(m.id, { u: m.usage, ts: e.timestamp, side: !!e.isSidechain });
}
const T = { input: 0, cache_write: 0, cache_read: 0, output: 0 }; const rows = [];
for (const [id, { u, ts, side }] of byId) {
  const r = { input: u.input_tokens || 0, cache_write: u.cache_creation_input_tokens || 0, cache_read: u.cache_read_input_tokens || 0, output: u.output_tokens || 0 };
  for (const k in r) T[k] += r[k];
  rows.push({ ts, side, ctx: r.input + r.cache_write + r.cache_read, out: r.output });
}
console.log('turns', byId.size, T, 'total', Object.values(T).reduce((a, b) => a + b, 0));
rows.sort((a, b) => b.ctx - a.ctx).slice(0, 10).forEach(r => console.log(r.ts, r.side ? 'sub' : 'main', 'ctx=' + r.ctx, 'out=' + r.out));
