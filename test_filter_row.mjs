// test_filter_row.mjs — the desktop filter row, its menus, the pinned column and the one-line shelves
// (ARCHITECTURE.md §11, "The filter row").
//
// Same setup as test_filters.mjs: the REAL index.html in Chromium with every JSON layer absent, then
// a small synthetic catalogue put in its place, so nothing here depends on the live data.
//
//     npm install playwright
//     node test_filter_row.mjs

import { chromium } from "playwright";
import http from "http"; import fs from "fs"; import path from "path";

const ROOT = process.env.RD_ROOT || process.cwd();
const srv = http.createServer((req, res) => {
  const f = path.join(ROOT, decodeURIComponent(req.url.split("?")[0]));
  if (!f.endsWith("index.html") || !fs.existsSync(f)) { res.writeHead(404); res.end("nope"); return; }
  res.writeHead(200, { "Content-Type": "text/html" });
  res.end(fs.readFileSync(f));
});
await new Promise(r => srv.listen(8093, r));
const URL0 = "http://127.0.0.1:8093/index.html";

let fails = 0;
const check = (ok, name) => { console.log((ok ? "  ok:   " : "  FAIL: ") + name); if (!ok) fails++; };
const same = (a, b, name) => check(JSON.stringify(a) === JSON.stringify(b), `${name}${JSON.stringify(a) === JSON.stringify(b) ? "" : ` — got ${JSON.stringify(a)}, want ${JSON.stringify(b)}`}`);

const browser = await chromium.launch();
const errs = [];
async function open(width, query = "", saved = {}) {
  const page = await browser.newPage({ viewport: { width, height: 1000 } });
  page.on("pageerror", e => errs.push(String(e)));
  await page.addInitScript(s => { for (const k in s) localStorage.setItem(k, s[k]); }, saved);
  await page.route(u => !u.href.startsWith("http://127.0.0.1:8093/"), r => r.abort());
  await page.goto(URL0 + query, { waitUntil: "networkidle" });
  await page.waitForFunction(() => typeof state !== "undefined" && state.data && state.data.games.length > 0);
  await page.evaluate(() => {
    window.HAS_PICS = true;
    state.data.games = Array.from({ length: 200 }, (_, i) => ({ appid: i + 1, title: "Game " + i, url: "#", release_ts: 1600000000, last_update_ts: NOW() - 86400,
      rating_pct: 60 + i % 40, review_count: 5000, price_initial: 10 + i, price_final: 10 + i, discount_pct: 0, len: 20 + i, len_n: 100,
      tags: ["Strategy", "War", "Action", "Co-op", "2D"].slice(i % 3) }));
    computeFullCounts(); update();
  });
  return page;
}
const wait = (p, ms = 120) => p.waitForTimeout(ms);
const button = (p, m) => p.evaluate(m => { const g = document.querySelector(`.fbg[data-fm="${m}"]`); return { text: g.querySelector(".fb-v")?.textContent || "", on: g.classList.contains("on") }; }, m);
const press = (p, m) => p.click(`.fbg[data-fm="${m}"] > .fb`);
const isOpen = p => p.evaluate(() => !!document.querySelector("#barFilters").offsetWidth);

console.log("\n== the row takes one line and no game off the screen ==");
const p = await open(1920);
for (const w of [1280, 1366, 1440, 1536, 1679, 1680, 1879, 1880, 1920, 2048, 2560]) {
  await p.setViewportSize({ width: w, height: 1000 }); await wait(p, 150);
  const r = await p.evaluate(() => ({ row: document.querySelector("#filterRow").offsetHeight, bar: document.querySelector("#topbar").offsetHeight,
    sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    old: ["#filterSummary", "#collapseBtn", "#barFilters", "#resultBar"].filter(s => document.querySelector(s).offsetWidth) }));
  check(r.row < 60 && r.bar < 140 && r.sideways <= 0, `${w}px: one line (${r.row}px, header ${r.bar}px)`);
  same(r.old, [], `${w}px: nothing of the old panel is drawn`);
}
await p.setViewportSize({ width: 1920, height: 1000 }); await wait(p);

