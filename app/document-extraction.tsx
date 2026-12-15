"use client";

import { useEffect, useState } from "react";
import { DocumentStructurePanel } from "./document-structure";
import { DocumentInvestigationPanel } from "./document-investigation";
import { DocumentLexicalPanel, type DocumentSearchMethod } from "./document-lexical";
import { ApiError, request } from "./api";
import type { components } from "./api.generated";

type Generation = components["schemas"]["ExtractionGeneration"];
type Page = components["schemas"]["ExtractionPage"];
type PageList = components["schemas"]["ExtractionPageList"];

const pageStatus: Record<Page["status"], string> = {
  native: "Native text · compare with original",
  needs_review: "Text requires review",
  suspected_scan: "Suspected image-only · OCR review needed",
  empty: "No usable native text",
  failed: "Page extraction failed",
};

const warnings: Record<string, string> = {
  little_native_text: "Little native text",
  fragmented_lines: "Fragmented lines · check reading order",
  unusual_glyphs: "Unusual or replacement characters",
  parser_warning: "Parser warning",
  output_limit: "Page exceeded the output limit",
  page_parse_failed: "Parser could not read this page",
  invalid_unicode: "Page output contained invalid Unicode",
};

const errorLabels: Record<string, string> = {
  cancel_requested: "Cancellation requested",
  cancelled: "Cancelled",
  interrupted: "Interrupted. Start a new generation to retry.",
  wall_limit: "Worker reached its time limit",
  resource_limit: "Worker reached a parsing resource limit",
  worker_terminated: "Worker stopped before sending a complete result",
  worker_unavailable: "Resource-limited parser unavailable",
  original_mismatch: "Original bytes did not match the registration",
  output_quota: "Local extraction text quota reached",
  invalid_original: "PDF could not be opened for native extraction",
  config_changed: "Extraction settings changed. Start a new generation.",
  engine_changed: "Parser version changed. Start a new generation.",
  worker_failed: "Worker could not process the filing",
  storage_unavailable: "Extraction storage was unavailable",
  invalid_worker_output: "Extraction results could not be verified",
};

function generationLabel(job: Generation) {
  if (job.active) return "Active generation";
  if (job.state === "completed") {
    if (job.last_activated_at) return "Previously active";
    return job.coverage === 1 ? "Completed · review required" : "Completed with limitations · review required";
  }
  if (job.state === "running") return "Extracting";
  if (job.state === "queued") return "Queued";
  if (job.state === "cancelled") return "Cancelled";
  return job.error_code === "interrupted" ? "Interrupted" : "Failed";
}

