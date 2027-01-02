// test_layout.mjs — what Ineska's fourth round asked for (INESKA_IMPROVEMENTS.md 36-51): a table with
// nothing cut off, filter controls that show the filters really on, menus under their buttons, and a
// phone header that holds still and opens its filters where you are.
//
// Same setup as test_filters.mjs: the REAL index.html in Chromium with every JSON layer absent, then
// a synthetic catalogue put in its place, so nothing here depends on the live data.
//
//     npm install playwright
//     node test_layout.mjs

import { chromium } from "playwright";
import http from "http"; import fs from "fs"; import path from "path";

const ROOT = process.env.RD_ROOT || process.cwd();
const srv = http.createServer((req, res) => {
  const f = path.join(ROOT, decodeURIComponent(req.url.split("?")[0]));
  if (!f.endsWith("index.html") || !fs.existsSync(f)) { res.writeHead(404); res.end("nope"); return; }
  res.writeHead(200, { "Content-Type": "text/html" });
  res.end(fs.readFileSync(f));
});
await new Promise(r => srv.listen(8095, r));
const URL0 = "http://127.0.0.1:8095/index.html";

let fails = 0;
const check = (ok, name) => { console.log((ok ? "  ok:   " : "  FAIL: ") + name); if (!ok) fails++; };
const none = (list, name) => check(!list.length, name + (list.length ? ` — ${list.slice(0, 6).join("; ")}` : ""));

const browser = await chromium.launch();
const errs = [];
// 150 games whose rows hold the widest values each column has to carry.
const catalogue = () => {
  const now = NOW(), day = 86400, pick = (a, i) => a[i % a.length];
  state.data.games = Array.from({ length: 150 }, (_, i) => ({
    appid: 1000 + i, url: "#",
    title: pick(["War", "Civilization IV: Beyond the Sword", "Pathfinder: Wrath of the Righteous - Enhanced Edition"], i),
    release_ts: now - pick([14, 152, 5960, 540], i) * day,
    last_update_ts: pick([now - 14 * day, null, now - 2200 * day, now - 345 * day], i), upd_c90: pick([12, 0, 130, 0], i), upd_c365: pick([40, 5, 400, 5], i),
    rating_pct: pick([96, 100, 8], i), review_count: pick([5174, 1276, 211672, 1500000], i),
    recent_pct: pick([93, 100, null], i), recent_count: pick([229, 1276, null], i), recent_scraped_at: now,
    wr: pick([95.8, 100, 61.4], i), wr_steam: 90, wr_n: 3000, span_days: 400,
    price_initial: pick([29.99, 49.99, 9.99], i), price_final: pick([14.99, 11.24, 0.99], i), discount_pct: pick([50, 75, 90], i), discount_end: now + 4 * day,
    low: pick([19.99, 14.99, 1.99], i), low_day: Math.floor(now / day) - 100,           // each at a new low
    pt_up: pick([1281, 8.8, 230], i) * 60, pt_nup: 900, pt_down: pick([53, 4.7, 124], i) * 60, pt_ndown: 50,
    len: pick([1281, 3.6, 220], i), len_n: 900,
    tags: ["Strategy", "Turn-Based Strategy", "Sandbox", "War", "Historical", "Co-op", "4X", "Asynchronous Massively Multiplayer Roguelike Deckbuilder"],
  }));
  _gameIdx = null;
  computeFullCounts();                          // the tag panel lists what the whole catalogue holds
  update();
};
async function open(opts, query = "", data = true) {
  const page = await browser.newPage(opts);
  page.on("pageerror", e => errs.push(String(e)));
  await page.route(u => !u.href.startsWith("http://127.0.0.1:8095/"), r => r.abort());
  await page.goto(URL0 + query, { waitUntil: "networkidle" });
  await page.waitForFunction(() => typeof state !== "undefined" && state.data && state.data.games.length > 0);
  if (data) { await page.evaluate(catalogue); await page.waitForTimeout(80); }
  return page;
}
const size = (width, height = 900) => ({ viewport: { width, height } });
const phone = { viewport: { width: 390, height: 800 }, isMobile: true, hasTouch: true };