console.log("\n== every control is in exactly one menu, and a menu shows only its own ==");
const all = await p.evaluate(() => {
  const list = [...document.querySelectorAll("#barFilters :is(button, input)")].filter(e => !e.closest(".section-head") && e.id !== "clear");
  const menus = new Set([...document.querySelectorAll(".fbg")].map(e => e.dataset.fm));
  return { lost: list.filter(e => !menus.has(e.closest("[data-m]")?.dataset.m)).map(e => e.id || e.textContent), total: list.length };
});
same(all.lost, [], `all ${all.total} controls belong to a menu of the row`);
const list0 = await p.evaluate(() => document.querySelector(".tablecard").getBoundingClientRect().top);
for (const m of ["release", "price", "length", "rating", "reviews", "dates", "features", "wishlist", "co", "tags", "display"]) {
  await press(p, m); await wait(p, 60);
  const r = await p.evaluate(m => {
    const panel = document.querySelector("#barFilters"), b = panel.getBoundingClientRect(), at = document.querySelector(`.fbg[data-fm="${m}"]`).getBoundingClientRect();
    const seen = [...panel.querySelectorAll("button, input")].filter(e => e.offsetWidth);
    return { n: seen.length, foreign: seen.filter(e => e.closest("[data-m]").dataset.m !== m).length, out: seen.filter(e => { const r = e.getBoundingClientRect(); return r.left < b.left || r.right > b.right; }).length,
             under: b.top - at.bottom, aside: Math.max(0, b.left - at.right, at.left - b.right), screen: b.left >= 0 && b.right <= innerWidth && b.bottom <= innerHeight,
             list: document.querySelector(".tablecard").getBoundingClientRect().top };
  }, m);
  check(r.n > 0 && !r.foreign && !r.out, `${m}: its ${r.n} controls and no others`);
  check(r.under >= 0 && r.under < 12 && !r.aside && r.screen && r.list === list0, "...under its button, on screen, and the list does not move");
}
await press(p, "display");
check(!await isOpen(p), "a second click on the button closes it");

console.log("\n== buttons say what is on ==");
same(await button(p, "reviews"), { text: "100+", on: false }, "the review floor, a default, is named but not gold");
same(await button(p, "features"), { text: "no adult", on: false }, "so is the adult default");
same(await button(p, "release"), { text: "Released", on: false }, "...and Released");
check(await p.evaluate(() => document.querySelector("#rowReset").hidden), "nothing is changed, so there is no Reset");
await press(p, "price");
await p.fill("#maxprice", "50"); await wait(p, 400);
same(await button(p, "price"), { text: "≤ $50", on: true }, "a price ceiling");
await p.click('[data-pc="full"]'); await p.click("#qb-before"); await wait(p);
same(await button(p, "price"), { text: "full-price QTPD +2", on: true }, "three price filters: one named, the rest counted");
check(await isOpen(p), "the menu stays open while its filters are changed");
await p.click('.fbg[data-fm="price"] > .fb-x'); await wait(p);
same(await p.evaluate(() => [state.maxPrice, state.priceClass.size, state.qBasis, document.querySelector("#maxprice").value]), [null, 3, "after", ""], "its ✕ clears that group");
await press(p, "features");
await p.click('[data-adult="any"]'); await wait(p);
same(await button(p, "features"), { text: "adult included", on: true }, "switching the adult default off shows");
await p.click('.fbg[data-fm="features"] > .fb-x'); await wait(p);
same([await p.evaluate(() => state.flags.adultF), await button(p, "features")], ["hide", { text: "no adult", on: false }], "...and ✕ puts it back to Exclude, never to Any");

console.log("\n== tags: chips in the row, menus that survive their own redraws ==");
await press(p, "tags");
check(await p.evaluate(() => document.activeElement.id === "tagSearch"), "the cursor is in the tag search");
await p.click('#tagrail [data-tag="strategy"]'); await wait(p);
check(await isOpen(p), "requiring a tag redraws the tags and leaves the menu open");
await p.click('#rowTags [data-tag="strategy"]'); await wait(p);
check(await isOpen(p) && await p.evaluate(() => state.tagsExc.has("strategy")), "its chip in the row cycles it on");
await p.fill("#tagSearch", "war");
await p.keyboard.press("Escape"); const one = await isOpen(p);
await p.keyboard.press("Escape");
check(one && !await isOpen(p), "Esc empties the tag search first, then closes the menu");
check(await p.evaluate(() => document.activeElement.closest(".fbg")?.dataset.fm === "tags"), "...with the focus back on its button");
await press(p, "dates"); await p.click("#relYearsBtn"); await wait(p);
await p.click('[data-ry="2020"]'); await wait(p);
await p.keyboard.press("Escape");
check(await isOpen(p) && (await button(p, "dates")).text === "released 2020", "the year grid opens over the menu and closes alone");
await p.mouse.click(1000, 800); await wait(p);
check(!await isOpen(p), "a click outside closes the menu");
await p.evaluate(() => { state.qRangeTouched = true; state.qMinVal = 0.01; setBasis("before"); });
await p.click("#rowReset"); await wait(p);
check(await p.evaluate(() => !document.querySelector("#filterRow .fbg.on") && document.querySelector("#rowReset").hidden && !state.qRangeTouched), "Reset clears everything, the QTPD range and price basis too");

