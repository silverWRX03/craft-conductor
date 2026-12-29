// 9421: the rehearsal of 1421 without a CurseForge key (Modrinth answers in its place; never a result of 1421). For GitHub's computer.
const r = require('node:child_process').spawnSync(process.execPath, ['run.js', '1421'], { cwd: __dirname, stdio: 'inherit', windowsHide: true, env: { ...process.env, DRY: '1' } }); process.exitCode = r.status || 0;
