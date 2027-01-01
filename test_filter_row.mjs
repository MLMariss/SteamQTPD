// test_filter_row.mjs — the desktop filter row, its menus, the All filters panel, what is hidden and
// why, and the one-line shelves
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
  const list = [...document.querySelectorAll("#barFilters :is(button, input)")].filter(e => !e.closest(".section-head, .fm-foot") && e.id !== "clear");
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
same(await button(p, "reviews"), { text: "100+", on: true }, "the review floor is a default, and gold: it hides games");
same(await button(p, "features"), { text: "no adult", on: true }, "so is the adult default");
same(await button(p, "release"), { text: "Released", on: false }, "Released games names the list, and is never gold");
await press(p, "price");
await p.fill("#maxprice", "50"); await wait(p, 400);
same(await button(p, "price"), { text: "≤ $50", on: true }, "a price ceiling");
await p.click('[data-pc="full"]'); await p.click("#qb-before"); await wait(p);
same(await button(p, "price"), { text: "≤ $50 +2", on: true }, "three price settings: one that hides games is named, the rest counted");
check(await isOpen(p), "the menu stays open while its filters are changed");
await p.click('.fbg[data-fm="price"] > .fb-x'); await wait(p);
same(await p.evaluate(() => [state.maxPrice, state.priceClass.size, state.qBasis, document.querySelector("#maxprice").value]), [null, 3, "after", ""], "its ✕ clears that group");
await press(p, "features");
await p.click('[data-adult="any"]'); await wait(p);
same(await button(p, "features"), { text: "adult included", on: false }, "switching the adult default off is named, and not gold: it hides nothing");
await p.click('[data-adult="hide"]'); await p.click('[data-flag="ea"][data-val="hide"]'); await wait(p);
await p.click('.fbg[data-fm="features"] > .fb-x'); await wait(p);
same([await p.evaluate(() => [state.flags.ea, state.flags.adultF]), await button(p, "features")], [["any", "hide"], { text: "no adult", on: true }], "Features' ✕ turns off the others and leaves adult games hidden");
await p.click('.fbg[data-fm="features"] > .fb-x'); await wait(p);
check(await p.evaluate(() => state.flags.adultF === "any"), "...and only when nothing else is on, the adult filter itself");
await p.evaluate(() => resetAll()); await wait(p);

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
check(await p.evaluate(() => [...document.querySelectorAll("#filterRow .fbg.on")].map(g => g.dataset.fm).join() === "features" && !state.qRangeTouched && state.qBasis === "after"), "Clear all leaves the adult filter alone on, the QTPD range and price basis off");

console.log("\n== what is hidden, and why ==");
const pill = () => p.evaluate(() => document.querySelector("#meta .hidpill")?.textContent || "");
const meta = () => p.evaluate(() => document.querySelector("#meta").firstElementChild.textContent);
const reset = () => p.evaluate(() => document.querySelector("#rowReset").hidden ? "" : document.querySelector("#rowReset").textContent);
const why = () => p.evaluate(() => [...document.querySelectorAll(".whypop .wy-l")].filter(l => l.querySelector("[data-off]")).map(l => l.querySelector("b").textContent + " " + l.querySelector(".wy-n").textContent));
await p.evaluate(() => {               // 200 games: 120 with few reviews, 30 adult, 20 of them both
  state.data.games.forEach((g, i) => { g.review_count = i < 120 ? 50 : 5000; g.store_adult = i >= 100 && i < 130; });
  resetAll();
});
await wait(p);
same([await meta(), await pill(), await reset()], ["70 of 200 games", "130 hidden ▾", "Clear all"], "the count says how many are hidden");
await p.click("#meta .hidpill"); await wait(p);
same(await why(), ["Fewer than 100 reviews +100", "Adult content +10"], "each filter says how many games it alone leaves out");
check(await p.evaluate(() => document.querySelector(".wy-r").textContent.startsWith("20 more")), "...and the overlap is named, so the numbers add up");
await p.click(".whypop [data-reset]"); await wait(p);
same([await meta(), await pill(), await why()], ["170 of 200 games", "30 hidden ▾", ["Adult content +30"]], "Clear all shows everything but adult games");
check(await p.evaluate(() => state.flags.adultF === "hide" && !visibleGames().some(isAdult)), "...which stay hidden");
await p.click(".whypop [data-home]"); await wait(p);
same([await meta(), new URL(p.url()).search], ["70 of 200 games", ""], "Recommended filters brings the first view back");
await p.click('.whypop [data-off="0"]'); await wait(p);
same(await meta(), "170 of 200 games", "a line's button turns off that filter alone");
await p.keyboard.press("Escape"); await wait(p);
check(await p.evaluate(() => !document.querySelector("#popHost.on") && !!document.activeElement.closest(".hidpill")), "Esc closes it, focus back on the count");
same(await reset(), "Recommended filters", "with nothing left to clear, the button offers the recommended filters");
await p.click("#rowReset"); await wait(p);
same([await meta(), await reset()], ["70 of 200 games", "Clear all"], "...and they are one click away");
await p.evaluate(() => { state.flags.adultF = "only"; update(); }); await p.click("#rowReset"); await wait(p);
check(await p.evaluate(() => state.flags.adultF === "hide"), "clearing 'adult only' goes back to hidden");
await p.evaluate(() => { state.minPrice = 20; state.tagsInc.add("war"); state.q = ""; update(); });
const sum = await p.evaluate(() => { const was = JSON.stringify([state.minPrice, [...state.tagsInc], state.flags]); const n = whyLines().map(l => countAfter(l.off)); return { n: n.every(x => x > state._totalFiltered), kept: was === JSON.stringify([state.minPrice, [...state.tagsInc], state.flags]) }; });
check(sum.n && sum.kept, "counting what a filter hides changes none of them");
await p.fill("#q", "Game 150"); await wait(p, 300);
check(await pill() === "", "a typed search asked for particular games: nothing is called hidden");
await p.evaluate(() => { state.data.games.forEach(g => { g.review_count = 5000; g.store_adult = false; }); document.querySelector("#logoToggle").click(); }); await wait(p, 200);
same([await p.evaluate(() => [state.q, state.minPrice, state.tagsInc.size]), new URL(p.url()).search], [["", null, 0], ""], "the logo goes home");