console.log("\n== a shelf's filters stay on that one line ==");
for (const w of [1366, 1439, 1440, 1535, 1536, 1679, 1680, 1879, 1880, 1999, 2000, 2048]) {
  await p.setViewportSize({ width: w, height: 1000 });
  const tall = [];
  for (const q of ["pc=sale&minsale=50&minscore=80&rev=4&ratesrc=all&adult=hide&sort=discount_pct&dir=-1", "rel=1yr&minscore=80&rev=4&ratesrc=all&adult=hide&sort=release_ts&dir=-1",
    "ai=hide&noflags=ea,eula,fse,iap,drm,acct&minscore=80&rev=3,4&ratesrc=all&adult=hide&exc=idle,incremental,clicker,idler&sort=release_ts&dir=-1",
    "pc=sale&low=at&minscore=80&rev=4&ratesrc=all&adult=hide&sort=review_count&dir=-1", "pc=sale&pmax=10&minscore=70&rev=4&ratesrc=all&adult=hide&sort=qtpd&dir=-1",
    "flags=demo&minscore=80&rev=3,4&ratesrc=all&adult=hide&exc=idle,incremental,clicker,idler,mmorpg,massively+multiplayer,free+to+play&sort=qtpd&dir=-1"]) {
    await p.evaluate(q => { PRESETS = [{ id: "x", label: "x", blurb: "", query: q }]; if (activePresetId() !== "x") applyPreset("x"); }, q); await wait(p, 60);
    const h = await p.evaluate(() => document.querySelector("#filterRow").offsetHeight); if (h > 60) tall.push(`${q.slice(0, 20)} ${h}px`);
  }
  none(tall, `${w}px: every shelf`);
}
const fold = await p.evaluate(() => { const m = document.querySelector("#rowTagsMore"); return { text: m.textContent, seen: [...document.querySelectorAll("#rowTags .chip")].filter(c => c.offsetWidth).length }; });
check(!!fold.seen && fold.text === `+${7 - fold.seen}`, `tags that do not fit are counted (${fold.seen} shown, ${fold.text})`);
await p.click("#rowTagsMore"); await wait(p);
check(await isOpen(p) && await p.evaluate(() => [...document.querySelectorAll("#tagrail .chip.exc")].length > 0 || !!document.querySelector("#tagrail").offsetWidth), "...and +N opens the Tags menu");
await p.keyboard.press("Escape"); await p.click("#rowReset"); await wait(p);

console.log("\n== laptops: Wishlist and Publisher share More ==");
await p.setViewportSize({ width: 1440, height: 1000 }); await wait(p);
await press(p, "more"); await wait(p);
check(await p.evaluate(() => ["#steamid", "#co"].every(s => document.querySelector(s).offsetWidth)), "both boxes are in it");
await p.fill("#co", "xyz"); await wait(p);
check((await button(p, "more")).text === "“xyz”" && (await button(p, "more")).on, "More names the publisher");
await p.click('.fbg[data-fm="more"] > .fb-x'); await wait(p);
check(await p.evaluate(() => state.co === ""), "...and clears it");
await p.keyboard.press("Escape");

console.log("\n== the pinned column ==");
await p.setViewportSize({ width: 1680, height: 1000 }); await wait(p);
await p.click("#pinBtn"); await wait(p, 200);
const column = () => p.evaluate(() => { const c = document.querySelector(".fside-in").getBoundingClientRect(), t = document.querySelector(".tablecard").getBoundingClientRect();
  const over = [...document.querySelectorAll("#barFilters :is(button, input)")].filter(e => e.offsetWidth && e.getBoundingClientRect().right > c.right - 1).length;
  return { shown: !!c.width, beside: c.right <= t.left, screen: c.top >= 0 && c.bottom <= innerHeight, over, top: c.top, bar: document.querySelector("#topbar").getBoundingClientRect().bottom,
           row: document.querySelector("#filterRow").offsetWidth, sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth }; });
