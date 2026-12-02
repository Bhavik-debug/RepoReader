// Layered layout for the module dependency graph (no layout library needed for tens of nodes).
// Nodes are placed in columns by longest import-path depth (cycles are broken by DFS order), then ordered
// within a column by a barycenter pass to reduce edge crossings.

export function layoutModules(modules, edges, { colWidth = 260, rowHeight = 68, nodeWidth = 196, nodeHeight = 48 } = {}) {
  const names = modules.map((m) => m.name);
  const known = new Set(names);
  const out = new Map(names.map((n) => [n, []]));
  for (const e of edges) {
    if (known.has(e.source) && known.has(e.target) && e.source !== e.target) out.get(e.source).push(e.target);
  }
  // depth = longest path from this node to a sink, so dependents are left of their dependencies
  const depth = new Map();
  const visiting = new Set();
  const visit = (n) => {
    if (depth.has(n)) return depth.get(n);
    if (visiting.has(n)) return 0; // cycle: break here
    visiting.add(n);
    let d = 0;
    for (const t of out.get(n)) d = Math.max(d, visit(t) + 1);
    visiting.delete(n);
    depth.set(n, d);
    return d;
  };
  names.forEach(visit);
  const maxDepth = Math.max(0, ...depth.values());
  const columns = Array.from({ length: maxDepth + 1 }, () => []);
  for (const n of names) columns[maxDepth - depth.get(n)].push(n);

  // initial order: by size (modules array is pre-sorted by lines desc), then one barycenter sweep
  const pos = new Map();
  columns.forEach((col, ci) => col.forEach((n, ri) => pos.set(n, { col: ci, row: ri })));
  const incoming = new Map(names.map((n) => [n, []]));
  for (const [s, ts] of out) for (const t of ts) incoming.get(t).push(s);
  for (let ci = 1; ci < columns.length; ci += 1) {
    const bc = (n) => {
      const ps = incoming.get(n).map((p) => pos.get(p)).filter((p) => p.col < ci);
      return ps.length ? ps.reduce((a, p) => a + p.row, 0) / ps.length : pos.get(n).row;
    };
    columns[ci].sort((a, b) => bc(a) - bc(b));
    columns[ci].forEach((n, ri) => pos.set(n, { col: ci, row: ri }));
  }

  const tallest = Math.max(1, ...columns.map((c) => c.length));
  const nodes = names.map((n) => {
    const { col, row } = pos.get(n);
    const offset = ((tallest - columns[col].length) * rowHeight) / 2;
    return { name: n, x: 20 + col * colWidth, y: 20 + offset + row * rowHeight, width: nodeWidth, height: nodeHeight };
  });
  const byName = new Map(nodes.map((n) => [n.name, n]));
  const links = edges
    .filter((e) => byName.has(e.source) && byName.has(e.target) && e.source !== e.target)
    .map((e) => {
      const a = byName.get(e.source);
      const b = byName.get(e.target);
      const forward = b.x > a.x;
      const x1 = forward ? a.x + a.width : a.x;
      const x2 = forward ? b.x : b.x + b.width;
      const y1 = a.y + a.height / 2;
      const y2 = b.y + b.height / 2;
      const dx = Math.max(40, Math.abs(x2 - x1) / 2);
      const c1 = forward ? x1 + dx : x1 - dx;
      const c2 = forward ? x2 - dx : x2 + dx;
      // midpoint of the cubic (t = 0.5) for edge labels
      const mx = 0.125 * x1 + 0.375 * c1 + 0.375 * c2 + 0.125 * x2;
      const my = (y1 + y2) / 2;
      return { ...e, mx, my, path: `M${x1},${y1} C${c1},${y1} ${c2},${y2} ${x2},${y2}` };
    });
  return {
    nodes,
    links,
    width: 40 + columns.length * colWidth,
    height: 40 + tallest * rowHeight,
  };
}