// ---------------------------------------------------------------------------------------------
console.log("\n== table: nothing cut off, headers over their values (36, 39, 40) ==");
// What is drawn outside its own cell, and how far each header's edge is from its values' edge.
const table = page => page.evaluate(() => {
  const seen = e => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); };
  const words = e => {                                 // a header's own words, without its sort arrow
    const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT), box = [];
    while (w.nextNode()) if (w.currentNode.data.trim() && !w.currentNode.parentElement.closest(".arrow") && w.currentNode.parentElement.offsetWidth) box.push(seen(w.currentNode));
    return { left: Math.min(...box.map(b => b.left)), right: Math.max(...box.map(b => b.right)) };
  };
  const heads = [...document.querySelectorAll("thead th")], row = document.querySelector("tbody tr");
  const out = { heads: [], cells: new Set(), edges: [], columns: heads.filter(h => h.offsetWidth).length,
                sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth };
  heads.forEach((h, i) => {
    if (!h.offsetWidth) return;
    const t = words(h), b = h.getBoundingClientRect(), name = h.textContent.trim();
    if (t.left < b.left - 1 || t.right > b.right + 1) out.heads.push(name);
    if (i === 0 || h.id === "tagsTh") return;                             // the game's own cell, and the chips
    const v = seen(row.children[i]), hours = h.classList.contains("num");
    const off = hours ? t.right - v.right : t.left - v.left;
    if (Math.abs(off) > 2) out.edges.push(`${name} ${Math.round(off)}px`);
  });
  document.querySelectorAll("tbody td").forEach(td => {
    if (!td.offsetWidth) return;
    const b = td.getBoundingClientRect();
    for (const e of td.querySelectorAll("*")) {
      const r = e.getBoundingClientRect();
      if (r.width && !e.closest(".pop") && (r.right > b.right + 1 || r.left < b.left - 1)) { out.cells.add(`${td.dataset.label} "${td.innerText.replace(/\s+/g, " ").slice(0, 24)}"`); break; }
    }
  });
  return { ...out, cells: [...out.cells] };
});
const d = await open(size(1280));
for (const w of [1280, 1366, 1440, 1535, 1536, 1920]) {
  await d.setViewportSize({ width: w, height: 900 });
  await d.waitForTimeout(150);
  const t = await table(d);
  none([...t.heads, ...t.cells], `${w}px: no header or value is cut off`);
  none(t.edges, `${w}px: every header starts (hours: ends) where its values do`);
  check(t.sideways <= 0, `${w}px: the page does not scroll sideways`);
}
none(await d.evaluate(() => {
  const arrows = () => [...document.querySelectorAll("thead .arrow")].map(a => a.parentElement.dataset.sort + a.textContent).join();
  const bad = [];
  for (const k of ["rating_pct", "review_count", "trend", "price_final", "discount_pct", "release_ts", "length", "qtpd"]) {
    setSort(k); const down = arrows(); setSort(k); const up = arrows();
    if (down !== k + "▼" || up !== k + "▲") bad.push(`${k}: ${down} then ${up}`);
  }
  setSort("title"); resetAll();
  if (arrows() !== "qtpd▼") bad.push(`home: ${arrows()}`);
  return bad;
}), "one sort arrow, under the column the list is sorted by, and it turns with the direction");
check(await d.evaluate(() => document.querySelector('thead th[data-sort="playtime"]').textContent.trim()) === "Playtime", "the Playtime header is the plain word");
check(await d.evaluate(() => !document.querySelector("tbody .ratecell .dot, tbody .wrcell .dot")), "no colour dots beside scores that carry the colour themselves");
const dates = await d.evaluate(() => [...document.querySelectorAll("tbody tr")].filter(r => r.querySelector(".age")).flatMap(r =>
  [r.querySelector(".age").textContent, r.querySelector(".updated").textContent, r.querySelector(".updcad")?.textContent || ""]));
check(["14d ago", "5mo ago", "16yr ago", "1yr ago", "11mo ago", "6yr ago", "none", "12 in 90d", "5 in 1yr"].every(w => dates.includes(w)), `ages in plain words (${[...new Set(dates)].join(", ")})`);

