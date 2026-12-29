// "No internet" for the program only: a proxy on this PC that refuses every request (127.0.0.1 only).
require('node:http').createServer((q, s) => { console.log('refused', q.method, q.url.slice(0, 80)); s.destroy(); q.destroy(); })
  .on('connect', (q, s) => { console.log('refused', q.url); s.destroy(); }).listen(Number(process.argv[2] || 30125), '127.0.0.1');
setTimeout(() => process.exit(0), 45 * 60000);
