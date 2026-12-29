const mineflayer = require('mineflayer');
const bot = mineflayer.createBot({ host: '127.0.0.1', port: +process.argv[2] || 25624, username: process.argv[3] || 'Friend1184', auth: 'offline', version: '26.1' });
bot.on('spawn', () => console.log(new Date().toISOString(), 'joined'));
bot.on('messagestr', (m) => console.log(new Date().toISOString(), 'CHAT', JSON.stringify(m)));
bot.on('kicked', (r) => console.log('kicked', r));
bot.on('end', (r) => console.log(new Date().toISOString(), 'end', r));
bot.on('error', (e) => console.log('error', e.message));