console.log("\n== table: opening Tags on a narrow window (37, 38) ==");
await d.setViewportSize({ width: 1280, height: 900 });
await d.waitForTimeout(150);
const toggle = () => d.evaluate(() => ({ text: document.getElementById("tagsToggle").textContent, folded: document.body.classList.contains("tags-collapsed"),
  trend: !!document.querySelector('thead th[data-sort="trend"]').offsetWidth, chips: [...document.querySelectorAll("tbody [data-tag]")].some(e => e.offsetWidth) }));
let g = await toggle();
check(g.folded && g.text === "Tags" && g.trend && !g.chips, "1280px: Tags starts folded behind a button that says so");
await d.click("#tagsToggle");
await d.waitForTimeout(100);
g = await toggle();
let t = await table(d);
check(!g.folded && g.text === "hide" && g.chips, "one click opens it, and the button now says hide");
check(!g.trend && t.columns === 11, "Trend makes room for it");
none([...t.heads, ...t.cells], "...and everything still fits");
check(t.sideways <= 0, "...without pushing the page sideways");
await d.click("#tagsToggle");
check((await toggle()).trend, "hiding Tags brings Trend back");
await d.setViewportSize({ width: 1366, height: 900 });
await d.waitForTimeout(150);
check((await table(d)).columns === 12, "1366px: all twelve columns");

// ---------------------------------------------------------------------------------------------
console.log("\n== header: menus, one row, Reset (41, 42) ==");
await d.evaluate(() => { cycleTag("war", -1); state.minScore = 50; update(); });
for (const w of [620, 1280, 1366, 1920]) {
  await d.setViewportSize({ width: w, height: 900 });
  await d.waitForTimeout(150);
  for (const id of ["statsMenu", "ways-to-use"]) {
    await d.click(`#${id} > summary`);
    const m = await d.evaluate(id => {
      const e = document.getElementById(id), b = e.querySelector("summary").getBoundingClientRect(), p = e.lastElementChild.getBoundingClientRect();
      return { aside: Math.max(0, p.left - b.right, b.left - p.right), below: p.top - b.bottom, off: Math.max(-p.left, p.right - document.documentElement.clientWidth) };
    }, id);
    check(m.aside === 0 && m.below >= 0 && m.below < 20 && m.off <= 0, `${w}px: ${id} opens under its button, on screen`);
    await d.keyboard.press("Escape");
  }
}
await d.setViewportSize({ width: 1280, height: 900 });
await d.waitForTimeout(150);
const bar = await d.evaluate(() => {
  const mid = s => { const r = document.querySelector(s).getBoundingClientRect(); return r.top + r.height / 2; };
  const c = getComputedStyle(document.querySelector("#rowReset")), x = getComputedStyle(document.querySelector("#rowTags .chip.exc"));
  return { rows: Math.abs(mid("#searchBox") - mid(".bar-tools")), level: Math.abs(mid("#rowReset") - mid("#rowTags .chip")), reset: c.backgroundColor + c.borderColor, chip: x.backgroundColor + x.borderColor };
});
check(bar.rows < 12, "1280px: the buttons share the first row with the search box");
check(bar.level <= 2, "Reset is level with the chips");
check(bar.reset !== bar.chip, "Reset does not look like an excluded tag");
await d.close();

