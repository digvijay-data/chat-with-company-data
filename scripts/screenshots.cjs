// Capture README screenshots from a running stack (web on :3000, API on :8000).
// Usage: node scripts/screenshots.cjs [outDir]   (needs the playwright package)
const { chromium } = require("playwright");
const fs = require("node:fs");

const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const OUT = process.argv[2] ?? "docs/screenshots";
fs.mkdirSync(OUT, { recursive: true });

(async () => {
const browser = await chromium.launch();

async function session(username) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await page.waitForTimeout(400);
  await page.fill('input[placeholder="Username"]', username);
  await page.fill('input[placeholder="Password"]', "demo1234");
  await page.click('button:has-text("Sign in")');
  await page.waitForURL(`${BASE}/`);
  await page.waitForSelector("text=What you can access");
  return { ctx, page };
}

async function ask(page, q, { tab } = {}) {
  await page.fill("textarea", q);
  await page.keyboard.press("Enter");
  await page.waitForFunction((n) => document.querySelectorAll(".rounded-2xl.bg-white.p-5").length >= n, 1);
  await page.waitForSelector("text=How I answered");
  await page.waitForTimeout(700);
  if (tab) {
    await page.locator(`button:has-text("${tab}")`).last().click();
    await page.waitForTimeout(500);
  }
}

async function shot(page, name) {
  await page.mouse.move(5, 895);
  await page.waitForTimeout(200);
  await page.screenshot({ path: `${OUT}/${name}.png` });
  console.log("saved", name);
}

// 1. login
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  await page.goto(`${BASE}/login`);
  await page.waitForTimeout(500);
  await shot(page, "01_login");
  await ctx.close();
}

// 2. executive: docs + data in one answer
{
  const { ctx, page } = await session("vikram");
  await shot(page, "02_home_executive");
  await ask(page, "Why did West revenue drop in Q3 2025? Show West revenue by month in 2025");
  await page.locator("button:has-text('Order volumes')").first().click().catch(() => {});
  await shot(page, "03_docs_and_data");
  await ctx.close();
}

// 3. finance: receivables chart + SQL
{
  const { ctx, page } = await session("neha");
  await ask(page, "Which customers have the most overdue invoices?");
  await shot(page, "04_text_to_sql_chart");
  await page.locator('button:has-text("SQL")').last().click();
  await page.locator("summary:has-text('Executed after')").click();
  await page.waitForTimeout(300);
  await shot(page, "05_sql_view");
  await ctx.close();
}

// 4. sales rep: row-level security + column denial
{
  const { ctx, page } = await session("arjun");
  await ask(page, "Top 5 customers by revenue in 2025");
  await ask(page, "Gross margin by category");
  await shot(page, "06_row_level_security");
  await ctx.close();
}

// 5. employee: RAG answer with citations, then blocked question
{
  const { ctx, page } = await session("meera");
  await ask(page, "What is the hotel limit for managers in Mumbai?");
  await page.locator("button:has-text('Travel and Expense Policy')").first().click();
  await ask(page, "What is Project Saffron?");
  await shot(page, "07_rag_citations");
  await ctx.close();
}

// 6. admin: audit log + policy matrix
{
  const { ctx, page } = await session("asha");
  await page.goto(`${BASE}/admin`);
  await page.waitForSelector("text=Access policy");
  await page.waitForTimeout(500);
  await shot(page, "08_audit_log");
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  await page.waitForTimeout(300);
  await shot(page, "09_policy_matrix");
  await ctx.close();
}

await browser.close();
})();
