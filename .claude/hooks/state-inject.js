// SessionStart(compact|resume): suntik .claude/state.md (maks 2 KB) agar tidak eksplorasi ulang.
const fs = require('fs'), path = require('path');
try {
  const f = path.join(process.env.CLAUDE_PROJECT_DIR || '.', '.claude', 'state.md');
  if (fs.existsSync(f)) process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'SessionStart', additionalContext: fs.readFileSync(f, 'utf8').slice(0, 2048) } }));
} catch {}
process.exit(0);
