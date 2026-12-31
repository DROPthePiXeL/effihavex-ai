// Exercise the real shared renderer and styles on loopback. No HA connection.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, readFile, realpath, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { basename, dirname, join, relative } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

const [, , browser, output] = process.argv;
assert.ok(browser, "Pass the path to a Chromium browser executable and optionally a screenshot directory");
const widths = [320, 390, 960, 1440];
const dir = new URL("../../custom_components/effihavex_ai/panel/", import.meta.url);
const assets = new Map(await Promise.all(["charts.js", "tokens.css", "panel.css"].map(async name => [
  "/" + name, await readFile(process.env.EFFIHAVEX_PANEL_DIR ? join(process.env.EFFIHAVEX_PANEL_DIR, name) : new URL(name, dir)),
])));
const digest = data => createHash("sha256").update(data).digest("hex");

async function exercise(relationshipCanvas, width) {
  const check = (v, msg) => { if (!v) throw new Error(msg); };
  const host = document.createElement("section");
  document.body.append(host);
  const root = host.attachShadow({ mode: "open" });
  const locale = width === 390 || width === 960 ? "en" : "pl";
  const pl = locale === "pl";
  const t = (a, b) => pl ? a : b;
  await Promise.all(["tokens.css", "panel.css"].map(file => new Promise((resolve, reject) => {
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = "/" + file;
    link.onload = resolve;
    link.onerror = () => reject(new Error("Missing " + file));
    root.append(link);
  })));
  const card = document.createElement("section");
  card.className = "card";
  card.lang = locale;
  const heading = document.createElement("h2");
  heading.textContent = t("Urządzenia i powiązania", "Devices and connections");
  const viewport = document.createElement("div");
  viewport.className = "ehx-rel-canvas";
  card.append(heading, viewport);
  root.append(card);
  await document.fonts.ready;
  const controller = new AbortController();
  const draw = relationshipCanvas(controller.signal);
  let picked = "", linked = "";
  const names = [
    t("Budynek testowy", "Fixture building"),
    t("Kuchnia z jadalnią", "Kitchen and dining room"),
    t("Sypialnia", "Bedroom"),
    t("Salon", "Living room"),
    t("Licznik energii elektrycznej z dodatkowym wyświetlaczem", "Electricity import meter with secondary display"),
    t("Czujnik wilgotności względnej", "Relative humidity sensor"),
    "sensor." + "WWięź_".repeat(45),
    t("Temperatura powietrza", "Air temperature"),
    t("Oświetlenie", "Lighting"),
    t("Przepływ wody", "Water flow"),
    t("Podlicznik", "Submeter"),
    t("Bez przypisania", "Unassigned"),
  ];
  const nodes = names.map((label, i) => ({ id: String(i), label,
    kind: i === 0 ? "building" : i < 4 ? "room" : "device" }));
  const edges = [[0, 1], [0, 2], [0, 3], [1, 4], [2, 5], [2, 6], [3, 7], [3, 8],
    [1, 4], [9, 10], [4, 7], [2, 3]].map(([a, b], i) => ({
      rel_id: "r" + i, source_id: String(a), target_id: String(b),
      evidence: i === 8 ? "statistically_observed" : "physical_configured",
    }));
  const render = (zoom = 1) => draw(viewport, {
    nodes, edges, lang: locale, zoom, selectedId: "2", selectedEdgeId: "r8",
    onSelect: n => { picked = n.id; }, onSelectEdge: e => { linked = e.rel_id; },
  });
  const svg = () => viewport.querySelector(".ehx-rel-svg");
  const rect = n => n.getBoundingClientRect();
  const inside = (a, b, delta = 1) => a.left >= b.left - delta && a.top >= b.top - delta &&
    a.right <= b.right + delta && a.bottom <= b.bottom + delta;
  const intersects = (a, b) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
  const snapshots = [];
  function inspect(step, zoom = 1) {
    const graph = svg();
    check(graph?.isConnected, step + " missing graph");
    const groups = [...graph.querySelectorAll(".ehx-rel-node")];
    const links = [...graph.querySelectorAll(".ehx-rel-edge")];
    check(groups.length === nodes.length && links.length === edges.length, step + " dropped nodes or edges");
    const expected = viewport.clientWidth - 12;
    const rendered = rect(graph).width;
    check(Math.abs(rendered - expected * Math.max(zoom, 1)) <= 2,
      step + " graph width " + rendered + " vs available " + expected);
    check(card.scrollWidth <= card.clientWidth && document.documentElement.scrollWidth <= width, step + " card overflow");
    if (zoom <= 1) check(viewport.scrollWidth <= viewport.clientWidth + 1, step + " clipped at base scale");
    else check(["auto", "scroll"].includes(getComputedStyle(viewport).overflowX) && viewport.scrollWidth > viewport.clientWidth,
      "zoom inaccessible");
    const bounds = groups.map(group => rect(group.querySelector("rect")));
    groups.forEach((g, i) => {
      const id = g.dataset.node;
      check(inside(bounds[i], rect(graph)), "card outside canvas " + id);
      check(!bounds.slice(i + 1).some(b => intersects(bounds[i], b)), "card overlaps " + id);
      check(g.getAttribute("aria-label")?.includes(names[+id]) && g.querySelector("title").textContent.includes(names[+id]),
        "missing accessible full name " + id);
      const texts = [...g.querySelectorAll("text")].map(rect);
      check(texts.length >= 2 && texts.length <= 3 && texts.every(box => box.width > 0 && inside(box, bounds[i])),
        "clipped text " + id);
      check(texts.every((box, j) => !j || box.top >= texts[j - 1].bottom - 1),
        step + " overlapping lines " + id + " " + JSON.stringify(texts.map(r => [r.top, r.bottom])));
    });
    check(graph.querySelector('[data-node="6"]').querySelector("text:last-child").textContent.includes("…"), "long label not elided");
    const routes = new Set();
    for (const g of links) {
      const path = g.querySelector("path[marker-end]");
      const d = path?.getAttribute("d");
      check(d && !/NaN|Infinity/.test(d) && !routes.has(d), "invalid or repeated route " + g.dataset.edge);
      routes.add(d);
      const transform = path.getScreenCTM();
      const length = path.getTotalLength();
      check(length > 0, "empty route");
      for (let k = 1; k < length; k += 4) {
        const { x, y } = path.getPointAtLength(k).matrixTransform(transform);
        check(!bounds.some(box => x > box.left + 1 && x < box.right - 1 && y > box.top + 1 && y < box.bottom - 1),
          "drawn route intersects a node " + g.dataset.edge);
      }
    }
    snapshots.push({ step, available: expected, rendered, zoom, nodes: groups.length, edges: links.length });
  }
  async function resize(size, zoom = 1) {
    viewport.style.width = size;
    for (let i = 0; i < 20; i++) {
      if (Math.abs(rect(svg()).width - (viewport.clientWidth - 12) * Math.max(1, zoom)) <= 1) return;
      await new Promise(requestAnimationFrame);
    }
    throw new Error("ResizeObserver did not fit " + size + " after " + snapshots.length +
      " checks: " + rect(svg()).width + " vs " + (viewport.clientWidth - 12) + " at scale " + zoom);
  }
  render();
  await resize("100%");
  inspect("initial");
  svg().querySelector('[data-node="6"]').dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
  svg().querySelector('[data-edge="r8"]').dispatchEvent(new MouseEvent("click"));
  check(picked === "6" && linked === "r8", "selection callbacks not delivered");
  for (const zoom of [.6, .75, 2.5, 1.75]) {
    render(zoom);
    await resize("100%", zoom);
    inspect(zoom < 1 ? "zoom-out" : "zoom-in", zoom);
  }
  viewport.scrollTo(25, 30);
  const { scrollLeft, scrollTop } = viewport;
  render(1.75);
  check(scrollLeft > 0 && viewport.scrollLeft === scrollLeft && viewport.scrollTop === scrollTop, "selection lost scroll position");
  const filters = {
    thermal: ["4", "5"], logical: ["9", "10"], ventilation: ["5", "6"], water: [],
  };
  for (const [filterDomain, expected] of Object.entries(filters)) {
    draw(viewport, { nodes, filterDomain, reset: true, edges: [
      { ...edges[0], source_id: "4", target_id: "5", medium: "heat" },
      { edge_id: "control", source: "9", target: "10", medium: "control" },
      { edge_id: "air", source: "5", target: "6", domain: "air" },
    ] });
    await resize("100%");
    const ids = [...svg().querySelectorAll(".ehx-rel-node")].map(g => g.dataset.node);
    check(ids.length === expected.length && expected.every(id => ids.includes(id)), "wrong filter " + filterDomain);
    check(svg().querySelectorAll(".ehx-rel-edge").length === expected.length / 2, "wrong routes " + filterDomain);
    check(!viewport.scrollLeft && !viewport.scrollTop, "reset scroll on filter " + filterDomain);
  }
  render();
  await resize("82%");
  inspect("narrow");
  await resize("100%");
  viewport.scrollTo(0, 0);
  inspect("restored");
  controller.abort();
  const current = svg();
  render(2);
  check(svg() === current, "redraw after abort");
  return { width, locale, snapshots, filters: Object.keys(filters) };
}