// ---------------------------------------------------------------------------------------------
console.log("\n== filter controls always show the filters that are on (48) ==");
const controls = page => page.evaluate(() => {
  const o = {};
  document.querySelectorAll("#topbar input").forEach(e => { o["#" + e.id] = e.value; });
  document.querySelectorAll("#topbar button[aria-pressed]").forEach(e => {
    o[[...e.attributes].filter(a => a.name.startsWith("data-")).map(a => `${a.name}=${a.value}`).join() || "#" + e.id] = e.getAttribute("aria-pressed");
  });
  o["search x"] = String(document.getElementById("searchBox").classList.contains("has-q"));
  return o;
});
const f = await open(size(1500));
// Each step must leave the controls exactly as on a page opened fresh at the same address.
async function sameAsFresh(name) {
  const fresh = await open(size(1500), new URL(f.url()).search), want = await controls(fresh), got = await controls(f);
  await fresh.close();
  none(Object.keys(want).filter(k => want[k] !== got[k]).map(k => `${k} shows ${got[k]}`), name);
}
await f.evaluate(() => {
  const set = (id, v) => { const e = document.getElementById(id); e.value = v; for (const t of ["input", "change"]) e.dispatchEvent(new Event(t, { bubbles: true })); };
  set("q", "war"); set("minprice", 1); set("maxprice", 30); set("minhours", 2); set("maxhours", 2000);
  for (const s of ["#qb-before", '[data-ptmetric="down"]', '[data-trend="down"]', '[data-ratesrc="all"]', '[data-rev="2"]', '[data-tagmode="or"]', '[data-flag="ea"][data-val="hide"]', '[data-pc="sale"]'])
    document.querySelector(s).click();
  PRESETS = [{ id: "t", label: "Test shelf", query: "minscore=80&adult=hide&sort=qtpd&dir=-1" }];
  applyPreset("t");
});
await f.waitForTimeout(150);
check(await f.evaluate(() => state.q === "" && state.minPrice === null), "a shelf replaces what was set by hand");
await sameAsFresh("...and every box and button shows it");
await f.goBack(); await f.waitForTimeout(200);
check(await f.evaluate(() => state.q === "war" && document.getElementById("q").value === "war"), "Back brings the search back");
await sameAsFresh("...and every other control with it");
await f.goForward(); await f.waitForTimeout(200);
await sameAsFresh("Forward, the same");
await f.goBack(); await f.waitForTimeout(200);
await f.evaluate(() => document.querySelector(".sumreset").click());
await sameAsFresh("Reset, the same");
await f.close();

// ---------------------------------------------------------------------------------------------
console.log("\n== phone: the header holds still (43, 46) ==");
const p = await open(phone);
const moved = await p.evaluate(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms)), bad = [];
  for (let y = 0; y <= 260; y += 10) {
    scrollTo(0, 0); await wait(20);
    let flips = 0;
    const o = new MutationObserver(l => { flips += l.length; });
    o.observe(document.body, { attributes: true, attributeFilter: ["class"] });
    scrollTo(0, y); await wait(60);
    o.disconnect();
    if (flips > 2 || Math.abs(scrollY - y) > 1) bad.push(`at ${y}: ${flips} changes, page at ${Math.round(scrollY)}`);
  }
  return bad;
});
none(moved, "scrolled anywhere near the top, nothing moves or flickers by itself");
await p.evaluate(() => scrollTo(0, 900));
await p.waitForTimeout(100);
const stuck = await p.evaluate(() => {
  const s = document.querySelector(".filter-summary").getBoundingClientRect(), h = document.querySelector(".toolrow");
  return { top: s.top, line: getComputedStyle(h).borderBottomLeftRadius + getComputedStyle(document.querySelector(".barwrap")).borderBottomRightRadius,
           search: document.getElementById("q").getBoundingClientRect().bottom };
});
check(stuck.top <= 0 && stuck.top > -3 && stuck.search < 0, "further down, only the filter line and the two buttons under it stay, at the very top of the screen");
check(stuck.line === "0px0px", "...with square corners, flush with the list");
check(await p.evaluate(() => !!document.querySelector(".gexp svg")), "the watch-bigger button has a drawn icon (47)");
const corner = await p.evaluate(() => {
  const art = [...document.querySelectorAll(".gart")].find(a => a.querySelector(".glow"));
  const see = () => [".glow", ".gexp"].map(c => getComputedStyle(art.querySelector(c)).display !== "none").join();
  const still = see(); art.classList.add("rotating"); const playing = see(); art.classList.remove("rotating");
  return { still, playing };
});
check(corner.still === "true,false" && corner.playing === "false,true", "...and the new-low label makes way for it while a preview plays (51)");

