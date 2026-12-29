// node run.js 1223      runs t1223.js, and on the way proves that each of its checks can fail:
// a check's condition is worked out again with wrong values, one at a time, for what it read. Capitals never matter (all patterns
// get "i"). A condition that nothing can make false is marked, and its result counts as not seen.
const fs = require('node:fs'), path = require('node:path'), Module = require('node:module');
const { babelParse, traverse } = require('E:/craft-conductor/craft-conductor/node_modules/playwright/lib/transform/babelBundle.js');
function rewrite(src, file) {
  const ast = babelParse(src, file, false), regs = [], all0 = [], calls = [];
  traverse(ast, {
    RegExpLiteral(p) { const n = p.node, x = src.slice(n.start, n.end).replace(/\/[a-z]*$/, '/i'); if (n.flags.includes('i')) all0.push({ start: n.start, end: n.end, src: x }); else regs.push({ start: n.end, end: n.end, src: x, text: () => 'i' }); },
    CallExpression(p) {
      const c = p.node.callee; if (c.type !== 'MemberExpression' || c.property.name !== 'check' || p.node.arguments.length < 2) return;
      const cond = p.get('arguments.1'), ids = new Set(), waits = [];
      const inside = (n) => n.start >= cond.node.start && n.end <= cond.node.end;
      const look = { AwaitExpression(q) { if (q.getFunctionParent() === p.getFunctionParent()) { waits.push(q.node); q.skip(); } },
        ReferencedIdentifier(q) { const b = q.scope.getBinding(q.node.name); if (b && !inside(b.path.node)) ids.add(q.node.name); } };
      if (cond.isAwaitExpression()) waits.push(cond.node); else if (cond.isIdentifier()) ids.add(cond.node.name); else cond.traverse(look);
      calls.push({ node: p.node, cond: cond.node, ids: [...ids], waits });
    },
  });
  const render = (start, end, edits) => { let out = '', at = start; for (const e of edits.filter((x) => x.start >= start && x.end <= end).sort((a, b) => a.start - b.start)) { if (e.start < at) continue; out += src.slice(at, e.start) + e.text(); at = e.end; } return out + src.slice(at, end); };
  const pats = (n) => regs.filter((x) => x.start >= n.start && x.end <= n.end).concat(all0.filter((x) => x.start >= n.start && x.end <= n.end)).map((x) => x.src).join(', ');
  const edits = calls.map(({ node, cond, ids, waits }) => ({ start: node.start, end: node.end, text: () => {
    const [w, , d] = node.arguments, names = waits.map((_, i) => `__got${i}`), all = [...ids, ...names];
    const c = render(cond.start, cond.end, [...waits.map((x, i) => ({ start: x.start, end: x.end, text: () => `__got${i}` })), ...regs]), T = (n) => render(n.start, n.end, regs);
    const call = `${T(node.callee)}(${T(w)}, ${c}, ${d ? T(d) : 'undefined'}, { names: ${JSON.stringify(all)}, values: [${all.join(', ')}], again: (${all.join(', ')}) => (${c}), patterns: [${pats(cond)}] })`;
    return waits.length ? `(await (async () => { ${waits.map((x, i) => `const __got${i} = ${T(x)};`).join(' ')} return ${call}; })())` : call;
  } }));
  return render(0, src.length, [...edits, ...regs.filter((r) => !calls.some((c) => r.start >= c.node.start && r.end <= c.node.end))]);
}
module.exports = { rewrite };
if (require.main === module) {
  // (the file practice\hold: no further test starts, e.g. while the panel is down for a new build)
  if (fs.existsSync(path.join(__dirname, 'practice', 'hold'))) { console.log('HELD', process.argv[2], 'not run'); process.exit(0); }
  const file = path.join(__dirname, `t${process.argv[2]}.js`), m = new Module(file, module); m.filename = file; m.paths = Module._nodeModulePaths(__dirname);
  globalThis.__proving = true; m._compile(rewrite(fs.readFileSync(file, 'utf8'), file), file);
}
