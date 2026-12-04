// node scripts/codemap.mjs [prefix] [maxChars]  ->  <prefix>/CODEMAP.md (default docs/CODEMAP.md). Jalankan dari root repo.
import { execSync } from 'node:child_process';
import fs from 'node:fs'; import path from 'node:path';
const prefix = (process.argv[2] || '').replace(/\\/g, '/').replace(/\/$/, '');
const MAX = Number(process.argv[3]) || 6000;
const RX = {
  ts: /^export\s+(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|interface|type|enum)\s+([A-Za-z_$][\w$]*)/,
  py: /^(?:async\s+)?(?:def|class)\s+([A-Za-z]\w*)/,
  rs: /^pub(?:\([^)]*\))?\s+(?:async\s+)?(?:fn|struct|enum|trait|type|mod)\s+(\w+)/,
  php: /^(?:final\s+|abstract\s+)?(?:class|interface|trait|enum)\s+(\w+)|^\s*public\s+(?:static\s+)?function\s+(\w+)/,
};
const EXT = { '.ts': 'ts', '.tsx': 'ts', '.js': 'ts', '.jsx': 'ts', '.mjs': 'ts', '.py': 'py', '.rs': 'rs', '.php': 'php' };
const SKIP = /(^|\/)(node_modules|dist|build|target|vendor|\.next|coverage|migrations|__tests__|tests?|storage|bootstrap\/cache)\/|\.(test|spec|d)\.[jt]sx?$|_test\.py$/;
const files = execSync('git ls-files', { encoding: 'utf8', maxBuffer: 64 << 20 }).split('\n')
  .filter(f => EXT[path.extname(f)] && !SKIP.test(f) && (!prefix || f.startsWith(prefix + '/')));
const byDir = new Map();
for (const f of files) {
  let src; try { src = fs.readFileSync(f, 'utf8'); } catch { continue; }
  const rx = RX[EXT[path.extname(f)]]; const names = [];
  for (const line of src.split('\n')) { const m = line.match(rx); if (m) names.push(m[1] || m[2]); }
  if (!names.length) continue;
  const d = path.posix.dirname(f); if (!byDir.has(d)) byDir.set(d, []);
  byDir.get(d).push(`${path.posix.basename(f)}: ${[...new Set(names)].slice(0, 12).join(', ')}`);
}
let out = `# CODEMAP ${prefix || '(root)'} - auto: node scripts/codemap.mjs ${prefix}. Jangan edit manual.\n`;
for (const [d, items] of [...byDir].sort()) {
  const block = `\n## ${d}\n- ${items.join('\n- ')}\n`;
  if ((out + block).length > MAX) { out += `\n...(dipotong di ${MAX} char; buat CODEMAP per paket)\n`; break; }
  out += block;
}
const dest = path.join(prefix || 'docs', 'CODEMAP.md');
fs.mkdirSync(path.dirname(dest), { recursive: true }); fs.writeFileSync(dest, out);
console.log(`${dest}: ${byDir.size} folder, ${out.length} char`);
