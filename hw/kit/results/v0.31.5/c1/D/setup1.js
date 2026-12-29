const d = require('./d.js');
d.main(async () => {
  const a = await d.make('Test 1220', 0); d.forBots(a);
  const b = await d.make('Test 1262', 1, { loader: 'fabric' }); d.forBots(b);
  d.log(await d.servers());
});