export function DocumentExtractionPanel({ route, filingVersion }: { route: string; filingVersion: number }) {
  const url = route + "/extractions";
  const [jobs, setJobs] = useState<Generation[]>();
  const [chosen, setChosen] = useState("");
  const [number, setNumber] = useState(1);
  const [page, setPage] = useState<Page>();
  const [pages, setPages] = useState<PageList>();
  const [error, setError] = useState("");
  const [migration, setMigration] = useState(false);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [reviewed, setReviewed] = useState(false);
  const [copied, setCopied] = useState(false);
  const [structureRevision, setStructureRevision] = useState(0);
  const [searchMethod, setSearchMethod] = useState<DocumentSearchMethod>("lexical");
  const job = jobs?.find(item => item.id === chosen) ?? jobs?.[0];
  const elapsed = job?.started_at && Math.max(0,
    Math.floor(((job.finished_at ? Date.parse(job.finished_at) : Date.now()) - Date.parse(job.started_at)) / 1000));

  useEffect(() => {
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const result = await request<Generation[]>(url, { signal: abort.signal });
        if (abort.signal.aborted) return;
        setJobs(result);
        if (result.some(item => item.state === "running" || item.state === "queued")) timer = setTimeout(poll, 1000);
      } catch (problem) {
        if (abort.signal.aborted) return;
        if (problem instanceof ApiError && problem.code === "extraction_migration_required") setMigration(true);
        else setError(problem instanceof Error ? problem.message : "Could not read extraction status.");
      }
    }
    void poll();
    return () => { abort.abort(); clearTimeout(timer); };
  }, [url, revision]);

  async function action(suffix: string) {
    setBusy(true); setError("");
    try {
      const updated = await request<Generation>(url + suffix, { method: "POST" });
      setReviewed(false);
      if (updated.id !== job?.id) { setPage(undefined); setPages(undefined); setNumber(1); }
      setChosen(updated.id);
      setRevision(value => value + 1);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Extraction action failed.");
    } finally {
      setBusy(false);
    }
  }

  async function inspect(physicalPage = number) {
    if (!job) return;
    setBusy(true); setPage(undefined); setError(""); setCopied(false);
    try {
      setPage(await request<Page>(`${url}/${job.id}/pages/${physicalPage}`));
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Page is unavailable.");
    } finally {
      setBusy(false);
    }
  }

  async function browse(after = 0) {
    if (!job) return;
    setBusy(true); setError("");
    try {
      setPages(await request<PageList>(`${url}/${job.id}/pages?after=${after}`));
    } catch (problem) {
      setPages(undefined);
      setError(problem instanceof Error ? problem.message : "Page index is unavailable.");
    } finally {
      setBusy(false);
    }
  }

  return <section className="document-card" aria-label="Native PDF extraction">
    <h4>Native PDF extraction</h4>
    {migration && <p>Extraction requires the explicit SQLite v4 migration. You can still inspect the registered original.</p>}
    {error && <p className="error-banner" role="alert">{error}</p>}
    {!jobs && !error && !migration && <p>Loading extraction history…</p>}
    {jobs && <div className="document-inline">
      <button className="button primary" disabled={busy || jobs.some(item => item.state === "queued" || item.state === "running")}
        onClick={() => void action(jobs.length ? "?reextract=true" : "")}>
        {!jobs.length ? "Extract native text" : jobs[0].state === "failed" || jobs[0].state === "cancelled"
          ? "Retry extraction" : "Start new extraction"}
      </button>
    </div>}
    {job && <>
      <label>Extraction generation<select aria-label="Extraction generation" value={job.id} disabled={busy} onChange={event => {
        setChosen(event.target.value); setPage(undefined); setPages(undefined); setNumber(1); setError(""); setReviewed(false);
      }}>{jobs?.map(item => <option key={item.id} value={item.id}>
        {new Date(item.created_at).toLocaleString()} · {generationLabel(item)}
      </option>)}</select></label>
      <p className="status-note" role="status">{generationLabel(job)} · {job.processed} of {job.page_count} pages recorded
        {" "}({Math.floor(100 * job.processed / job.page_count)}%){typeof elapsed === "number" ? ` · ${elapsed}s elapsed` : ""}</p>
      {job.error_code && <p>{errorLabels[job.error_code] ?? "Extraction needs review."}</p>}
      <p>{job.successfully_processed} processed · {job.text_pages} native · {job.review_pages} review · {job.scan_pages} suspected scans
        · {job.empty_pages} empty · {job.failed_pages} failed · {job.unprocessed_pages} unprocessed · {Math.round(job.coverage * 100)}% native coverage</p>
      <p>Native text can omit information or read out of order. Compare material passages with the original.</p>
      <p>pypdf {job.engine_version} · Generation <code>{job.id}</code></p>
      {job.warnings.length > 0 && <p>{job.warnings.map(item => warnings[item]).join(" · ")}</p>}
      <div className="document-inline">
        {(job.state === "running" || job.state === "queued") && <button className="button" disabled={busy || job.error_code === "cancel_requested"}
          onClick={() => void action(`/${job.id}/cancel`)}>Cancel extraction</button>}
        {job.state === "completed" && !job.active && job.text_pages > 0 && job.failed_pages === 0 && <>
          <label className="document-check"><input type="checkbox" checked={reviewed} disabled={busy}
            onChange={event => setReviewed(event.target.checked)}/>I reviewed coverage and page limitations</label>
          <button className="button primary" disabled={busy || !reviewed}
            onClick={() => void action(`/${job.id}/activate?reviewed=true`)}>Activate generation</button>
        </>}
      </div>
      {job.processed > 0 && <form className="document-inline" onSubmit={event => { event.preventDefault(); void inspect(); }}>
        <label>Physical PDF page<input type="number" min={1} max={job.processed} required value={number || ""}
          onChange={event => { setNumber(Number(event.target.value)); setPage(undefined); }}/></label>
        <button className="button" disabled={busy}>Inspect page</button>
        <button className="button" type="button" disabled={busy} onClick={() => void browse()}>Browse page results</button>
      </form>}
      {pages && <div>
        <ul className="document-list">{pages.pages.map(item => <li key={item.page_number}>
          <button className="button" disabled={busy} onClick={() => { setNumber(item.page_number); void inspect(item.page_number); }}>
            Page {item.page_number}
          </button>
          <span>{pageStatus[item.status]} · {item.char_count} characters</span>
        </li>)}</ul>
        {pages.next_after != null && <button className="button" disabled={busy}
          onClick={() => void browse(pages.next_after ?? 0)}>Next results</button>}
      </div>}
      {page?.generation_id === job.id && <div>
        <p>Physical page {page.page_number}{page.pdf_label ? ` · PDF-declared label ${page.pdf_label}` : ""} · {pageStatus[page.status]}</p>
        {page.warnings.length > 0 && <p>{page.warnings.map(item => warnings[item]).join(" · ")}</p>}
        <p>{page.char_count} characters · pypdf {page.engine_version}</p>
        <div className="document-inline">
          {[-1, 1].map(step => <button className="button" key={step} disabled={busy || page.page_number + step < 1 || page.page_number + step > job.processed}
            onClick={() => { const next = page.page_number + step; setNumber(next); void inspect(next); }}>
            {step < 0 ? "Previous page" : "Next page"}
          </button>)}
          {page.text && <button className="button" onClick={() => {
            void navigator.clipboard.writeText(page.text).then(() => setCopied(true)).catch(() => setError("Clipboard access is unavailable."));
          }}>Copy native text</button>}
          {copied && <span role="status">Copied</span>}
        </div>
        <details className="document-review">
          <summary>Exact page provenance</summary>
          <dl className="document-fields document-facts">
            <div><dt>Workspace / issuer</dt><dd>{page.workspace} / {page.issuer_id}</dd></div>
            <div><dt>Filing series / version</dt><dd>{page.series_id} / {page.version}</dd></div>
            <div><dt>Generation</dt><dd>{page.generation_id}</dd></div>
            <div><dt>Original SHA-256</dt><dd>{page.sha256}</dd></div>
            <div><dt>Page text SHA-256</dt><dd>{page.content_sha256}</dd></div>
            <div><dt>Configuration SHA-256</dt><dd>{page.config_hash}</dd></div>
          </dl>
        </details>
        {page.text && <pre className="document-native-text">{page.text}</pre>}
      </div>}
      {job.active && <DocumentStructurePanel key={url + job.id} route={url + "/" + job.id + "/structure"}
        onInspect={n => { setNumber(n); void inspect(n); }} onGenerated={() => setStructureRevision(value => value + 1)}/>}
    </>}
    <DocumentLexicalPanel key={(jobs?.find(item => item.active)?.id ?? "pending") + "/" + structureRevision}
      route={route} version={filingVersion} method={searchMethod} onMethodChange={setSearchMethod}/>
    <DocumentInvestigationPanel key={"investigation/" + (jobs?.find(item => item.active)?.id ?? "pending") + "/" + structureRevision}
      route={route} version={filingVersion} active={!!jobs?.some(item => item.active)}/>
  </section>;
}
