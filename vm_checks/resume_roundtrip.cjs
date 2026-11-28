"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require(path.join(process.cwd(), "frontend_checks/node_modules/playwright"));
const base = new URL(process.env.VM_BASE_URL).origin;
assert.equal(new URL(base).hostname, "127.0.0.1");
const nested = process.env.VM_APP_DIR === "flask-test-main/flask-test";
const password = "VmFixturePassword42!"; // Disposable fixture only.
const report = { passed: false, app_directory: process.env.VM_APP_DIR, page_errors: [] };
let browser, page;

async function resume() {
  await page.goto(base + "/");
  const selector = page.locator("#category_select2");
  const ids = await selector.locator("option").evaluateAll(elements =>
    elements.filter(element => !element.disabled && element.value).map(element => element.value));
  assert.ok(ids.length);
  await selector.selectOption(ids.at(-1));
  await page.locator("#resume-btn").click();
  if (nested) {
    await page.locator("#password").fill(password);
    await page.locator("#password-section button[type=submit]").click();
  }
  await page.waitForURL(url => url.pathname === "/scan");
  await page.getByRole("link", { name: /Continue to questions/ }).click();
  await page.waitForURL(url => url.pathname === "/section/0");
  return ids.at(-1);
}

async function run() {
  browser = await chromium.launch({ headless: true });
  page = await browser.newPage();
  page.setDefaultTimeout(8000);
  page.on("pageerror", error => report.page_errors.push(String(error)));
  report.original_save = await resume();
  assert.equal(await page.locator('input[name="101"][value="-2"]').isChecked(), true);
  await page.locator('input[name="101"][value="2"]').check();
  await page.getByRole("button", { name: "Save and exit" }).click();
  if (nested) {
    await page.locator("#pw-dialog").waitFor({ state: "visible" });
    await page.locator("#pw").fill(password);
    await page.locator("#pw-confirm").fill(password);
    await page.locator("#save-pw-btn").click();
  }
  await page.getByRole("heading", { name: "You can take it from here." }).waitFor();
  report.updated_save = await resume();
  assert.equal(await page.locator('input[name="101"][value="2"]').isChecked(), true);
  assert.equal(report.page_errors.length, 0);
  report.restored_changed_answer = "2";
  report.passed = true;
  console.log("PASS Changed answer persists through save and a second resume");
}

run().catch(error => {
  report.error = String(error.stack || error);
  console.error(report.error);
}).finally(async () => {
  if (browser) await browser.close();
  fs.writeFileSync(path.join(process.env.VM_EVIDENCE_DIR, "resume-roundtrip.json"), JSON.stringify(report, null, 2) + "\n");
  process.exitCode = report.passed ? 0 : 1;
});
