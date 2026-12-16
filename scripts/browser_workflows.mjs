import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { basename, resolve } from "node:path";

const workbookPaths = ["balance-sheet", "profit-loss", "cash-flow"].map(name =>
  resolve("references/sample_imports/tcs-" + name + ".xlsx"));
const visible = locator => locator.waitFor({ state: "visible", timeout: 25000 });
const briefGeneration = /\/ai-brief(?:\/regenerate)?$/;

function syntheticPdf(width = 72, text = "Synthetic operating cash flow 225.60", height = 72) {
  let body = "%PDF-1.4\n";
  const rows = text.split("\n").map(line => "(" + line.replace(/[()\\]/g, "\\$&") + ") Tj T*");
  const stream = `BT /F1 9 Tf 10 TL 5 ${height - 7} Td ${rows.join("\n")} ET\n`;
  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${width} ${height}] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", `<< /Length ${stream.length} >>\nstream\n${stream}endstream`];
  const offsets = [];
  for (const [index, object] of objects.entries()) {
    offsets.push(body.length);
    body += `${index + 1} 0 obj\n${object}\nendobj\n`;
  }
  const crossReference = body.length;
  body += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n` + offsets.map(offset => `${String(offset).padStart(10, "0")} 00000 n \n`).join("");
  return Buffer.from(body + `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${crossReference}\n%%EOF\n`);
}

export async function browserWorkflows(browser, { api, ui, receipts, restartBackend, semantic }) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  const page = await context.newPage();
  page.setDefaultTimeout(18000);
  const failures = [];
  const pendingErrors = [];
  let previewCount = 0, savedCount = 0, briefCount = 0;
  let expectsBriefFailure = false;
  let expectsExpiredPdfStage = false;
  page.on("pageerror", error => failures.push(error.message));
  page.on("console", message => {
    if (["warning", "error"].includes(message.type())) pendingErrors.push([message.text(), message.location().url]);
  });
  page.on("requestfailed", request => {
    const error = request.failure()?.errorText;
    if (!error?.includes("ERR_ABORTED")) failures.push(error + " " + new URL(request.url()).pathname);
  });
  page.on("response", response => {
    const path = new URL(response.url()).pathname;
    if (path === "/api/import/workbooks/preview" && response.ok()) previewCount++;
    if (path === "/api/import/workbooks/confirm" && response.status() === 201) savedCount++;
    if (path.endsWith("/ai-brief")) briefCount++;
    if (response.status() >= 400 && !(path === "/api/import/workbooks/confirm" && response.status() === 400) &&
        !(path.endsWith("/documents/stage") && response.status() === 422) &&
        !(expectsExpiredPdfStage && path.endsWith("/documents/register") && response.status() === 410) &&
        !(expectsBriefFailure && briefGeneration.test(path) && response.status() === 502)) {
      failures.push(response.status() + " " + path);
    }
  });
  const button = name => page.getByRole("button", { name, exact: true });
  const heading = name => page.getByRole("heading", { name, exact: true });
  const inspect = name => button("Inspect " + name);
  const select = (label, value) => page.getByLabel(label, { exact: true }).selectOption(value);
  const evidence = page.getByRole("region", { name: "Company evidence" });
  const dialog = page.getByRole("dialog");
  const field = label => dialog.getByLabel(label, { exact: true });
  async function restartAndOpen() {
    await page.goto("about:blank");
    await restartBackend();
    await page.goto(ui);
  }
  async function chooseFiles(picker, name, files) {
    const control = picker.getByRole("button", { name, exact: true });
    await visible(control);
    await control.click({ trial: true });
    await control.focus();
    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Tab");
    assert.ok(await control.evaluate(node => document.activeElement === node));
    assert.equal(await control.evaluate(node => getComputedStyle(node).outlineStyle), "solid");
    const chooser = page.waitForEvent("filechooser");
    await control.press("Enter");
    await (await chooser).setFiles(files);
  }
  async function captureView(name, target) {
    for (const [width, height] of [[1440, 900], [1366, 768], [390, 844]]) {
      await page.setViewportSize({ width, height });
      await target.scrollIntoViewIfNeeded();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `Overflow in ${name} at ${width}px`);
      if (receipts) await page.screenshot({ path: resolve(receipts, `${name}-${width}.png`) });
    }
    await page.setViewportSize({ width: 1440, height: 900 });
  }

  async function download(locator, extension) {
    const next = page.waitForEvent("download");
    await locator.click();
    const file = await next;
    assert.ok(file.suggestedFilename().endsWith(extension));
    assert.equal(await file.failure(), null);
    const path = await file.path();
    const bytes = readFileSync(path);
    assert.ok(bytes.length > 100);
    if (extension === ".xlsx") assert.equal(bytes.subarray(0, 2).toString(), "PK");
    return bytes;
  }

  try {
    await page.goto(ui);
    assert.equal((await context.request.get(ui + "/favicon.ico")).status(), 200);
    await visible(heading("Company screener"));
    await visible(page.locator(".screen-table tbody tr").first());
    await captureView("financial-dashboard", heading("Company screener"));
    const first = await page.locator(".screen-table tbody tr").first().getByRole("rowheader").innerText();
    await button("Review score").click();
    assert.equal(await page.getByRole("columnheader", { name: "Review score" }).getAttribute("aria-sort"), "ascending");
    assert.notEqual(await page.locator(".screen-table tbody tr").first().getByRole("rowheader").innerText(), first);
    await page.getByRole("searchbox").fill("no-match-qa");
    await visible(page.getByText("No companies match these filters."));
    await page.getByRole("searchbox").fill("");
    await select("Company universe", "IPO");
    await visible(page.locator(".screen-table tbody").getByText("IPO candidate", { exact: true }).first());
    assert.equal(await page.locator(".screen-table tbody").getByText("Listed", { exact: true }).count(), 0);
    await select("Company universe", "");
    await select("Review priority", "High");
    await visible(page.locator(".screen-table tbody").getByText("High", { exact: true }).first());
    await select("Review priority", "");
    await button("My cases").click();
    await visible(page.getByText("No saved cases in this universe. Add financials to begin."));
    console.log("PASS dashboard, datasets, search, universe and priority filters, score sorting");

    await button("Add financials").click();
    await button("Original workbooks").click();
    await captureView("financial-upload", dialog.getByRole("region", { name: "Original financial workbooks" }));
    let injectInvalid = false;
    await page.route("**/api/import/workbooks/confirm?*", async route => {
      if (!injectInvalid) return route.continue();
      injectInvalid = false;
      await route.continue({ postData: JSON.stringify({ ...route.request().postDataJSON(), upload_id: "invalid-qa-id" }) });
    });
    const workbookPicker = dialog.getByRole("region", { name: "Original financial workbooks" });
    await chooseFiles(workbookPicker, "Choose Files", workbookPaths.slice(0, 2));
    await visible(dialog.getByText(/statement blocks detected/));
    assert.equal(await dialog.getByRole("list", { name: "Selected workbooks" }).getByRole("listitem").count(), 2);
    await button("Remove " + basename(workbookPaths[1])).click();
    await visible(dialog.getByText(/statement blocks detected/));
    assert.equal(await dialog.getByRole("list", { name: "Selected workbooks" }).getByRole("listitem").count(), 1);
    await dialog.getByRole("region", { name: "Original financial workbooks" }).evaluate((element, files) => {
      const transfer = new DataTransfer();
      for (const { name, bytes } of files) transfer.items.add(new File([Uint8Array.from(atob(bytes), ch => ch.charCodeAt(0))],
        name, { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
      for (const name of ["dragenter", "dragover", "drop"]) element.dispatchEvent(new DragEvent(name, { dataTransfer: transfer, bubbles: true, cancelable: true }));
    }, workbookPaths.slice(1).map(path => ({ name: basename(path), bytes: readFileSync(path).toString("base64") })));
    await visible(dialog.getByText(/6 statement blocks detected/));
    assert.equal(await dialog.getByRole("list", { name: "Selected workbooks" }).getByRole("listitem").count(), 3);
    await field("Company name").fill("Validation TCS");
    await field("Symbol").fill("TCS-QA");
    const balance = dialog.locator("details.workbook-block").filter({ hasText: "Balance sheet · Standalone" });
    await balance.locator("summary").click();
    const optional = balance.locator(".mapping-list label").filter({ hasText: /^Reported EBIT/ }).locator("select");
    const original = await optional.inputValue();
    await optional.selectOption({ label: await optional.locator("option").nth(1).textContent() });
    assert.notEqual(await optional.inputValue(), original);
    await optional.selectOption(original);
    const confirm = () => dialog.getByRole("checkbox", { name: /I confirm the selected blocks/ }).check();
    await confirm();
    injectInvalid = true;
    await button("Save mapped history").click();
    await visible(dialog.getByRole("alert").filter({ hasText: /upload ID is invalid/i }));
    await button("Preview selected files again").click();
    await visible(dialog.getByText(/6 statement blocks detected/));
    await confirm();
    const confirmation = page.waitForRequest(request => request.url().includes("/workbooks/confirm"));
    await button("Save mapped history").click();
    const request = await confirmation;
    assert.match(request.headers()["content-type"], /^application\/json/);
    assert.deepEqual(Object.keys(request.postDataJSON()).sort(), ["mapping", "upload_id"]);
    await visible(evidence.getByText(/Financial history saved from 3 workbooks/));
    await visible(evidence.getByRole("heading", { name: "Validation TCS" }));
    assert.equal(previewCount, 4);
    assert.equal(savedCount, 1);
    console.log("PASS multiple workbook selection, removal, drag-and-drop, mapping review, invalid ID recovery and staged save");

    const reportingSeries = evidence.getByRole("combobox", { name: "Reporting series", exact: true });
    assert.equal(await reportingSeries.inputValue(), "Consolidated:INR");
    assert.match(await evidence.locator(".case-score").innerText(), /-2[.]342/);
    await select("Reporting series", "Standalone:INR");
    await visible(evidence.getByRole("heading", { name: "Eight Beneish components" }));
    assert.equal(await reportingSeries.inputValue(), "Standalone:INR");
    await button("3Y").click();
    await visible(evidence.getByText(/3 reported years/));
    await button("Custom").click();
    await select("From fiscal year", "2024");
    await select("Through fiscal year", "2025");
    await visible(evidence.getByText(/2 reported years/));
    await select("Review fiscal year", "2024");
    await evidence.getByText("DSRI inputs and source mapping", { exact: true }).click();
    await visible(evidence.getByText(/tcs-balance-sheet[.]xlsx/, { exact: false }).first());
    await button("Mapping diagnostics").click();
    await visible(heading("Financial data completeness"));
    await page.getByLabel("Missing fields only").check();
    await visible(evidence.getByText("Retained earnings", { exact: true }));
    await button("Benford & KS").click();
    await visible(heading("Automatic statement sample"));
    await visible(evidence.getByText(/population is descriptive only/));
    await page.getByLabel("Include selected year range").check();
    await visible(evidence.getByText(/Standalone · INR · 2024, 2025/));
    await button("All").click();
    console.log("PASS reporting series, presets and custom range, Beneish evidence, completeness and descriptive statement digits");

    await button("Altman distress").click();
    await button("Edit model inputs").click();
    await field("Confirmed issuer type").selectOption("nonfinancial_nonmanufacturing");
    await field("Altman model").selectOption("nonmanufacturing");
    await field("Period to edit").selectOption({ label: "FY 2026 · Standalone · INR" });
    await field("Net operating revenue").fill("999999");
    await dialog.getByRole("checkbox", { name: /Apply conflicting amounts/ }).check();
    await button("Save and analyze").click();
    await dialog.waitFor({ state: "hidden" });
    await visible(evidence.getByRole("heading", { name: "Validation TCS" }));
    await button("Altman distress").click();
    await visible(evidence.getByText(/Altman Z″ · nonfinancial non-manufacturing/));
    await visible(evidence.getByText(/Missing: Retained earnings/));
    await button("Revision history").click();
    await select("Audit reporting series", "Standalone:INR");
    await select("Audit fiscal year", "2026");
    await visible(evidence.getByText(/Revision #/));
    await evidence.getByText(/Revision #/).click();
    await visible(evidence.getByRole("columnheader", { name: "Percentage change" }));
    await visible(evidence.getByText("Modified", { exact: true }));
    assert.match((await download(evidence.getByRole("link", { name: "Download page CSV" }), ".csv")).toString(), /999999/);
    await download(evidence.getByRole("link", { name: "Range CSV" }), ".csv");
    await download(evidence.getByRole("link", { name: "Range Excel" }), ".xlsx");
    console.log("PASS Altman configuration/insufficient inputs, accepted revision, audit provenance and three downloads");

    await button("AI Financial Analyst").click();
    await visible(evidence.getByText("Offline mock ready."));
    await visible(evidence.getByText(/Estimated input .* Completion allowance/));
    assert.equal(briefCount, 0);
    await button("Generate AI Analysis").click();
    await visible(evidence.getByRole("heading", { name: "Executive summary" }));
    await visible(evidence.getByText(/application verifies their numerical claims/));
    await visible(evidence.getByText(/Document-level evidence has yet to be investigated/));
    await evidence.getByText(/Inspect evidence.*FY\d+/).first().click();
    await visible(evidence.locator("details[open] li strong").first());
    await visible(evidence.getByText(/AI selections .* available candidates/));
    assert.equal(briefCount, 1);
    console.log("PASS offline AI panel, explicit generation, scoped evidence and citations");

    const reportHistory = evidence.locator("details").filter({ has: page.getByText("Saved report history", { exact: true }) });
    await visible(evidence.getByText("Newly generated and saved", { exact: true }));
    const firstReport = reportHistory.locator("li").filter({ hasText: "Version 1" });
    await visible(firstReport.getByText("Latest saved version", { exact: true }));
    await firstReport.getByRole("button", { name: "Open version", exact: true }).click();
    await visible(evidence.getByText("Reopened saved report", { exact: true }));
    assert.equal(briefCount, 1);
    expectsBriefFailure = true;
    await page.route("**/ai-brief/regenerate", route => route.fulfill({
      status: 502, headers: { "access-control-allow-origin": new URL(ui).origin },
      json: { code: "invalid_brief", detail: "Regeneration failed validation.", diagnostic: {
        kind: "invalid_selection", stage: "candidate_selection", usage: { prompt_tokens: 100, completion_tokens: 20, total_tokens: 120 },
      } },
    }), { times: 1 });
    await button("Regenerate AI report").click();
    await visible(evidence.getByRole("alert").filter({ hasText: "Regeneration failed validation." }));
    await visible(evidence.getByText("Reopened saved report", { exact: true }));
    await visible(evidence.getByText(/Actual usage .* 120 total tokens/));
    assert.equal(await reportHistory.locator("li").count(), 1);
    expectsBriefFailure = false;
    const regenerated = page.waitForResponse(response => new URL(response.url()).pathname.endsWith("/ai-brief/regenerate"));
    await button("Regenerate AI report").click();
    assert.ok((await regenerated).ok());
    const secondReport = reportHistory.locator("li").filter({ hasText: "Version 2" });
    await visible(secondReport.getByText("Latest saved version", { exact: true }));
    await secondReport.getByRole("button", { name: "Delete saved content", exact: true }).click();
    await secondReport.getByRole("button", { name: "Confirm deletion", exact: true }).click();
    await visible(secondReport.getByText("Saved report content deleted.", { exact: true }));
    await visible(secondReport.getByText("withheld", { exact: true }));
    await firstReport.getByRole("button", { name: "Open version", exact: true }).click();
    await visible(evidence.getByText("Reopened saved report", { exact: true }));
    assert.equal(briefCount, 1);
    console.log("PASS saved report history, reopening without generation, failed and successful regeneration, local deletion");

    expectsBriefFailure = true;
    await page.route("**/ai-brief", route => route.fulfill({
      status: 502, headers: { "access-control-allow-origin": new URL(ui).origin },
      json: { code: "invalid_brief", detail: "The brief failed citation validation.", diagnostic: {
        kind: "invalid_citation", finish_reason: "stop", citation: { section: "key_concerns", finding_number: 1,
          rule: "missing_concern_anchor", invalid_ids: ["FY2026.CFO_LTB"], expected_ids: ["FY2025.CFO"],
          cited_categories: { "FY2026.CFO_LTB": "unavailable" }, required_support: "Cite a qualifying concern." },
      } },
    }), { times: 1 });
    await button("Generate AI Analysis").click();
    await evidence.getByText("Citation validation details", { exact: true }).click();
    await visible(evidence.getByText(/key concerns .* missing concern anchor/));
    await visible(evidence.getByText(/FY2026\.CFO_LTB .* unavailable/));
    await visible(evidence.getByText("FY2025.CFO", { exact: true }));
    assert.equal(briefCount, 2);
    console.log("PASS citation failure details and no automatic resubmission");

    await page.route("**/ai-brief", route => route.fulfill({
      status: 502, headers: { "access-control-allow-origin": new URL(ui).origin },
      json: { code: "invalid_brief", detail: "The brief failed financial claim validation.", diagnostic: {
        kind: "semantic_mismatch", finish_reason: "stop", semantic: { section: "historical_trends", finding_number: 1,
          rule: "trend_mismatch", evidence_ids: ["FY2025.CFO", "FY2026.CFO"],
          required_support: "The deterministic direction is down." },
      } },
    }), { times: 1 });
    await button("Generate AI Analysis").click();
    await evidence.getByText("Financial claim validation details", { exact: true }).click();
    await visible(evidence.getByText(/historical trends .* trend mismatch/));
    await visible(evidence.getByText("The deterministic direction is down.", { exact: true }));
    assert.equal(briefCount, 3);
    console.log("PASS financial claim diagnostics and no automatic resubmission");

    await page.route("**/ai-brief", route => route.fulfill({
      status: 502, headers: { "access-control-allow-origin": new URL(ui).origin },
      json: { code: "provider_generation_failed", detail: "Groq reported a structured-output generation failure.", diagnostic: {
        kind: "provider_generation_failed", stage: "provider_http", upstream_status: 400, provider_error: { code: "json_validate_failed",
          error_type: "invalid_request_error", parameter: "response_format", message: "Groq reported a structured-output generation failure." },
      } },
    }), { times: 1 });
    await button("Generate AI Analysis").click();
    await evidence.getByText("Provider rejection details", { exact: true }).click();
    await visible(evidence.getByText("json_validate_failed", { exact: true }));
    await visible(evidence.getByText("response_format", { exact: true }));
    await visible(evidence.getByText(/Groq HTTP status .* 400/));
    await visible(evidence.getByText(/Failure stage .* Provider HTTP/));
    assert.equal(briefCount, 4);
    console.log("PASS sanitized provider rejection details and no automatic resubmission");

    await page.route("**/ai-brief", route => route.fulfill({
      status: 502, headers: { "access-control-allow-origin": new URL(ui).origin },
      json: { code: "invalid_brief", detail: "Groq returned an invalid structured brief.", diagnostic: {
        kind: "invalid_structure", stage: "wire_schema", rule: "missing_required_field",
        field_path: "$.selected_ids", finish_reason: "stop",
        usage: { prompt_tokens: 3600, completion_tokens: 224, reasoning_tokens: 19, total_tokens: 3824 },
        quota: { remaining_tokens: 3953, limit_tokens: 8000 },
      } },
    }), { times: 1 });
    await button("Generate AI Analysis").click();
    await visible(evidence.getByRole("alert").filter({ hasText: "Groq returned an invalid structured brief." }));
    await visible(evidence.getByText(/Failure stage .* Brief structure .* missing required field/));
    await visible(evidence.getByText("$.selected_ids", { exact: true }));
    await visible(evidence.getByText(/Provider finish reason .* stop/));
    await visible(evidence.getByText(/Actual usage .* reasoning/));
    await visible(evidence.getByText(/Groq quota headers .* tokens remaining/));
    await visible(button("Generate AI Analysis"));
    assert.equal(await evidence.getByRole("heading", { name: "Executive summary" }).count(), 0);
    assert.equal(briefCount, 5);
    console.log("PASS structured brief stage, safe field path, usage and quota, and no automatic resubmission");

    await page.route("**/ai-brief", route => route.fulfill({
      status: 502, headers: { "access-control-allow-origin": new URL(ui).origin },
      json: { code: "invalid_brief", detail: "Hosted findings were withheld.", diagnostic: {
        kind: "invalid_selection", stage: "candidate_selection", rule: "unknown_candidate_id",
        field_path: "$.selected_ids[1]", response_mode: "json_object", withheld_candidates: 2,
      } },
    }), { times: 1 });
    await button("Generate AI Analysis").click();
    await visible(evidence.getByText(/Failure stage .* Candidate selection .* unknown candidate id/));
    await visible(evidence.getByText("Hosted selections withheld · 2", { exact: true }));
    await visible(evidence.getByText("json_object", { exact: true }));
    await button("Show deterministic report").click();
    await visible(evidence.getByRole("heading", { name: "Deterministic financial report" }));
    await visible(evidence.getByRole("alert").filter({ hasText: "Hosted findings were withheld." }));
    assert.equal(await evidence.getByText(/AI-prioritized financial findings/).count(), 0);
    expectsBriefFailure = false;
    assert.equal(briefCount, 6);
    console.log("PASS candidate failure, manual deterministic report and no automatic mode switch");

    const sampleCase = await context.request.post(api + "/api/cases", { data: {
      company: "Synthetic Browser Ledger", symbol: "BROWSER-LEDGER", universe: "Listed",
      company_type: "nonfinancial_nonmanufacturing", altman_variant: "nonmanufacturing",
      statements: [2025, 2026].map(fiscal_year => ({ fiscal_year, basis: "Standalone", currency: "INR", end_month: 3,
        source: "Synthetic browser validation", amounts: { revenue: fiscal_year === 2026 ? 1120 : 1000,
          receivables: fiscal_year === 2026 ? 125 : 100, profit: 30, operating_cash_flow: 40,
          long_term_debt: 0, short_term_debt: 0, retained_earnings: 100, current_assets: 400,
          current_liabilities: 100, total_assets: 1000, reported_ebit: 80, total_liabilities: 250, equity: 750 } }))
    } });
    assert.equal(sampleCase.status(), 201);
    await page.reload();
    await button("My cases").click();
    await visible(inspect("Validation TCS"));
    await visible(inspect("Synthetic Browser Ledger"));
    await inspect("Synthetic Browser Ledger").click();
    await visible(heading("Financial interpretation"));
    const comparison = evidence.getByRole("region", { name: "Receivables versus revenue growth" });
    await visible(comparison.getByText("13.00 pp", { exact: true }));
    await visible(comparison.getByText(/Check billing timing, credit terms, ageing and subsequent collections/));
    await comparison.getByText("Formula and source inputs", { exact: true }).click();
    await visible(comparison.getByText(/receivables-growth-gap-1/));
    await select("Trend metric", "receivables-comparison");
    await visible(evidence.locator(".trend-chart"));
    console.log("PASS descriptive receivables comparison, predecessor inputs and history chart");
    await visible(evidence.getByText(/potentially favourable/i).first());
    await visible(evidence.getByText(/Undefined — zero denominator/i).first());
    await button("Altman distress").click();
    await visible(evidence.getByText("Above distress cutoff", { exact: true }));
    await button("Benford & KS").click();
    await select("Digit population", "year");
    for (const year of [2025, 2026]) {
      await select("Review fiscal year", String(year));
      await button("Add sample").click();
      await field("Population name").fill("Synthetic ledger " + year);
      await field("Source reference").fill("Generated independent fixture");
      await dialog.getByText("Multi-year pooling metadata", { exact: true }).click();
      await field("Comparable population identifier").fill("validation-ledger");
      await field("Original amount unit").selectOption("units");
      await dialog.getByRole("checkbox", { name: /These annual records do not overlap/ }).check();
      await dialog.getByRole("checkbox", { name: /I reviewed this population/ }).check();
      const amounts = Array.from({ length: 60 }, (_, i) =>
        String((1.1 + (i * (year === 2025 ? 371 : 461) % 733) / 100) * 10 ** (i % 5))).join("\n");
      if (year === 2025) {
        const picker = dialog.getByRole("region", { name: "Amount CSV or Excel workbook" });
        const csv = { name: "synthetic-amounts.csv", mimeType: "text/csv", buffer: Buffer.from("amount\n" + amounts) };
        await chooseFiles(picker, "Choose File", csv);
        await picker.getByRole("button", { name: "Remove synthetic-amounts.csv" }).click();
        await visible(field("Paste one amount per line"));
        await chooseFiles(picker, "Choose File", csv);
      } else await field("Paste one amount per line").fill(amounts);
      await button("Run digit analysis").click();
      await dialog.waitFor({ state: "hidden" });
      await visible(evidence.getByText("Synthetic ledger " + year, { exact: true }));
    }
    await select("Digit population", "pool");
    await visible(evidence.getByText("validation-ledger · 2 fiscal years", { exact: true }));
    await evidence.getByText("Digit counts and test settings", { exact: true }).click();
    await visible(evidence.getByText(/Simulations 30,000/));
    await visible(evidence.getByText(/Coursework comparison/));
    console.log("PASS persistence after reload, zero borrowing context, complete synthetic Altman, annual/pooled inferential digits");

    await button("AI Financial Analyst").click();
    await select("AI evidence from fiscal year", "2026");
    await button("Generate AI Analysis").click();
    await visible(evidence.getByText("Newly generated and saved", { exact: true }));
    await visible(evidence.getByText(/net trade receivables growth rate was 13 pp above net operating revenue growth/));
    await button("Altman distress").click();
    await button("Edit model inputs").click();
    await field("Period to edit").selectOption({ label: "FY 2025 · Standalone · INR" });
    await field("Cash flow from operations").fill("28");
    await dialog.getByText("Exact fiscal dates", { exact: true }).click();
    await field("Fiscal period end").fill("2025-03-31");
    await field("Filing reference").fill("Reviewed synthetic FY2025 schedule, fiscal close heading");
    await dialog.getByText("Optional documented inputs", { exact: true }).click();
    await field("Total cash interest paid").fill("1200");
    await field("Total cash interest paid source unit").selectOption("lakhs");
    await field("Total cash interest paid source reference").fill("Synthetic financial note 8");
    await dialog.getByRole("checkbox", { name: /Apply the reviewed exact dates/ }).check();
    await button("Save and analyze").click();
    await dialog.waitFor({ state: "hidden" });
    await button("Source figures").click();
    await evidence.getByText("Documented inputs", { exact: true }).click();
    await visible(evidence.getByText("Synthetic financial note 8", { exact: true }));
    console.log("PASS optional source-backed interest input saved and displayed separately from calculation inputs");
    await button("AI Financial Analyst").click();
    await select("AI evidence from fiscal year", "2026");
    await visible(reportHistory.getByText("stale", { exact: true }));
    await reportHistory.getByRole("button", { name: "Open version", exact: true }).click();
    await visible(evidence.getByText("Reopened saved report", { exact: true }));
    await visible(evidence.getByText(/reflects the evidence available at generation/));
    assert.equal(briefCount, 7);
    console.log("PASS predecessor revision marks the prior report stale and reopening avoids regeneration");

    await button("Altman distress").click();
    await button("Edit model inputs").click();
    await field("Period to edit").selectOption({ label: "FY 2025 · Standalone · INR" });
    await dialog.getByText("Exact fiscal dates", { exact: true }).click();
    await field("Fiscal period end").fill("2025-03-30");
    await visible(dialog.getByText(/A changed fiscal interval replaces the saved period/));
    await button("Save and analyze").click();
    await visible(dialog.getByRole("alert").filter({ hasText: /Confirm the revised fiscal interval/ }));
    await dialog.getByRole("checkbox", { name: /Apply the reviewed fiscal interval/ }).check();
    const replacement = page.waitForResponse(response =>
      new URL(response.url()).pathname === "/api/cases" && response.request().method() === "POST");
    await button("Save and analyze").click();
    const revisedPeriod = (await (await replacement).json()).case.statements.find(item => item.fiscal_year === 2025);
    assert.equal(revisedPeriod.fiscal_end, "2025-03-30");
    assert.equal(revisedPeriod.amounts.revenue, 1000);
    assert.equal(revisedPeriod.documented_inputs.cash_interest_paid_total.raw, 1200);
    await dialog.waitFor({ state: "hidden" });
    await button("Financial ratios").click();
    await visible(comparison.getByText(/Restatement markers or source warnings differ/));
    console.log("PASS fiscal interval replacement requires review and preserves the complete confirmed set of inputs");

    await button("Documents").click();
    const documents = page.getByRole("region", { name: "Issuer documents" });
    const docField = (name, element = documents) => element.getByLabel(name, { exact: true });
    const docButton = name => documents.getByRole("button", { name, exact: true });
    await docField("Issuer legal name").fill("Synthetic QA Issuer Limited");
    await documents.getByRole("checkbox", { name: /I verified the legal entity/ }).check();
    await docButton("Confirm issuer").click();
    const pdfPicker = () => documents.getByRole("region", { name: /^(Original|Replacement) PDF$/ });
    await captureView("pdf-upload", pdfPicker());
    await chooseFiles(pdfPicker(), "Choose File", { name: "invalid.txt", mimeType: "text/plain", buffer: Buffer.from("Invalid type") });
    await visible(pdfPicker().getByRole("alert").filter({ hasText: /must be a non-empty PDF/ }));
    assert.equal(await docButton("Stage PDF").isEnabled(), false);
    await pdfPicker().evaluate(element => {
      const transfer = new DataTransfer();
      for (const filename of ["first.pdf", "second.pdf"]) transfer.items.add(new File(["fixture"], filename, { type: "application/pdf" }));
      element.dispatchEvent(new DragEvent("drop", { dataTransfer: transfer, bubbles: true, cancelable: true }));
    });
    await visible(pdfPicker().getByRole("alert").filter({ hasText: "Select one file at a time." }));
    assert.equal(await docButton("Stage PDF").isEnabled(), false);
    const longName = "synthetic-" + "long-source-filename".repeat(6) + ".pdf";
    await chooseFiles(pdfPicker(), "Choose File", { name: longName, mimeType: "application/pdf", buffer: Buffer.from("Synthetic, invalid PDF") });
    await visible(pdfPicker().getByText(longName, { exact: true }));
    await captureView("pdf-long-filename", pdfPicker());
    let completeStage;
    const heldStage = new Promise(resolve => { completeStage = resolve; });
    await page.route("**/documents/stage", async route => { await heldStage; await route.continue(); }, { times: 1 });
    try {
      await docButton("Stage PDF").click();
      await visible(documents.getByRole("status").filter({ hasText: /Uploading and checking PDF/ }));
      assert.equal(await pdfPicker().getByRole("button", { name: "Replace File" }).isEnabled(), false);
      assert.equal(await docButton("Stage PDF").isEnabled(), false);
    } finally { completeStage(); }
    await visible(documents.getByRole("alert").filter({ hasText: /PDF signature/ }));
    await pdfPicker().getByRole("button", { name: "Remove " + longName }).click();
    assert.equal(await docButton("Stage PDF").isEnabled(), false);

    const stageOriginal = async buffer => {
      await chooseFiles(pdfPicker(), "Choose File", { name: "synthetic-original.pdf", mimeType: "application/pdf", buffer });
      await docButton("Stage PDF").click();
      await visible(documents.getByText("Staged", { exact: true }));
    };
    const confirmPdf = async (receipt, date) => {
      const form = documents.locator("form").filter({ has: button("Register PDF") });
      await form.getByText("Historical chronology (optional)", { exact: true }).click();
      await docField("Publication channel", form).selectOption("exchange");
      assert.equal(await docField("Source receipt", form).getAttribute("required"), "");
      await form.getByRole("checkbox", { name: /I verified availability/ }).check();
      for (const label of ["Source reference", "First public availability", "Operative date"]) {
        assert.equal(await docField(label, form).getAttribute("required"), "");
      }
      await docField("Source receipt", form).fill(receipt);
      await docField("Source reference", form).fill("Synthetic exchange release");
      for (const label of ["Publication date", "First public availability", "Operative date"]) await docField(label, form).fill(date);
      await form.getByRole("checkbox", { name: /I reviewed the issuer/ }).check();
      await docButton("Register PDF").click();
    };
    const documentBytes = syntheticPdf();
    await stageOriginal(documentBytes);
    assert.equal(await docField("Publication channel").isVisible(), false);
    expectsExpiredPdfStage = true;
    await page.route("**/documents/register", route => route.fulfill({
      status: 410, headers: { "access-control-allow-origin": ui }, json: { code: "document_stage_expired", detail: "Synthetic expiry" },
    }), { times: 1 });
    await docField("Filing series label").fill("Synthetic expired stage");
    await documents.getByRole("checkbox", { name: /I reviewed the issuer/ }).check();
    await docButton("Register PDF").click();
    await visible(documents.getByRole("alert").filter({ hasText: /Stage the selected file again/ }));
    assert.equal(await docButton("Stage PDF").isEnabled(), true);
    await docButton("Stage PDF").click();
    await visible(documents.getByText("Staged", { exact: true }));
    await docField("Filing series label").fill("Synthetic FY2024 filing");
    await docField("Fiscal end").fill("2024-03-31");
    await confirmPdf("original-receipt", "2024-07-01");
    await visible(documents.getByText("Registered Synthetic FY2024 filing, version 1."));
    assert.deepEqual(await download(documents.getByRole("link", { name: "Download original" }), ".pdf"), documentBytes);
    await stageOriginal(documentBytes);
    await visible(documents.getByText(/Exact bytes already registered/));
    await docButton("Discard stage").click();
    await docButton("Register new version").click();
    await visible(documents.getByRole("region", { name: "Replacement PDF" }));
    const plainText = "Synthetic operating cash flow 225.60 <b data-pdf-probe>untrusted content</b>";
    await stageOriginal(syntheticPdf(90, "Balance sheet\nParticulars\n" + plainText));
    await confirmPdf("amended-receipt", "2024-09-01");
    await visible(documents.getByText("Registered Synthetic FY2024 filing, version 2."));
    console.log("PASS shared PDF picker, selection errors, wrapping, processing locks, replacement and conditional historical fields");
    await docButton("Extract native text").click();
    await visible(documents.getByText(/Completed · review required · 1 of 1 pages recorded/));
    await docButton("Inspect page").click();
    await visible(documents.locator("pre").filter({hasText:plainText}));
    assert.equal(await documents.locator("[data-pdf-probe]").count(), 0);
    await documents.getByRole("checkbox", { name: "I reviewed coverage and page limitations" }).check();
    await docButton("Activate generation").click();
    await visible(documents.getByRole("status").filter({ hasText: /Active generation/ }));
    await docButton("Generate document structure").click();
    await docButton(/balance sheet · table/).click();
    await visible(documents.getByText(/Column order, period, scope or units require original-page review/));
    assert.equal(await docButton("Save location review").count(), 0);
    await docButton(/balance sheet · section/).click();
    await docField("Review note").fill("Matched the synthetic statement heading against its original.");
    await documents.getByRole("checkbox", { name: /I compared this location/ }).check();
    await docButton("Save location review").click();
    await visible(documents.getByText(/Reviewed .*Matched the synthetic statement heading/));
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    await page.setViewportSize({width:1440,height:900});
    await page.reload();
    await button("My cases").click();
    await inspect("Synthetic Browser Ledger").click();
    await button("Documents").click();
    await documents.getByRole("button", { name: "Inspect Synthetic FY2024 filing" }).click();
    await visible(documents.getByRole("status").filter({ hasText: /Active generation/ }));
    await docButton(/balance sheet · section/).click();
    await visible(documents.getByText(/Reviewed .*Matched the synthetic statement heading/));
    await docButton("Inspect page").click();
    await visible(documents.locator("pre").filter({hasText:plainText}));
    await docField("As-of date").fill("2024-08-01");
    await docButton("Check operative filing").click();
    await visible(documents.getByText(/2024-08-01 · Operative filing · Version 1/));
    await docField("Filing version").selectOption("1");
    await visible(documents.getByText(/Published 2024-07-01/));
    assert.deepEqual(await download(documents.getByRole("link", { name: "Download original" }), ".pdf"), documentBytes);
    await docField("Filing version").selectOption("2");
    await visible(documents.getByText(/Published 2024-09-01/));
    await page.waitForLoadState("networkidle");
    page.once("dialog", prompt => prompt.accept());
    await docButton("Delete version").click();
    await visible(documents.getByText("Access revoked and the stored original removed."));
    assert.equal(await documents.getByRole("link", { name: "Download original" }).count(), 0);
    assert.equal(await documents.locator("pre").filter({hasText:plainText}).count(), 0);

    const narrative = "The committee reviewed supplier concentration and supporting operational records. <b data-lexical-probe>Plain source text</b>";
    const narrativePdf = syntheticPdf(500, "Risk Factors\n" + narrative);
    await stageOriginal(narrativePdf);
    await docField("Filing series label").fill("Synthetic lexical narrative");
    await documents.getByRole("checkbox", { name: /I reviewed the issuer/ }).check();
    await docButton("Register PDF").click();
    await visible(documents.getByText("Registered Synthetic lexical narrative, version 1."));
    await docButton("Extract native text").click();
    await visible(documents.getByText(/Completed · review required · 1 of 1 pages recorded/));
    await documents.getByRole("checkbox", { name: "I reviewed coverage and page limitations" }).check();
    await docButton("Activate generation").click();
    await docButton("Generate document structure").click();
    const lexical = documents.getByRole("region", { name: "Lexical document search" });
    const authority = documents.getByLabel("Authoritative knowledge", { exact: true });
    await authority.locator("summary").click();
    await visible(authority.getByText(/No independently admitted authority/));
    const official = authority.getByRole("link", { name: /SA 701/ });
    assert.match(await official.getAttribute("href"), /^https:\/\/resource\.cdn\.icai\.org\//);
    await authority.locator("summary").click();
    const searchButton = name => lexical.getByRole("button", { name, exact: true });
    await visible(lexical.getByText("Prepare search passages for this reviewed filing.", { exact: true }));
    await searchButton("Prepare search passages").click();
    await visible(lexical.getByText(/Filing inspection only.*1 eligible passages/));
    const investigation = documents.getByLabel("Documentary investigation", { exact: true });
    await investigation.locator(":scope > summary").click();
    await investigation.getByRole("button", {name: "Generate source draft"}).click();
    await visible(investigation.getByRole("heading", {name: "Insufficient evidence"}));
    await visible(investigation.getByText(/Regulatory context withheld · Hosted inference unavailable/));
    assert.equal(await investigation.locator("blockquote").count(), 0);
    await investigation.locator(":scope > summary").click();
    const terms = lexical.getByLabel("Search terms", { exact: true });
    await terms.fill("supplier concentration");
    const onSearch = page.waitForResponse(response => new URL(response.url()).pathname.endsWith("/lexical/search"));
    await searchButton("Search passages").click();
    const searchResponse = await onSearch;
    const found = await searchResponse.json();
    await visible(lexical.getByText(narrative, { exact: true }));
    assert.equal(await lexical.locator("[data-lexical-probe]").count(), 0);
    await searchButton("Inspect passage source").click();
    await visible(lexical.getByRole("heading", { name: "Exact passage provenance" }));
    await lexical.getByText(/Native page 1 · offsets/).click();
    await visible(lexical.locator("pre").filter({ hasText: narrative }));
    if (receipts) {
      await lexical.getByRole("heading", { name: "Exact passage provenance" }).scrollIntoViewIfNeeded();
      await page.screenshot({ path: resolve(receipts, "lexical-desktop.png") });
    }
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    if (receipts) await page.screenshot({ path: resolve(receipts, "lexical-390.png") });
    await page.setViewportSize({ width: 1440, height: 900 });
    assert.deepEqual(await download(searchButton("Download passage original"), ".pdf"), narrativePdf);
    await visible(lexical.getByText(narrative, { exact: true }));
    await terms.fill("nonmatching sentinel");
    await searchButton("Search passages").click();
    await visible(lexical.getByText(/No matching eligible passages/));
    await lexical.getByLabel("Search mode", { exact: true }).selectOption("as_of");
    await lexical.getByLabel("Search cutoff", { exact: true }).fill("2024-10-01");
    await visible(lexical.getByText(/Verified public availability is missing or ambiguous/));
    const dense = documents.getByRole("region", { name: "Semantic document search" });
    await lexical.getByLabel("Search method").selectOption("semantic");
    await visible(dense.getByText(semantic ? /Install the pinned local runtime and verified model files/ : /Local semantic search is disabled/));
    await dense.getByLabel("Search method").selectOption("lexical");
    await visible(lexical.getByText(/Verified public availability is missing or ambiguous/));
    await restartAndOpen();
    await button("My cases").click();
    await inspect("Synthetic Browser Ledger").click();
    await button("Documents").click();
    await docButton("Inspect Synthetic lexical narrative").click();
    await visible(lexical.getByText(/Filing inspection only.*1 eligible passages/));
    await terms.fill("supplier concentration");
    await searchButton("Search passages").click();
    await visible(lexical.getByText(narrative, { exact: true }));
    let denseResponse, semanticHit;
    if (semantic) {
      const selectDense = async () => lexical.getByLabel("Search method").selectOption("semantic");
      const denseButton = name => dense.getByRole("button", { name, exact: true });
      const denseSearch = async () => {
        await dense.getByLabel("Search terms", { exact: true }).fill("dependency on a small group of vendors");
        const response = page.waitForResponse(item => new URL(item.url()).pathname.endsWith("/semantic/search"));
        await denseButton("Search passages").click();
        const received = await response;
        const body = await received.json();
        assert.equal(received.status(), 200);
        assert.equal(body.embedded_chunks, 1);
        await visible(dense.getByText(narrative, { exact: true }));
        return [received, body];
      };
      await selectDense();
      await visible(dense.getByText("Prepare embeddings for this reviewed filing."));
      await denseButton("Prepare local embeddings").click();
      await visible(dense.getByText(/BAAI\/bge-small-en-v1.5.*384 dimensions/));
      [denseResponse, semanticHit] = await denseSearch();
      await visible(dense.getByText(/Semantic similarity .*Review the exact passage/));
      await denseButton("Inspect passage source").click();
      const heading = dense.getByRole("heading", { name: "Exact passage provenance" });
      await visible(heading);
      await dense.getByText(/Native page 1 · offsets/).click();
      await visible(dense.locator("pre").filter({ hasText: narrative }));
      for (const width of [1440, 390]) {
        await page.setViewportSize({ width, height: 900 });
        await heading.evaluate(element => element.scrollIntoView({block: "start"}));
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
        if (receipts) await page.screenshot({ path: resolve(receipts, "semantic-" + width + ".png") });
      }
      await page.setViewportSize({ width: 1440, height: 900 });
      assert.deepEqual(await download(denseButton("Download passage original"), ".pdf"), narrativePdf);
      const corpus = semanticHit.corpus_id;
      await restartAndOpen();
      await button("My cases").click();
      await inspect("Synthetic Browser Ledger").click();
      await button("Documents").click();
      await docButton("Inspect Synthetic lexical narrative").click();
      await selectDense();
      const [, reopened] = await denseSearch();
      assert.equal(reopened.corpus_id, corpus);
    }
    page.once("dialog", prompt => prompt.accept());
    await docButton("Delete version").click();
    await visible(documents.getByText("Access revoked and the stored original removed."));
    assert.equal(await lexical.count(), 0);
    const stale = await context.request.post(searchResponse.url().replace(/\/search$/, "/citation"), { data: { mode: "filing_inspection", version: 1,
      corpus_id: found.corpus_id, chunk_id: found.items[0].chunk_id } });
    assert.equal(stale.status(), 404);
    if (denseResponse) {
      const staleDense = await context.request.post(denseResponse.url().replace(/\/search$/, "/citation"), {
        data: { mode: "filing_inspection", version: 1, corpus_id: semanticHit.corpus_id, chunk_id: semanticHit.items[0].chunk_id },
      });
      assert.equal(staleDense.status(), 404);
      assert.equal(await dense.count(), 0);
      console.log("PASS local semantic missing-model fallback, preparation, ranked citation, 390px, restart and revocation");
    }
    console.log("PASS lexical preparation, ranking, exact citation, PDF download, no match, unknown cutoff, 390px, restart and revocation");

    const audit = syntheticPdf(720, [
      "Independent Auditor's Report", "To the Members of Synthetic QA Issuer Limited",
      "Report on the Audit of the Standalone Financial Statements", "Opinion",
      "We have audited the accompanying Standalone Financial Statements of the issuer as at March 31, 2024.",
      "Except for the stated scope limitation, the statements were fairly presented.",
      "Basis for Qualified Opinion", "The source expressly limits the described scope to these statements.",
      "Key Audit Matters", "We do not provide a separate opinion on these matters. <b data-audit-probe>Plain source</b>",
      "Risk Factors", "Our project could face delays that would interrupt deliveries to customers.",
      "Corporate Governance", "The Company completed the launch of its strategic initiative during the year.",
    ].join("\n"), 230);
    await stageOriginal(audit);
    await docField("Filing series label").fill("Synthetic audit readback");
    const auditRegistration = documents.locator("form").filter({has: button("Register PDF")});
    await docField("Fiscal start", auditRegistration).fill("2023-04-01");
    await docField("Fiscal end", auditRegistration).fill("2024-03-31");
    await docField("Reporting basis", auditRegistration).selectOption("Standalone");
    await confirmPdf("synthetic-audit-readback", "2024-07-01");
    await visible(documents.getByText("Registered Synthetic audit readback, version 1."));
    await docButton("Extract native text").click();
    await visible(documents.getByText(/Completed · review required · 1 of 1 pages recorded/));
    await documents.getByRole("checkbox", { name: "I reviewed coverage and page limitations" }).check();
    await docButton("Activate generation").click();
    await docButton("Generate document structure").click();
    await visible(lexical.getByText("Prepare search passages for this reviewed filing.", { exact: true }));
    await searchButton("Prepare search passages").click();
    await visible(lexical.getByText(/Filing inspection only.*6 eligible passages/));
    await investigation.locator(":scope > summary").click();
    await investigation.getByLabel("Preparation", {exact: true}).selectOption("mock");
    const generatedAudit = page.waitForResponse(r => r.request().method() === "POST" && r.url().endsWith("/investigations"));
    await investigation.getByRole("button", {name: "Generate source draft"}).click();
    const auditResponse = await generatedAudit;
    const auditData = await auditResponse.json();
    assert.equal(auditResponse.status(), 200);
    assert.equal(auditData.observations.length, 4);
    await visible(investigation.getByText(/Mock selection · no hosted inference/));
    await visible(investigation.getByText(/We do not provide a separate opinion/));
    assert.equal(await investigation.locator("[data-audit-probe]").count(), 0);
    await investigation.getByRole("button", {name: "Verify exact native page"}).nth(1).click();
    await visible(investigation.locator("pre").filter({hasText: /Except for the stated scope limitation/}));
    const decision = investigation.locator("article").nth(1);
    await decision.getByText("Review this attributed passage", {exact: true}).click();
    await decision.getByRole("checkbox", {name: /Key Audit Matters section excerpt/}).check();
    await decision.getByRole("checkbox", {name: /I checked the cited source/}).check();
    await decision.getByRole("button", {name: "Record passage review"}).click();
    await visible(decision.getByText(/1 qualification links/));
    const contraryLink = decision.getByRole("link", {name: /Key Audit Matters section excerpt/});
    assert.equal(await contraryLink.getAttribute("href"), "#documentary-" + auditData.observations[3].observation_id);
    for (const width of [1440, 390]) {
      await page.setViewportSize({width, height: 900});
      await decision.scrollIntoViewIfNeeded();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      if (receipts) await page.screenshot({path: resolve(receipts, "documentary-review-" + width + ".png")});
    }
    await page.setViewportSize({width: 1440, height: 900});
    const objective = investigation.getByLabel("Investigation objective", {exact: true});
    await objective.selectOption("disclosed_business_risks");
    await investigation.getByLabel("Preparation", {exact: true}).selectOption("source_only");
    await investigation.getByRole("button", {name: "Generate source draft"}).click();
    const riskHeading = investigation.getByRole("heading", {name: "Disclosed business risks source draft"});
    await visible(riskHeading);
    await visible(investigation.getByText("Possible future risk", {exact: true}));
    await investigation.getByRole("button", {name: "Verify exact native page"}).click();
    await visible(investigation.locator("pre").filter({hasText: /Our project could face delays/}));
    for (const width of [1440, 390]) {
      await page.setViewportSize({width, height: 900});
      await riskHeading.scrollIntoViewIfNeeded();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      if (receipts) await page.screenshot({path: resolve(receipts, `business-risk-${width}.png`)});
    }
    await objective.selectOption("management_highlights");
    await investigation.getByRole("button", {name: "Generate source draft"}).click();
    const highlightHeading = investigation.getByRole("heading", {name: "Management-reported highlights source draft"});
    await visible(highlightHeading);
    await visible(investigation.getByText("Reported development", {exact: true}));
    for (const width of [390, 1440]) {
      await page.setViewportSize({width, height: 900});
      await highlightHeading.scrollIntoViewIfNeeded();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      if (receipts) await page.screenshot({path: resolve(receipts, `business-highlights-${width}.png`)});
    }
    await page.reload();
    await button("My cases").click();
    await inspect("Synthetic Browser Ledger").click();
    await button("Documents").click();
    await docButton("Inspect Synthetic audit readback").click();
    if (!(await investigation.evaluate(element => element.open))) await investigation.locator(":scope > summary").click();
    await visible(highlightHeading);
    assert.equal(await objective.inputValue(), "management_highlights");
    console.log("PASS distinct issuer risk and highlight drafts, exact risk provenance and responsive readback");
    page.once("dialog", prompt => prompt.accept());
    await docButton("Delete version").click();
    await visible(documents.getByText("Access revoked and the stored original removed."));
    assert.equal((await context.request.get(auditResponse.url() + "/" + auditData.report_id)).status(), 404);
    console.log("PASS documentary insufficiency, exact quoted qualification, offline mock review and source revocation");

    for (const width of [390, 1440]) {
      await page.setViewportSize({ width, height: 844 });
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
      await visible(documents.getByRole("heading", { name: "Issuer documents" }));
    }
    assert.equal(briefCount, 7);
    console.log("PASS PDF review, extraction, page provenance, activation across reload, as-of selection, original download, revocation and mobile layout");

    const metadataPdf = syntheticPdf(550, ["Issuer: Synthetic QA Issuer Limited", "Annual Report 2025-26",
      "Independent Auditor's Report", "To the Members of Synthetic QA Issuer Limited",
      "Report on the Audit of the Standalone Financial Statements", "Opinion",
      "We have audited the accompanying Standalone Financial Statements of Synthetic QA Issuer Limited as at March 31, 2026.",
      "In our opinion the statements described above were fairly presented.", "Basis for Opinion",
      "We conducted our audit in accordance with the applicable standards and remain independent.",
      "For the financial year from 1 April 2025 to 31 March 2026", "Currency: INR", "Currency: USD"].join("\n"), 240);
    await stageOriginal(metadataPdf);
    await docField("Filing series label").fill("Synthetic fiscal metadata review");
    assert.equal(await docField("Publication channel").isVisible(), false);
    await documents.getByRole("checkbox", { name: /I reviewed the issuer/ }).check();
    await docButton("Register PDF").click();
    await visible(documents.getByText("Registered Synthetic fiscal metadata review, version 1."));
    await docButton("Extract native text").click();
    await visible(documents.getByText(/Completed · review required · 1 of 1 pages recorded/));
    await documents.getByRole("checkbox", { name: "I reviewed coverage and page limitations" }).check();
    await docButton("Activate generation").click();
    await visible(documents.getByRole("status").filter({ hasText: /Active generation/ }));
    await documents.getByText("Correct reporting metadata", { exact: true }).click();
    await docButton("Find metadata in reviewed PDF").click();
    await visible(documents.getByText(/Currency · Conflict/));
    assert.equal(await docField("Fiscal start").inputValue(), "2025-04-01");
    assert.equal(await docField("Fiscal end").inputValue(), "2026-03-31");
    assert.equal(await docField("Currency").inputValue(), "");
    await visible(documents.getByText(/Physical page 1/).first());
    await captureView("metadata-suggestions", documents.getByText(/Currency · Conflict/));
    await docField("Currency").fill("INR");
    await documents.getByRole("checkbox", { name: "I reviewed the corrected scope." }).check();
    await docButton("Save scope review").click();
    await visible(documents.getByText("Recorded a new reporting metadata review."));
    await docButton("Generate document structure").click();
    await docButton("Prepare search passages").click();
    await visible(documents.getByText(/Filing inspection only.*eligible passages/));

    await button("Integrated Investigation").click();
    const integrated = page.getByRole("region", {name: "Integrated investigation"});
    const sourceChoice = integrated.getByLabel("Documentary filing", {exact: true});
    await sourceChoice.selectOption({label: "Synthetic fiscal metadata review · v1"});
    await integrated.getByRole("button", {name: "Prepare integrated evidence", exact: true}).click();
    await visible(integrated.getByRole("heading", {name: "Review source compatibility"}));
    await visible(integrated.getByText(/saved financial period needs exact dates/));
    await captureView("fiscal-reconciliation", integrated.getByRole("heading", {name: "Review source compatibility"}));
    await integrated.getByRole("button", {name: "Continue with financial evidence only"}).click();
    await visible(integrated.getByRole("heading", {name: "Financial evidence only"}));
    await integrated.getByRole("button", {name: "Prepare integrated evidence", exact: true}).click();
    await integrated.getByRole("button", {name: "Edit financial period after review"}).click();
    await dialog.getByText("Exact fiscal dates", {exact: true}).click();
    await field("Fiscal period start").fill("2025-04-01");
    await field("Fiscal period end").fill("2026-03-31");
    await field("Filing reference").fill("Reviewed synthetic annual statement, schedule 1");
    await dialog.getByRole("checkbox", {name: /Apply the reviewed exact dates/}).check();
    await button("Save and analyze").click();
    await dialog.waitFor({state: "hidden"});
    await button("Integrated Investigation").click();
    await sourceChoice.selectOption({label: "Synthetic fiscal metadata review · v1"});
    await integrated.getByRole("button", {name: "Prepare integrated evidence", exact: true}).click();
    await visible(integrated.getByRole("heading", {name: "Integrated evidence", exact: true}));
    await captureView("reconciled-investigation", integrated.getByRole("heading", {name: "Integrated evidence", exact: true}));
    console.log("PASS native metadata anchors, visible conflicts, correction, historical fields, reviewed date revision and integrated fallback at desktop and 390px");
    await sourceChoice.selectOption("");
    await integrated.getByRole("button", {name: "Prepare integrated evidence", exact: true}).click();
    await visible(integrated.getByRole("heading", {name: "Financial evidence only"}));
    await visible(integrated.getByText("Hosted integrated synthesis is disabled."));
    await integrated.getByRole("button", {name: "Save source-only report", exact: true}).click();
    await visible(integrated.getByText("Report version saved."));
    await integrated.getByRole("checkbox", {name: /I have permission to export/}).check();
    const reportPdf = await download(integrated.getByRole("button", {name: "Download report PDF"}), ".pdf");
    assert.equal(reportPdf.subarray(0, 5).toString(), "%PDF-");
    for (const width of [1440, 390]) {
      await page.setViewportSize({width, height: 900});
      await integrated.getByRole("heading", {name: "Integrated investigation", exact: true}).scrollIntoViewIfNeeded();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      if (receipts) await page.screenshot({path: resolve(receipts, `integrated-${width}.png`)});
    }
    await restartAndOpen();
    await button("My cases").click();
    await inspect("Synthetic Browser Ledger").click();
    await button("Integrated Investigation").click();
    await integrated.getByRole("button", {name: /^Open .*v1/}).click();
    await visible(integrated.getByRole("heading", {name: "Financial evidence only"}));
    console.log("PASS integrated financial-only report, disabled hosted state, PDF, headless mobile and restart readback");

    await button("Benford & KS").click();
    await select("Digit population", "pool");
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 844 });
      await page.evaluate(() => window.scrollTo(0, window.scrollY));
      await page.waitForFunction(() => document.documentElement.scrollWidth <= window.innerWidth + 1, null, { timeout: 5000 })
        .catch(async error => {
          const layout = await page.evaluate(() => ({
            viewport: window.innerWidth, document: document.documentElement.scrollWidth, scrollX,
            tableLabelParent: document.querySelector(".screen-table .sr-only")?.offsetParent?.className,
            sized: Array.from(document.querySelectorAll("html, body, .shell, .shell-main, main, .case-evidence, .panel, .table-scroll"))
              .filter(element => element.scrollWidth > element.clientWidth + 1)
              .slice(0, 20).map(element => [element.tagName, element.className, element.clientWidth, element.scrollWidth,
                getComputedStyle(element).overflowX]),
            overflow: Array.from(document.querySelectorAll("body *")).filter(element => {
              const box = element.getBoundingClientRect();
              if (box.right <= innerWidth + 1 || !box.width) return false;
              for (let parent = element.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
                if (["auto", "scroll", "hidden", "clip"].includes(getComputedStyle(parent).overflowX)) return false;
              }
              return true;
            }).slice(0, 15).map(element => [element.tagName, element.getAttribute("class"), element.getBoundingClientRect().right])
          }));
          console.error("Layout overflow", layout);
          throw error;
        });
      await visible(evidence.getByRole("heading", { name: "Benford first-digit analysis" }));
      await button("Financial ratios").click();
      await visible(comparison);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
      await button("Revision history").focus();
      await page.keyboard.press("Enter");
      await visible(evidence.getByText(/Revision #/).first());
      await button("Benford & KS").click();
    }
    await button("Add financials").click();
    await button("Excel manual mapping").click();
    const mappedPicker = dialog.getByRole("region", { name: "Financial statements file" });
    const xlsx = await context.request.get(api + "/api/templates/financials.xlsx");
    assert.equal(xlsx.status(), 200);
    const workbook = { name: "synthetic-mapped-workbook.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: await xlsx.body() };
    await chooseFiles(mappedPicker, "Choose File", workbook);
    await visible(dialog.getByRole("status").filter({ hasText: /Workbook preview ready/ }));
    await mappedPicker.getByRole("button", { name: "Remove synthetic-mapped-workbook.xlsx" }).click();
    assert.equal(await dialog.getByRole("button", { name: "Import and analyze" }).isEnabled(), false);
    await chooseFiles(mappedPicker, "Choose File", workbook);
    await visible(dialog.getByRole("status").filter({ hasText: /Workbook preview ready/ }));
    await button("Import and analyze").click();
    await dialog.waitFor({ state: "hidden" });
    await visible(evidence.getByRole("heading", { name: "Vantara Infrastructure" }));

    await button("Add financials").click();
    await button("CSV upload").click();
    const csvHeader = "symbol,company,universe,sector,fiscal_year,basis,currency,unit,source,revenue";
    const csv = { name: "synthetic-manual.csv", mimeType: "text/csv", buffer: Buffer.from(
      csvHeader + "\nCSV-UI,Synthetic CSV Research,Listed,Services,2026,Standalone,INR,crores,Synthetic test fixture,42\n") };
    await chooseFiles(mappedPicker, "Choose File", csv);
    await captureView("csv-upload", mappedPicker);
    await button("Import and analyze").click();
    await dialog.waitFor({ state: "hidden" });
    await visible(evidence.getByRole("heading", { name: "Synthetic CSV Research" }));
    await button("Revision history").click();
    await visible(evidence.getByText("No archived versions for this selection."));
    console.log("PASS general Excel file reselection, preview, mapping and save, plus CSV file import");

    const unexpected = pendingErrors.filter(([text, url]) =>
      !(url.includes("/workbooks/confirm") && /400/.test(text)) &&
      !(url.endsWith("/documents/stage") && /422/.test(text)) &&
      !(expectsExpiredPdfStage && url.endsWith("/documents/register") && /410/.test(text)) &&
      !(briefGeneration.test(url) && /502/.test(text)));
    assert.deepEqual([...failures, ...unexpected.map(([error, url]) => error + " " + url)], []);
    console.log("PASS desktop and 390px mobile layout, keyboard interaction, no unexpected console or network errors");
    console.log("Chrome version " + browser.version());
  } catch (error) {
    console.error("Browser workflow failed at", new URL(page.url()).pathname, "network:", failures);
    console.error("Visible messages:", await page.getByRole("alert").allTextContents());
    throw error;
  } finally {
    await context.close();
  }
}
