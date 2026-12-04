// node scripts/outline.mjs <file>  ->  "baris: definisi" (pengganti get_symbols_overview)
import fs from 'node:fs';
const A = /^\s*(export\s+)?(default\s+)?(pub(\([^)]*\))?\s+)?(async\s+)?((public|private|protected|static|final|abstract|readonly)\s+)*(def|class|function|fn|interface|type|struct|enum|trait|impl|mod|record)\b/;
const B = /^\s*(export\s+)?const\s+\w+\s*=\s*(async\s*)?(\(|function)/;
fs.readFileSync(process.argv[2], 'utf8').split('\n').forEach((l, i) => { if (A.test(l) || B.test(l)) console.log(`${i + 1}: ${l.trim().slice(0, 120)}`); });
