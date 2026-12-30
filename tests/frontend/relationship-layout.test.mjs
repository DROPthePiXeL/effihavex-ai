import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../../custom_components/effihavex_ai/panel/charts.js", import.meta.url));
const { layoutRelationships } = await import("data:text/javascript;base64," + source.toString("base64"));

const near = (x, y) => Math.abs(x - y) < 1e-6;
const node = (id, kind = "device") => ({
  id: String(id), kind, label: "Żółty czujnik pomiaru temperatury " + id + " • " + "W".repeat(160),
});
const edge = (source, target, suffix = "") => ({
  source_id: String(source), target_id: String(target), rel_id: [source, target, suffix].join("-"),
});

function verify({ rects, paths, width, height }, expectedIds, count) {
  assert.ok(Number.isFinite(width) && width > 0 && Number.isFinite(height) && height > 0);
  assert.deepEqual(new Set(rects.keys()), new Set(expectedIds));
  assert.equal(paths.length, count);
  const cards = [...rects.values()];
  for (const [i, a] of cards.entries()) {
    assert.ok(a.width > 0 && a.height > 0 && a.x >= 0 && a.y >= 0 &&
      a.x + a.width <= width && a.y + a.height <= height, "card outside canvas: " + a.node.id);
    for (const b of cards.slice(i + 1)) {
      assert.ok(a.x + a.width <= b.x || b.x + b.width <= a.x ||
        a.y + a.height <= b.y || b.y + b.height <= a.y, "card overlap: " + a.node.id + "/" + b.node.id);
    }
  }
  const routeSet = new Set();
  for (const { edge: e, points } of paths) {
    const source = rects.get(e.source_id), target = rects.get(e.target_id);
    const [sx, sy] = points[0], [tx, ty] = points.at(-1);
    assert.ok(sx > source.x && sx < source.x + source.width &&
      (near(sy, source.y) || near(sy, source.y + source.height)), "wrong source port: " + e.rel_id);
    assert.ok(tx > target.x && tx < target.x + target.width &&
      (Math.abs(ty - target.y) <= 2 || Math.abs(ty - target.y - target.height) <= 2), "wrong destination: " + e.rel_id);
    const key = JSON.stringify(points);
    assert.ok(!routeSet.has(key), "indistinguishable parallel route: " + e.rel_id);
    routeSet.add(key);
    for (const [index, [x, y]] of points.entries()) {
      assert.ok(x >= 0 && x <= width && y >= 0 && y <= height, "invalid routing point: " + e.rel_id);
      if (!index) continue;
      const [u, v] = points[index - 1];
      assert.ok(near(x, u) || near(y, v), "non-orthogonal segment: " + e.rel_id);
      for (const r of cards) {
        const enters = Math.max(x, u) > r.x && Math.min(x, u) < r.x + r.width &&
          Math.max(y, v) > r.y && Math.min(y, v) < r.y + r.height;
        if (enters) assert.fail("route " + e.rel_id + " cuts card " + r.node.id);
      }
    }
  }
}

for (const width of [320, 390, 960, 1440]) {
  test("hierarchy, cross-links, repeated edges and disconnected devices at " + width, () => {
    const nodes = [node(0, "building"), node(1, "room"), node(2, "room"),
      node(3), node(4), node(5), node(6), node(7), node(8)];
    const edges = [edge(0, 1), edge(0, 2), edge(1, 2), edge(1, 3), edge(1, 3, "second"),
      edge(3, 1), edge(4, 1), edge(2, 5), edge(3, 5), edge(6, 7)];
    const input = JSON.stringify({ nodes, edges });
    const first = layoutRelationships(nodes, edges, width);
    assert.equal(first.width, width);
    verify(first, nodes.map(n => n.id), edges.length);
    assert.equal(JSON.stringify({ nodes, edges }), input, "renderer modified the input model");
    const again = layoutRelationships(nodes, edges, width);
    assert.deepEqual(again.paths.map(p => p.points), first.paths.map(p => p.points), "unstable routing");
  });

  test("dense 120-node building at " + width, () => {
    const nodes = Array.from({ length: 120 }, (_, i) => node(i, i === 0 ? "building" : i < 10 ? "room" : "device"));
    const edges = [];
    for (let i = 1; i < 120; i++) {
      edges.push(edge(i < 10 ? 0 : (i % 9) + 1, i));
      if (i > 10) edges.push(edge(i, i - 1), edge(i, i - 7), edge(i, 1, "extra"));
    }
    const result = layoutRelationships(nodes, edges, width);
    verify(result, nodes.map(n => n.id), edges.length);
  });
}

test("isolated, repeated and missing endpoints do not create phantom links", () => {
  verify(layoutRelationships([], [], 320), [], 0);
  const nodes = [node("x"), node("x"), node("y")];
  const edges = [edge("x", "x"), edge("x", "gone"), edge("gone", "y")];
  verify(layoutRelationships(nodes, edges, 320), ["x", "y"], 0);
});
