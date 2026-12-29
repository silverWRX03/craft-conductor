// players joining and leaving: N bots, each stays 40-80 s, rejoins, for MIN minutes
const mineflayer = require('mineflayer');
const N = 4, MIN = 11, end = Date.now() + MIN * 60000;
function go(i) {
  if (Date.now() > end) return;
  const b = mineflayer.createBot({ host: '127.0.0.1', port: 25625, username: 'Churn1183_' + i, auth: 'offline', version: '26.1' });
  b.on('spawn', () => { console.log(new Date().toISOString(), 'join', i); setTimeout(() => b.quit(), 40000 + Math.random() * 40000); });
  b.on('end', () => setTimeout(() => go(i), 5000));
  b.on('error', (e) => console.log('err', i, e.message));
}
for (let i = 0; i < N; i++) setTimeout(() => go(i), i * 3000);
setTimeout(() => process.exit(0), MIN * 60000 + 90000);
