import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { relative, resolve, sep } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { chromium } from "playwright";
import { browserWorkflows } from "./browser_workflows.mjs";

async function port() {
  const listener = createServer();
  await new Promise((done, fail) => listener.once("error", fail).listen(0, "127.0.0.1", done));
  const value = listener.address().port;
  await new Promise(resolve => listener.close(resolve));
  return value;
}

const project = resolve(".");
const dataDir = resolve("data");
mkdirSync(dataDir, { recursive: true });
const temp = mkdtempSync(resolve(dataDir, ".phase14-"));
const processes = [];
let browser;

function launch(name, executable, args, env) {
  const process = spawn(executable, args, { env, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
  processes.push(process);
  process.stderr.on("data", data => globalThis.process.stderr.write(name + ": " + data));
  process.stdout.resume();
  return process;
}

async function ready(url, child) {
  for (let attempt = 0; attempt < 160; attempt++) {
    if (child.exitCode !== null) throw new Error("Local test server exited before readiness.");
    try {
      if ((await fetch(url, { signal: AbortSignal.timeout(2000) })).ok) return;
    } catch {}
    await delay(250);
  }
  throw new Error("Local test server did not become ready.");
}

async function stop(child) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  const exited = once(child, "exit");
  if (process.platform === "win32") {
    const killed = spawnSync("taskkill.exe", ["/PID", String(child.pid), "/T", "/F"], { windowsHide: true, stdio: "ignore" });
    if (killed.status !== 0) child.kill("SIGTERM");
  } else child.kill("SIGTERM");
  assert.ok(await Promise.race([exited.then(() => true), delay(5000, false)]), "An isolated test server failed to stop.");
}

try {
  const apiPort = await port(), appPort = await port();
  const api = "http://127.0.0.1:" + apiPort, ui = "http://127.0.0.1:" + appPort;
  const python = process.env.FINFORENSICS_PYTHON || (process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
  const tsconfig = resolve(temp, "tsconfig.json");
  const semantic = process.env.FINFORENSICS_E2E_SEMANTIC === "1";
  writeFileSync(tsconfig, JSON.stringify({ extends: "../../tsconfig.json", compilerOptions: { incremental: false } }));
  const env = { ...process.env, FINFORENSICS_DB: resolve(temp, "browser.sqlite3"),
    PYTHON_DOTENV_DISABLED: "1", LLM_ENABLED: "true", LLM_PROVIDER: "mock", GROQ_API_KEY: "",
    DOCUMENTARY_HOSTED_ENABLED: "false", INTEGRATED_HOSTED_ENABLED: "false",
    FINFORENSICS_SEMANTIC: semantic ? "1" : "0",
    FINFORENSICS_STAGING_TTL_SECONDS: "600", FINFORENSICS_CORS_ORIGINS: ui,
    FINFORENSICS_E2E_DIST: relative(project, resolve(temp, ".next")).split(sep).join("/"),
    FINFORENSICS_E2E_TSCONFIG: relative(project, tsconfig).split(sep).join("/"),
    NEXT_PUBLIC_API_URL: api, NEXT_PUBLIC_BASE_PATH: "", FINFORENSICS_STATIC: "0", NEXT_TELEMETRY_DISABLED: "1" };
  const startBackend = (missingModel = false) => launch("API", python, ["-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1",
    "--port", String(apiPort), "--no-access-log", "--no-proxy-headers"], missingModel
    ? { ...env, FINFORENSICS_EMBEDDING_MODEL_DIR: resolve(temp, "unavailable-model") } : env);
  let backend = startBackend(semantic);
  await ready(api + "/api/health", backend);
  await stop(backend);
  const migration = spawnSync(python, ["-m", "scripts.migrate_integrated_reports", "--database", env.FINFORENSICS_DB],
    { env, windowsHide: true, encoding: "utf8" });
  assert.equal(migration.status, 0, migration.stderr);
  backend = startBackend(semantic);
  await ready(api + "/api/health", backend);
  const build = launch("Next build", process.execPath, ["node_modules/next/dist/bin/next", "build"], env);
  assert.equal((await once(build, "exit"))[0], 0, "Isolated production build failed");
  const frontend = launch("Next", process.execPath, ["node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1",
    "--port", String(appPort)], env);
  await ready(ui, frontend);
  for (const url of [ui, api + "/api/health"]) {
    const headers = (await fetch(url)).headers;
    assert.equal(headers.get("x-frame-options"), "DENY");
    assert.equal(headers.get("x-content-type-options"), "nosniff");
    assert.equal(headers.get("referrer-policy"), "no-referrer");
  }
  assert.equal((await fetch(api + "/api/health")).headers.get("cache-control"), "no-store");
  assert.deepEqual(await (await fetch(api + "/openapi.json")).json(), JSON.parse(readFileSync("docs/openapi.json", "utf8")));
  const config = process.env.FINFORENSICS_BROWSER_CHANNEL;
  browser = await chromium.launch(config === "chromium" ? { headless: true } : { headless: true, channel: config || "chrome" });
  const receipts = process.env.FINFORENSICS_BROWSER_RECEIPTS;
  if (receipts) mkdirSync(receipts, { recursive: true });
  await browserWorkflows(browser, { api, ui, receipts, semantic, restartBackend: async () => {
    await stop(backend);
    backend = startBackend();
    await ready(api + "/api/health", backend);
  } });
} finally {
  if (browser) await browser.close();
  for (const child of processes.reverse()) await stop(child);
  assert.ok(temp.startsWith(dataDir + sep + ".phase14-") && dataDir.startsWith(project + sep));
  if (existsSync(temp)) rmSync(temp, { recursive: true, force: true, maxRetries: 3 });
}
