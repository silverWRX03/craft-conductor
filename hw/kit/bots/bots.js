// node bots.js <count> <prefix> <delayMs> [port]: joins <count> offline players to 127.0.0.1 and keeps them online.
const mineflayer = require('mineflayer');
const [count, prefix, delay, port] = [+process.argv[2] || 5, process.argv[3] || 'Bot', +process.argv[4] || 3000, +process.argv[5] || 25628];
let i = 0;
function join(n) {
  const name = `${prefix}${String(n).padStart(2, '0')}`;
  const bot = mineflayer.createBot({ host: '127.0.0.1', port, username: name, auth: 'offline', version: process.env.MCV || '26.1' });
  bot.once('spawn', () => console.log(new Date().toISOString(), 'joined', name));
  bot.on('kicked', (r) => console.log('kicked', name, JSON.stringify(r).slice(0, 200)));
  bot.on('error', (e) => console.log('error', name, e.message));
  bot.on('end', (r) => console.log(new Date().toISOString(), 'left', name, r));
}
const t = setInterval(() => { i += 1; join(i); if (i >= count) clearInterval(t); }, delay);