// Use a real renderer clock. In virtual time Chrome can skip resize notifications.
const server = createServer((request, response) => {
  const name = request.url;
  if (assets.has(name)) {
    const mime = name.endsWith(".js") ? "text/javascript" : "text/css";
    response.writeHead(200, { "Content-Type": mime + "; charset=utf-8" });
    return response.end(assets.get(name));
  }
  if (name !== "/") return response.writeHead(404).end();
  response.writeHead(200, {
    "Content-Type": "text/html; charset=utf-8",
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'",
  });
  response.end('<!doctype html><body style="margin:0">');
});

const directory = await realpath(tmpdir());
const profile = await mkdtemp(join(directory, "ehx-graph-browser-"));
const chrome = spawn(browser, [
  "--headless=new", "--disable-gpu", "--disable-background-networking", "--no-first-run",
  "--disable-sync", "--disable-component-update", "--disable-extensions", "--no-default-browser-check",
  "--user-data-dir=" + profile, "--remote-debugging-pipe", "about:blank",
], { windowsHide: true, stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"] });
const exit = once(chrome, "exit");
const pending = new Map();
let serial = 0, buffer = "";
chrome.stdio[4].setEncoding("utf8").on("data", chunk => {
  buffer += chunk;
  for (let pos; (pos = buffer.indexOf("\0")) !== -1;) {
    const response = JSON.parse(buffer.slice(0, pos));
    buffer = buffer.slice(pos + 1);
    pending.get(response.id)?.(response);
    pending.delete(response.id);
  }
});
function send(method, params = {}, sessionId) {
  const id = ++serial;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(Error("Timed out " + method)), 18000);
    pending.set(id, msg => {
      clearTimeout(timer);
      if (msg.error) reject(Error(method + ": " + msg.error.message));
      else resolve(msg.result);
    });
    chrome.stdio[3].write(JSON.stringify({ id, method, params, sessionId }) + "\0");
  });
}

