// Record the README demo: frames from a scripted session, then ffmpeg -> docs/screenshots/demo.gif
// Usage: node scripts/demo_gif.cjs && see the ffmpeg command printed at the end
const { chromium } = require("playwright");
const fs = require("node:fs");

const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const DIR = process.argv[2] ?? "/tmp/demo_frames";
fs.rmSync(DIR, { recursive: true, force: true });
fs.mkdirSync(DIR, { recursive: true });
let n = 0;

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const frame = async (repeat = 1) => {
    const buf = await page.screenshot({ type: "jpeg", quality: 85 });
    for (let i = 0; i < repeat; i++) fs.writeFileSync(`${DIR}/f${String(n++).padStart(4, "0")}.jpg`, buf);
  };
  const ask = async (q) => {
    await page.click("textarea");
    for (let i = 0; i < q.length; i += 3) {
      await page.fill("textarea", q.slice(0, i + 3));
      await frame();
    }
    await frame(4);
    const before = await page.locator("text=How I answered").count();
    await page.keyboard.press("Enter");
    await frame(3);
    await page.waitForFunction((b) => document.querySelectorAll("button").length && [...document.querySelectorAll("button")].filter((x) => x.textContent.includes("How I answered")).length > b, before);
    await page.waitForTimeout(600);
    await page.mouse.move(5, 795);
    await frame(22);
  };

  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await frame(14);
  await page.click("text=Arjun Patel");
  await page.waitForSelector("text=What you can access");
  await page.waitForTimeout(500);
  await frame(14);
  await ask("Top 5 customers by revenue in 2025");
  await page.locator('button:has-text("SQL")').last().click();
  await page.waitForTimeout(300);
  await frame(18);
  await ask("Average salary by department");
  await ask("What credit terms do retail chains get?");
  await browser.close();
  console.log(`${n} frames in ${DIR}`);
})();