console.log("\n== phone: Display on the left, the links on the right, Filters and Sort side by side (2 Jan 2027) ==");
await p.evaluate(() => scrollTo(0, 0));
for (const w of [320, 360, 390, 412, 720, 721, 1000, 1279]) {
  await p.setViewportSize({ width: w, height: 839 });
  const r = await p.evaluate(() => {
    const box = s => document.querySelector(s).getBoundingClientRect(), mid = s => box(s).top + box(s).height / 2;
    const show = box("#collapseBtn"), sort = box("#sortBtn"), cut = [];
    // As it is, then with wider letters: a phone may draw the page in another font. "Sort:" may go, the name and its arrow may not.
    for (const wider of ["", "1px"]) for (const k in SORT_LABELS) {
      state.sortKey = k; renderSummary();
      const b = document.getElementById("sortBtn"), name = b.querySelector("b"); b.style.letterSpacing = wider;
      const n = name.getBoundingClientRect(), o = b.getBoundingClientRect();
      if (n.left < o.left + 2 || n.right > o.right - 2 || n.top < o.top || n.bottom > o.bottom || n.height > 30) cut.push(SORT_LABELS[k] + (wider && " (wider letters)"));
      b.style.letterSpacing = "";
    }
    state.sortKey = "qtpd"; renderSummary();
    document.getElementById("randomBtn").style.display = "";             // the fullest line: Lucky too
    const tools = [...document.querySelectorAll(".bar-tools .util-btn")].map(e => e.getBoundingClientRect());
    return { level: show.top === sort.top && show.height >= 42 && sort.height >= 42, cut, line: new Set(tools.map(t => t.top)).size === 1, small: tools.some(t => t.height < 40),
      display: Math.round(box("#dispMenu").left + 9 - box("#logoToggle").left), right: Math.round(box("#searchBox").right - box("#helpBtn").right + 9), apart: box("#statsMenu").left - box("#dispMenu").right,
      own: mid(".bar-tools") > box("#searchBox").bottom, over: document.documentElement.scrollWidth - innerWidth };
  });
  check(r.level && !r.cut.length && r.line && !r.small && r.over <= 0, `${w}px: both buttons level and a finger tall, every sort's name whole, the links on one line${r.cut.length ? " — cut: " + r.cut : ""}`);
  if (w <= 720) check(r.own && !r.display && !r.right && r.apart >= 0, `${w}px: Display starts under the logo, ? ends under the search box`);
}
await p.setViewportSize(phone.viewport);
await p.evaluate(() => { update(); document.querySelector("#dispMenu > summary").click(); });
const disp = await p.evaluate(() => { const b = document.getElementById("dispPop").getBoundingClientRect(), s = document.querySelector("#dispMenu > summary").getBoundingClientRect();
  return { on: [...document.querySelectorAll("#dispPop button, #rbLegend")].every(e => { const r = e.getBoundingClientRect(); return r.width && r.left >= b.left && r.right <= b.right; }), under: b.top - s.bottom, off: b.left < 0 || b.right > innerWidth }; });
check(disp.on && disp.under >= 0 && disp.under < 12 && !disp.off, "Display opens under its button, with View, Preview, Colour, Skin and the key");
await p.evaluate(() => document.querySelector('#dispPop [data-view="card"]').click());
check(await p.evaluate(() => state.view === "card" && document.getElementById("dispMenu").open), "...stays open while they are changed");
await p.evaluate(() => { setView("grid"); document.querySelector(".filter-summary").click(); });
check(await p.evaluate(() => !document.getElementById("dispMenu").open), "...and closes on a tap outside");
await p.evaluate(() => scrollTo(0, 900)); await p.waitForTimeout(80);
await p.click("#sortBtn"); await p.waitForTimeout(80);
const pop = await p.evaluate(() => { const b = document.getElementById("popover").getBoundingClientRect(), o = [...document.querySelectorAll("#popover button")];
  return { all: o.length === Object.keys(SORT_LABELS).length + 2, tall: o.every(e => e.offsetHeight >= 42), on: b.left >= 0 && b.right <= innerWidth && b.top >= 0 && b.bottom <= innerHeight }; });