console.log("\n== a shelf's filters stay on that one line ==");
for (const w of [1280, 1366, 1439, 1440, 1535, 1536, 1679, 1680, 1879, 1880, 1999, 2000, 2048]) {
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
await p.keyboard.press("Escape"); await p.evaluate(() => resetAll()); await wait(p);

console.log("\n== laptops: Wishlist and Publisher share More ==");
await p.setViewportSize({ width: 1440, height: 1000 }); await wait(p);
await press(p, "more"); await wait(p);
check(await p.evaluate(() => ["#steamid", "#co"].every(s => document.querySelector(s).offsetWidth)), "both boxes are in it");
await p.fill("#co", "xyz"); await wait(p);
check((await button(p, "more")).text === "“xyz”" && (await button(p, "more")).on, "More names the publisher");
await p.click('.fbg[data-fm="more"] > .fb-x'); await wait(p);
check(await p.evaluate(() => state.co === ""), "...and clears it");
await p.keyboard.press("Escape");

console.log("\n== All filters: everything at once, over the list ==");
for (const w of [1280, 1440, 2048]) {
  await p.setViewportSize({ width: w, height: 1000 }); await wait(p, 150);
  const at = () => p.evaluate(() => { const r = s => { const b = document.querySelector(s).getBoundingClientRect(); return [b.left, b.top, b.width, b.height].map(Math.round).join(); }; return [r("#topbar"), r("#viewSwitch"), r(".tablecard"), r('.fbg[data-fm="display"]')]; });
  const before = await at();
  await press(p, "all"); await wait(p);
  same(await at(), before, `${w}px: the bar, View, Display and the list stay exactly where they were`);
  const r = await p.evaluate(() => { const e = document.querySelector("#barFilters"), b = e.getBoundingClientRect(), bar = document.querySelector("#topbar").getBoundingClientRect(), f = document.querySelector(".fm-foot").getBoundingClientRect();
    const list = [...e.querySelectorAll("button, input")].filter(x => !x.closest(".section-head, #dispGrp, .tag-mini, .taggroup") && x.id !== "clear" && getComputedStyle(x).display !== "none" && !["wishOnly", "wishClear", "steamidClear", "coClear", "tagSearchClear"].includes(x.id));
    return { missing: list.filter(x => !x.offsetWidth).map(x => x.id || x.textContent), out: list.filter(x => { const q = x.getBoundingClientRect(); return q.left < b.left || q.right > b.right; }).map(x => x.id || x.textContent),
      under: b.top >= bar.bottom, screen: b.bottom <= innerHeight && b.right <= innerWidth, foot: f.bottom <= innerHeight && f.height > 0, wide: b.width }; });
  none([...r.missing, ...r.out], `${w}px: every filter is in it, and fits`);
  check(r.under && r.screen && r.foot && r.wide >= 1000, `${w}px: under the bar, on screen, its last line always in view (${Math.round(r.wide)}px wide)`);
  await p.keyboard.press("Escape");
}
await press(p, "all");
await p.click('#barFilters [data-minscore="80"]'); await wait(p);
check(await isOpen(p) && await p.evaluate(() => document.querySelector("#allDone").textContent === `Show ${state._totalFiltered} games`), "it stays open and says how many games there are to see");
await p.click("#allDone"); await wait(p);
check(!await isOpen(p), "...and that button closes it");
await press(p, "all"); await press(p, "price"); await wait(p);
check(await p.evaluate(() => !document.querySelector("#barFilters").classList.contains("fm-all") && !document.querySelector("#qmin").closest(".ctl-row").querySelector('[data-m="length"]').offsetWidth), "another button swaps it for that one menu");
await p.keyboard.press("Escape");
await p.close();

console.log("\n== under 1280px: the panel, as before ==");
const n = await open(1100);
await n.click("#collapseBtn"); await wait(n);
check(await n.evaluate(() => !document.querySelector("#filterRow").offsetWidth && ["steamid", "minprice", "qmin"].every(i => document.getElementById(i).offsetWidth) && !document.querySelector(".fm-foot").offsetWidth && !!document.querySelector("#resultBar #viewSwitch")), "Show filters opens every section, and View sits over the list");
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
