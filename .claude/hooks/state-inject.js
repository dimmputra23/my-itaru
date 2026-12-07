// SessionStart(startup|clear|compact|resume): suntik aturan owner + .claude/state.md (maks 2 KB).
const fs = require('fs'), path = require('path');
const RULES = 'ATURAN OWNER (tiap sesi, sejak turn pertama): Token Discipline -90% (CLAUDE.md); laporan/balasan gaya caveman (ringkas, tanpa filler, fakta teknis utuh, <=15 baris); pakai Serena (simbol) sebelum Read utuh; Ponytail = perubahan terkecil.\n\n';
try {
  const f = path.join(process.env.CLAUDE_PROJECT_DIR || '.', '.claude', 'state.md');
  const state = fs.existsSync(f) ? fs.readFileSync(f, 'utf8').slice(0, 2048) : '';
  process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'SessionStart', additionalContext: RULES + state } }));
} catch {}
process.exit(0);