check(pop.all && pop.tall && pop.on, "further down the page, Sort is still there and lists every sort, each a finger tall");
await p.click('#popover [data-sortk="price_final"]'); await p.click('#popover [data-sortdir="1"]');
check(await p.evaluate(() => state.sortKey === "price_final" && state.sortDir === 1 && document.getElementById("sortBtn").textContent === "Sort: Price ↑"), "...and the button names the sort that was picked");
await p.evaluate(() => { closePopover(); resetAll(); });

console.log("\n== phone: the value a card is sorted by is never cut off (2 Jan 2027) ==");
for (const w of [320, 360, 390, 412]) {
  await p.setViewportSize({ width: w, height: 839 });
  none(await p.evaluate(() => {
    const cut = new Set();
    for (const src of ["all", "recent"]) for (const k in SORT_LABELS) {
      state.ratingSource = src; state.sortKey = k; render();
      for (const v of document.querySelectorAll(".gcard .gsortval")) {
        const line = v.parentElement.getBoundingClientRect(), r = v.getBoundingClientRect();
        if (r.right > line.right + 1 || r.left < line.left - 1 || r.bottom > v.closest(".gcard").getBoundingClientRect().bottom) cut.add(`${SORT_LABELS[k]}: ${v.textContent}`);
      }
    }
    resetAll(); return [...cut];
  }), `${w}px: every sort`);
}
await p.setViewportSize(phone.viewport);

console.log("\n== phone: Show filters opens where you are (49) ==");
for (const y of [0, 60, 117, 130, 900, 3000]) {
  const r = await p.evaluate(async y => {
    const wait = ms => new Promise(r => setTimeout(r, ms)), list = () => document.querySelector(".wrap.body").getBoundingClientRect().top;
    scrollTo(0, y); await wait(60);
    const was = list(), b = document.getElementById("collapseBtn");
    b.click(); await wait(80);
    const q = document.querySelector(".bar-filters").getBoundingClientRect(), h = b.getBoundingClientRect();
    const open = Math.min(innerHeight, q.bottom) - Math.max(0, q.top), hide = h.top >= 0 && h.bottom <= innerHeight + 1;
    const search = document.getElementById("q").getBoundingClientRect().bottom > 0;
    b.click(); await wait(80);
    return { open, hide, search, back: Math.abs(list() - was) };
  }, y);
  check(r.open > 250 && r.hide, `opened at ${y}px: the filters and Hide filters are on screen`);
  check(r.back <= 1, "...and closing them leaves the list where it was");
  if (!y) check(r.search, "...with the search box still there, at the top of the page");
}
const through = await p.evaluate(async () => {            // opened at the top, the panel runs down the page
  const wait = ms => new Promise(r => setTimeout(r, ms)), b = document.getElementById("collapseBtn");
  document.querySelectorAll(".filter-section").forEach(s => s.classList.add("open"));
  scrollTo(0, 40); await wait(60); b.click(); await wait(60);
  scrollTo(0, 700); await wait(60); b.click(); await wait(60);
  return scrollY;
});
check(through === 40, `closing after scrolling through the filters goes back too (${through}px)`);
await p.evaluate(() => { document.getElementById("q").value = "war"; state.q = "war"; update(); scrollTo(0, 900); });
await p.waitForTimeout(80);
await p.evaluate(() => document.querySelector('.filter-summary [data-sumf="q"]').click());
await p.waitForTimeout(80);
check(await p.evaluate(() => scrollY === 0 && document.activeElement.id === "q"), "the search chip goes up to the search box, which is not in the panel");