await p.evaluate(() => { for (const s of ["flags", "tags"]) openSectionByName(s); });
let c = await column();
check(c.shown && c.beside && c.screen && !c.row && c.sideways <= 0, "All filters puts the filters beside the list, in place of the row");
check(!c.over, "every button fits the column");
none(await p.evaluate(() => [...document.querySelectorAll("tbody td, thead th")].filter(td => { const b = td.getBoundingClientRect(); return b.width && [...td.querySelectorAll("*")].some(e => { const r = e.getBoundingClientRect(); return r.width && !e.closest(".pop") && r.right > b.right + 1; }); }).map(td => td.dataset.label || td.textContent)), "1680px: the table beside it still cuts nothing off");
await p.click('#barFilters [data-minscore="80"]'); await wait(p);
check(await p.evaluate(() => state.minScore === 80 && !document.querySelector("#sideReset").hidden), "a filter works from there");
await p.mouse.move(1200, 700); await p.mouse.wheel(0, 2500); await wait(p, 400);
c = await column(); check(c.screen && c.top === 10, "deep in the list it is still there");
await p.mouse.wheel(0, -200); await wait(p, 500);
c = await column(); check(c.screen && c.top >= c.bar && c.bar > 0, "...and makes room for the bar that slides in");
await p.evaluate(() => scrollTo(0, 0)); await wait(p, 200);
await p.setViewportSize({ width: 1600, height: 1000 }); await wait(p, 200);
check(await p.evaluate(() => document.body.classList.contains("fmenus") && !!document.querySelector("#filterRow").offsetWidth), "a window too small for it gets the row");
await p.setViewportSize({ width: 1900, height: 1000 }); await wait(p, 200);
check((await column()).shown, "...and the column again when there is room");
await p.click("#unpinBtn"); await wait(p, 200);
check(await p.evaluate(() => document.body.classList.contains("fmenus") && localStorage.getItem("qtpd.filtersPinned") === "0"), "Unpin goes back to the row");
await p.close();
const again = await open(1920, "", { "qtpd.filtersPinned": "1" });
check(await again.evaluate(() => document.body.classList.contains("fpinned") && !!document.querySelector("#fside #barFilters")), "a pinned column is remembered");
await again.close();

console.log("\n== under 1280px: the panel, as before ==");
const n = await open(1100);
await n.click("#collapseBtn"); await wait(n);
check(await n.evaluate(() => !document.querySelector("#filterRow").offsetWidth && ["steamid", "minprice", "qmin"].every(i => document.getElementById(i).offsetWidth) && !!document.querySelector("#resultBar #viewSwitch")), "Show filters opens every section, and View sits over the list");
await n.setViewportSize({ width: 1400, height: 1000 }); await wait(n, 200);
check(!await isOpen(n) && await n.evaluate(() => !!document.querySelector("#filterRow #viewSwitch")), "a window that grows swaps the open panel for the row");
await n.setViewportSize({ width: 1100, height: 1000 }); await wait(n, 200);
check(await n.evaluate(() => [...document.querySelectorAll("#resultBar button")].map(b => b.textContent.trim()).slice(0, 4).join() === "Table,Card,Grid,Video"), "...and back, in the same order");
await n.close();

console.log("\n== shelves: one line, turned by the mouse wheel ==");
const s = await open(1280);
await s.evaluate(() => { PRESETS = Array.from({ length: 11 }, (_, i) => ({ id: "p" + i, label: "A long shelf name number " + i, blurb: "", query: "minscore=60&adult=hide&per=" + (10 + i), ...(i ? {} : { short: "Short" }) })); renderPresets(); });
const shelf = () => s.evaluate(() => { const h = document.querySelector("#presetBar"); return { h: h.offsetHeight, x: Math.round(h.scrollLeft), first: h.querySelector(".preset").textContent, end: h.classList.contains("at-end"), y: scrollY }; });
let b = await shelf();
check(b.h < 50 && !b.end, `one line (${b.h}px), with a fade`);
check(b.first === "Short", "a shelf with a short name shows that, one without shows its full name");
await s.mouse.move(600, await s.evaluate(() => { const r = document.querySelector("#presetBar").getBoundingClientRect(); return r.top + 20; }));
await s.mouse.wheel(0, 150); await wait(s, 200); b = await shelf();
check(b.x > 100 && b.y === 0, "the wheel moves the row, not the page");
for (let i = 0; i < 25; i++) await s.mouse.wheel(0, 150);
await wait(s, 300); b = await shelf();
check(b.end && b.y > 0, "at its end the wheel scrolls the page again");
await s.close();

function none(list, name) { check(!list.length, name + (list.length ? ` — ${list.slice(0, 6).join("; ")}` : "")); }
check(!errs.length, `no uncaught JS errors (${errs.length})${errs.length ? " " + errs[0] : ""}`);
await browser.close(); srv.close();
console.log(fails ? `\n${fails} CHECKS FAILED` : "\nall checks passed");
process.exit(fails ? 1 : 0);
