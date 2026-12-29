// node saybot.js <port> <name> <command>: joins 127.0.0.1 as an offline player, says the command as soon as it's in, and leaves 5 s later.
const mineflayer = require('E:/craft-conductor/bots/node_modules/mineflayer'); const [port, name, say] = [Number(process.argv[2]), process.argv[3], process.argv[4]];
let tries = 0; const go = () => { const b = mineflayer.createBot({ host: '127.0.0.1', port, username: name, auth: 'offline', version: process.env.MCV || '26.1' }); let was = false;
  b.once('spawn', () => { was = true; console.log('joined'); b.chat(say); console.log('said', say); setTimeout(() => process.exit(0), 1000 * (Number(process.env.STAY) || 5)); }); b.on('messagestr', (m) => console.log('heard', String(m).slice(0, 160))); b.on('kicked', (r) => console.log('kicked', JSON.stringify(r).slice(0, 200))); b.on('error', () => 0); b.on('end', () => { if (!was && ++tries < 600) setTimeout(go, 200); }); };
go(); setTimeout(() => process.exit(1), 240000);