console.log("\n== phone: Card view in two columns (50) ==");
await p.evaluate(() => { state.q = ""; document.getElementById("q").value = ""; update(); setView("card"); });
await p.waitForTimeout(100);
none(await p.evaluate(() => [...document.querySelectorAll("tbody tr")].filter(r => r.querySelector(".gtitle")).flatMap((r, i) => {
  const cells = [...r.children].filter(c => c.offsetWidth && !["Game", "Tags", "QTPD"].includes(c.dataset.label));
  const labels = new Set(cells.map(c => Math.round(c.getBoundingClientRect().left)));
  const values = new Set(cells.map(c => Math.round([...c.children].find(e => e.offsetWidth).getBoundingClientRect().left)));
  const box = r.querySelector(".tdqtpd").getBoundingClientRect(), full = r.querySelector('td[data-label="Game"]').getBoundingClientRect();
  return labels.size > 1 || values.size > 1 || Math.abs(box.width - full.width) > 1 ? [`card ${i + 1}: labels at ${[...labels]}, values at ${[...values]}`] : [];
})), "every card lines its labels up in one column and its values in another, under a full-width QTPD box");
await p.evaluate(() => { setView("grid"); state.q = "war"; update(); });
await p.waitForTimeout(100);

console.log("\n== phone: the filter panel in Grid view (44, 45) ==");
const grid = await p.evaluate(() => {
  setFiltersCompact(false);
  document.querySelectorAll(".filter-section").forEach(s => s.classList.add("open"));
  const panel = document.querySelector(".bar-filters").getBoundingClientRect(), one = document.querySelector(".section-body").getBoundingClientRect().left;
  const side = [...document.querySelectorAll(".taggroup")].filter(t => {
    const l = t.querySelector(".grouplabel"), r = document.createRange(); r.selectNodeContents(l);
    const n = r.getBoundingClientRect(), c = t.querySelector(".chip").getBoundingClientRect();
    return n.bottom > c.top || n.left > c.left + 1 || n.height > 24;
  }).map(t => t.dataset.group);
  const step = document.querySelector(".steppers button").getBoundingClientRect();
  const out = [...document.querySelectorAll(".bar-filters :is(button, input, .field)")].filter(e => e.offsetWidth && e.getBoundingClientRect().right > panel.right + 0.5).map(e => e.id || e.textContent.trim().slice(0, 20));
  const counts = [...document.querySelectorAll(".taggroup .ct")].filter(e => e.offsetWidth).map(e => e.innerText.trim());
  return { view: document.body.classList.contains("grid-view"), groups: document.querySelectorAll(".taggroup").length, counts, side, out, step: step.width >= 30 && step.height >= 23 };
});
check(grid.view && grid.groups > 1, `a phone opens on Grid, and the panel lists ${grid.groups} tag groups`);
none(grid.side, "each tag group's name is on one line of its own, above its tags");
none(grid.out, "nothing sticks out of the panel, Import and long tags included");
check(grid.step, "the price arrows are big enough to tap");
check(grid.counts.length > 3 && grid.counts.every(c => /^\d+$/.test(c)), `one count per tag, the current results' (${grid.counts.slice(0, 3).join(", ")})`);
await p.close();
const s = await open(size(1028, 768));
const small = await s.evaluate(() => {
  state.q = "war"; update();
  setFiltersCompact(false);
  document.querySelectorAll(".filter-section").forEach(s => s.classList.add("open"));
  const top = e => document.querySelector(e).getBoundingClientRect().top;
  return { wish: top("#wishBox") < top('.filter-section[data-section="value"]'), label: document.querySelector(".grouplabel").offsetWidth === 120, count: document.querySelector(".taggroup .ct").innerText };
});
check(small.wish && small.label, "a small desktop window keeps the wider, shorter arrangement");
check(/^\d+ \/ \d+$/.test(small.count), `...and both counts (${small.count})`);
await s.close();
const w = await open(phone, "#wishBox", false);
await w.waitForTimeout(150);
check(await w.evaluate(() => { const r = document.getElementById("wishBox").getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }), "a #wishBox link opens the panel at the wishlist box");
await w.evaluate(() => document.getElementById("collapseBtn").click());
await w.waitForTimeout(100);
check(await w.evaluate(() => scrollY) === 0, "...and closing it shows the top of the list");
await w.close();

check(!errs.length, `no uncaught JS errors (${errs.length})${errs.length ? " " + errs[0] : ""}`);
await browser.close(); srv.close();
console.log(fails ? `\n${fails} CHECKS FAILED` : "\nall checks passed");
process.exit(fails ? 1 : 0);