try {
  if (output) await mkdir(output, { recursive: true });
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const origin = "http://127.0.0.1:" + server.address().port + "/";
  const { product } = await send("Browser.getVersion");
  const captures = [];
  for (const width of widths) {
    const { targetId } = await send("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
    const page = (method, params) => send(method, params, sessionId);
    await page("Emulation.setDeviceMetricsOverride", { width, height: 960, mobile: false, deviceScaleFactor: 1 });
    await page("Page.navigate", { url: origin });
    for (let i = 0; i < 80; i++) {
      await delay(25);
      const { result } = await page("Runtime.evaluate", {
        expression: "document.readyState === 'complete' && location.href === " + JSON.stringify(origin),
      });
      if (result.value) break;
      assert.ok(i < 79, "No local fixture");
    }
    const { result, exceptionDetails } = await page("Runtime.evaluate", {
      expression: 'import("./charts.js").then(({relationshipCanvas}) => (' + exercise.toString() + ')(relationshipCanvas,' + width + '))',
      awaitPromise: true, returnByValue: true,
    });
    assert.ok(!exceptionDetails, width + " px: " + result.description);
    const screenshot = "relationships-" + width + ".png";
    const bytes = Buffer.from((await page("Page.captureScreenshot", { format: "png" })).data, "base64");
    await send("Target.closeTarget", { targetId });
    assert.ok(bytes.length > 10000 && bytes.subarray(1, 4).toString() === "PNG");
    assert.equal(bytes.readUInt32BE(16), width);
    if (output) await writeFile(join(output, screenshot), bytes);
    captures.push({ ...result.value, screenshot, sha256: digest(bytes) });
    console.log("Relationship fixture passed", width, result.value.locale, result.value.snapshots.length, "layout checks");
  }
  if (output) await writeFile(join(output, "relationship-layout.json"), JSON.stringify({
    scope: "Chromium / lokalny test DOM i SVG z danymi testowymi, bez serwera HA",
    timestamp: new Date().toISOString(), node: process.version, browser: product,
    assets: Object.fromEntries([...assets].map(([name, value]) => [name, digest(value)])), captures,
  }, null, 2) + "\n");
} finally {
  if (chrome.exitCode === null) await send("Browser.close").catch(() => chrome.kill());
  await exit;
  server.close();
  const resolved = await realpath(profile);
  if (!relative(directory, dirname(resolved)) && basename(resolved).startsWith("ehx-graph-browser-")) {
    await rm(resolved, { recursive: true, force: true, maxRetries: 3 });
  }
}
