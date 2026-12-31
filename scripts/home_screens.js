// Takes the homepage's three screens (web/screens/) from the public sample pages, so they always show the real product.
// Run it again when the sample plan, the planting map or the before/after slider changes:
//   cd web && python3 -m http.server 8123 &
//   NODE_PATH=<folder with playwright> node scripts/home_screens.js
const { chromium } = require("playwright");
const path = require("path");
const OUT = path.join(__dirname, "../web/screens"), SITE = process.env.SITE || "http://localhost:8123";

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 460, height: 900 }, deviceScaleFactor: 1.8 });
  // Every picture is 4:3 and starts at the element's own corner.
  async function shot(name, url, sel, pad, above) {
    const page = await context.newPage();
    await page.goto(SITE + url);
    // The chat button and the picture's corner labels would be cut off at the edge.
    await page.addStyleTag({ content: ".compare-facts, .sticky-cta, [class^='yvc'] { display: none !important; }" });
    await page.waitForTimeout(1500);
    const box = await page.evaluate((s) => { const r = document.querySelector(s).getBoundingClientRect(); return { x: r.left + scrollX, y: r.top + scrollY, w: r.width }; }, sel);
    const w = box.w + 2 * pad;
    await page.screenshot({ path: path.join(OUT, name + ".jpg"), type: "jpeg", quality: 82, fullPage: true, clip: { x: box.x - pad, y: box.y - (above || pad), width: w, height: w * 0.75 } });
    await page.close();
  }
  await shot("see-it", "/", ".compare", 0);
  await shot("price-it", "/plan.html#sample", "#pl-range", 14, 44);
  await shot("plant-it", "/plan.html#sample", ".pm-sheet .pm-time svg", 0);
  await browser.close();
})();
