"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { API, ApiError, json, request, upload, type Summary } from "./api";
import type { components } from "./api.generated";
import { DocumentExtractionPanel } from "./document-extraction";
import { KnowledgePanel } from "./knowledge";
import { FilePicker } from "./file-picker";

type Schema = components["schemas"];
type FilingDetail = Schema["FilingDetail"];
type FilingVersion = Schema["FilingVersion"];
type FilingHistory = Schema["FilingHistory"];
type FilingScope = Schema["FilingScope"];
type Operative = Schema["OperativeFiling"];
type MetadataPreview = Schema["DocumentMetadataPreview"];

const metadataNames: Record<Schema["MetadataSuggestion"]["field"], string> = {
  legal_issuer: "Legal issuer", document_type: "Document type", fiscal_year: "Fiscal year", fiscal_start: "Fiscal start",
  fiscal_end: "Fiscal end", period_kind: "Period type", reporting_basis: "Reporting basis", currency: "Currency",
  amount_unit: "Amount unit", publication_date: "Publication date", auditor_signing_date: "Auditor signing date",
  filing_reference: "Filing reference",
};

const kinds: Record<Schema["FilingIdentity"]["document_type"], string> = {
  annual_report: "Annual report", drhp: "DRHP", rhp: "RHP", prospectus: "Prospectus",
  financial_statement: "Financial statements", exchange_filing: "Exchange filing",
};
const eligibility: Record<Operative["state"], string> = {
  not_available: "No reviewed release by this date", publication_unknown: "Publication evidence needs review",
  ambiguous_chronology: "Publication dates or actions conflict", operative: "Operative filing",
  withdrawn: "Withdrawn by this date", revoked: "Original access revoked",
};

const text = (data: FormData, name: string) => String(data.get(name) ?? "").trim() || null;
const checked = (data: FormData, name: string) => data.get(name) === "on";
const size = (bytes: number) => bytes < 1024 * 1024 ? `${Math.ceil(bytes / 1024)} KiB` : `${(bytes / 1024 ** 2).toFixed(1)} MiB`;
const today = () => {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
};

function readScope(data: FormData): FilingScope {
  return { fiscal_start: text(data, "fiscalStart"), fiscal_end: text(data, "fiscalEnd"), currency: text(data, "currency")?.toUpperCase(),
    reporting_basis: text(data, "basis") as FilingScope["reporting_basis"] };
}

function readPublication(data: FormData): Schema["PublicationInput"] {
  return { channel: text(data, "channel") as Schema["PublicationInput"]["channel"], receipt: text(data, "receipt"),
    source: text(data, "source"), publication_date: text(data, "publicationDate"), available_on: text(data, "availableOn"),
    effective_on: text(data, "effectiveOn"), reviewed: checked(data, "reviewed") };
}

function ScopeFields({ scope }: { scope?: FilingScope }) {
  return <div className="document-fields">
    <label>Fiscal start<input type="date" name="fiscalStart" defaultValue={scope?.fiscal_start ?? ""}/></label>
    <label>Fiscal end<input type="date" name="fiscalEnd" defaultValue={scope?.fiscal_end ?? ""}/></label>
    <label>Reporting basis<select name="basis" aria-label="Reporting basis" defaultValue={scope?.reporting_basis ?? ""}>
      <option value="">Unknown or not applicable</option><option>Standalone</option><option>Consolidated</option><option>Both</option>
    </select></label>
    <label>Currency<input name="currency" maxLength={3} pattern="[A-Za-z]{3}" placeholder="e.g. INR" defaultValue={scope?.currency ?? ""}/></label>
  </div>;
}

function ScopeReviewForm({ detail, route, busy, save }: {
  detail: FilingDetail; route: string; busy: boolean;
  save: (event: FormEvent<HTMLFormElement>, generation?: string) => void;
}) {
  const saved = detail.filing.scope;
  const [preview, setPreview] = useState<MetadataPreview>();
  const [draft, setDraft] = useState<FilingScope>(saved);
  const [generation, setGeneration] = useState<string>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [formRevision, setFormRevision] = useState(0);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);

  async function find(form: HTMLFormElement) {
    const entered = readScope(new FormData(form));
    const abort = new AbortController();
    controller.current = abort;
    setError(""); setLoading(true);
    try {
      const result = await request<MetadataPreview>(route + "/metadata-suggestions", { signal: abort.signal });
      if (abort.signal.aborted) return;
      if (result.scope_review !== saved.review || result.original_sha256 !== detail.filing.sha256)
        throw new Error("The filing changed. Reopen this version before applying suggestions.");
      setPreview(result);
      const value = (name: Schema["MetadataSuggestion"]["field"]) => {
        const item = result.suggestions.find(suggestion => suggestion.field === name);
        return item?.alternatives.length === 1 ? item.alternatives[0].value : undefined;
      };
      const issuer = value("legal_issuer");
      const documentType = value("document_type");
      const sourceConflict = result.suggestions.some(item => item.state === "conflicting" &&
        ["legal_issuer", "document_type", "period_kind", "fiscal_year", "fiscal_start", "fiscal_end"].includes(item.field));
      const differs = (["fiscal_start", "fiscal_end", "reporting_basis", "currency"] as const).some(field => {
        const candidate = value(field);
        return entered[field] && candidate && entered[field] !== candidate && !(field === "reporting_basis" && candidate === "Both");
      });
      if (sourceConflict || (issuer && issuer.toLowerCase() !== detail.issuer.legal_name.toLowerCase()) ||
          (documentType && documentType !== detail.document_type) || value("period_kind") === "interim" || differs) return;
      const proposed = { fiscal_start: entered.fiscal_start || value("fiscal_start"), fiscal_end: entered.fiscal_end || value("fiscal_end"),
        reporting_basis: entered.reporting_basis || value("reporting_basis") as FilingScope["reporting_basis"],
        currency: entered.currency || value("currency") };
      if (proposed.fiscal_start && proposed.fiscal_end && proposed.fiscal_start > proposed.fiscal_end) return;
      setDraft(proposed); setFormRevision(index => index + 1); setGeneration(result.generation_id);
    } catch (reason) {
      if (!abort.signal.aborted) setError(reason instanceof Error ? reason.message : "Metadata suggestions are unavailable.");
    } finally { if (!abort.signal.aborted) setLoading(false); }
  }

  return <details className="document-review">
    <summary>Correct reporting metadata</summary>
    <p>Suggestions fill blank fields from reviewed native text. Check the original before saving. Historical availability is reviewed separately.</p>
    <form onSubmit={event => save(event, generation)}>
      <button type="button" className="button outline" disabled={busy || loading}
        onClick={event => { if (event.currentTarget.form) void find(event.currentTarget.form); }}>Find metadata in reviewed PDF</button>
      {loading && <p role="status">Checking reviewed source text…</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      {preview && <>
        <p role="status">Checked {preview.examined_pages} native pages{preview.page_limit_reached ? " (review limit reached)" : ""}. Compare the suggestions below with the registered scope.</p>
        <dl className="document-list">
          {preview.suggestions.filter(item => item.state !== "missing" ||
            ["fiscal_start", "fiscal_end", "reporting_basis", "currency"].includes(item.field)).map(item => {
            const existing = item.field === "legal_issuer" ? detail.issuer.legal_name : item.field === "document_type"
              ? detail.document_type : saved[item.field as keyof FilingScope];
            const differs = existing && item.alternatives.length > 0 && !item.alternatives.some(option =>
              option.value.toLowerCase() === existing.toLowerCase() || item.field === "reporting_basis" && option.value === "Both");
            return <div key={item.field} className="status-note">
              <dt><strong>{metadataNames[item.field]}</strong> · {item.state === "missing" ? "No eligible source label" :
                item.state === "conflicting" || differs ? "Conflict — review required" : item.state === "corroborated" ? "Multiple source anchors" : "Source suggestion"}</dt>
              {item.alternatives.map(option => <dd key={option.value}>
                <strong>{option.value === "annual_report" ? "Annual report" : option.value}</strong>
                {option.sources.map(anchor => <p key={`${anchor.page}:${anchor.start}`}><small>Physical page {anchor.page}</small> · {anchor.text}</p>)}
              </dd>)}
            </div>;
          })}
        </dl>
      </>}
      <fieldset disabled={loading || busy} key={formRevision}>
        <ScopeFields scope={draft}/>
        <label className="document-check"><input type="checkbox" name="confirmed" required/>I reviewed the corrected scope.</label>
      </fieldset>
      <button className="button primary" disabled={busy || loading}>Save scope review</button>
    </form>
  </details>;
}

function PublicationFields() {
  const [channel, setChannel] = useState("local");
  const [reviewed, setReviewed] = useState(false);
  const attributable = channel !== "local";
  return <>
    <p>Historical research needs a reviewed source, a first public availability date and an operative date. The publication date is optional.</p>
    <div className="document-fields">
      <label>Publication channel<select name="channel" aria-label="Publication channel" value={channel} onChange={event => {
        setChannel(event.target.value);
        if (event.target.value === "local") setReviewed(false);
      }}>
        <option value="local">Local record, unverified</option><option value="issuer">Issuer</option>
        <option value="exchange">Exchange</option><option value="regulator">Regulator</option>
      </select></label>
      <label>Source receipt<input name="receipt" required={attributable} maxLength={160} placeholder="Stable filing or attachment reference"/></label>
      <label>Publication date<input name="publicationDate" type="date"/></label>
      <label>First public availability<input name="availableOn" required={reviewed} type="date"/></label>
      <label>Operative date<input name="effectiveOn" required={reviewed} type="date"/></label>
      <label>Source reference<input name="source" required={reviewed} maxLength={500} placeholder="Issuer notice, exchange receipt or official URL"/></label>
    </div>
    <label className="document-check"><input type="checkbox" name="reviewed" checked={reviewed} disabled={!attributable}
      onChange={event => setReviewed(event.target.checked)}/>
      I verified availability and operative dates against the recorded source.</label>
    {!attributable && <p>Choose an issuer, exchange or regulator channel to record reviewed chronology.</p>}
  </>;
}

function Status({ filing }: { filing: FilingVersion }) {
  const statuses: Record<FilingVersion["extraction_status"], string> = {
    pending: "Extraction pending", queued: "Extraction queued", running: "Extracting text",
    completed: "Extraction awaiting activation", active: "Active extraction available",
    failed: "Extraction failed", cancelled: "Extraction cancelled", revoked: "Deleted",
  };
  return <span className="pill neutral">{statuses[filing.extraction_status]}</span>;
}

export function DocumentsPanel({ caseId, cases }: { caseId: string; cases: Summary[] }) {
  const base = `/api/cases/${encodeURIComponent(caseId)}/documents`;
  const [page, setPage] = useState<Schema["DocumentPage"]>();
  const [file, setFile] = useState<File>();
  const [stage, setStage] = useState<Schema["UploadPreview"]>();
  const [history, setHistory] = useState<FilingHistory>();
  const [detail, setDetail] = useState<FilingDetail>();
  const inspectionHeading = useRef<HTMLHeadingElement>(null);
  const uploadHeading = useRef<HTMLHeadingElement>(null);
  const [operative, setOperative] = useState<Operative>();
  const [replace, setReplace] = useState<FilingVersion>();
  const [issuerMode, setIssuerMode] = useState("new");
  const [at, setAt] = useState(today);
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [migration, setMigration] = useState(false);

  useEffect(() => {
    const abort = new AbortController();
    request<Schema["DocumentPage"]>(base, { signal: abort.signal }).then(setPage).catch(problem => {
      if (abort.signal.aborted) return;
      setMigration(problem instanceof ApiError && problem.code === "document_migration_required");
      setError(problem.message);
    });
    return () => abort.abort();
  }, [base]);

  function action(label: string, work: () => Promise<void>) {
    if (busy) return;
    setBusy(label); setError(""); setNotice("");
    void work().catch(problem => setError(problem instanceof Error ? problem.message : "The document request failed."))
      .finally(() => setBusy(""));
  }

  async function refresh() {
    setPage(await request<Schema["DocumentPage"]>(base));
  }

  async function inspect(series: string, version: number) {
    const [nextHistory, nextDetail, nextOperative] = await Promise.all([
      request<FilingHistory>(`${base}/${series}/versions`),
      request<FilingDetail>(`${base}/${series}/versions/${version}`),
      request<Operative>(`${base}/${series}/operative?as_of=${at}`),
    ]);
    setDetail(nextDetail); setHistory(nextHistory); setOperative(nextOperative);
  }

  function confirmIssuer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    action("Linking issuer…", async () => {
      await request<Schema["IssuerLink"]>(`${base}/issuer`, json("POST", {
        confirmed: checked(data, "confirmed"), ...(issuerMode === "new" ? { legal_name: text(data, "legalName") } : { related_case: text(data, "relatedCase") }),
      }));
      await refresh();
    });
  }

  function register(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!stage) return;
    const data = new FormData(event.currentTarget);
    action("Registering original…", async () => {
      const filing = replace ? { series_id: replace.series_id, supersedes: replace.version, version_kind: text(data, "versionKind") }
        : { filing: { document_type: text(data, "documentType"), label: text(data, "filingLabel") } };
      const created = await request<FilingDetail>(`${base}/register`, json("POST", {
        upload_id: stage.upload_id, ...filing, scope: readScope(data), publication: readPublication(data), confirmed: checked(data, "confirmed"),
      })).catch(problem => {
        if (problem instanceof ApiError && problem.code === "document_stage_expired") {
          setStage(undefined);
          throw new Error("The staged PDF is no longer available. Stage the selected file again and review its metadata.");
        }
        throw problem;
      });
      setStage(undefined); setFile(undefined); setReplace(undefined);
      setNotice(`Registered ${created.label}, version ${created.filing.version}.`);
      await Promise.all([refresh(), inspect(created.filing.series_id, created.filing.version)]);
    });
  }

  const selected = detail?.filing;
  useEffect(() => {
    if (detail) inspectionHeading.current?.focus();
  }, [detail]);
  useEffect(() => {
    if (replace) uploadHeading.current?.focus();
  }, [replace]);
  const selectedRoute = selected && `${base}/${selected.series_id}/versions/${selected.version}`;

  function revise(event: FormEvent<HTMLFormElement>, type: "scope" | "events", generation?: string) {
    event.preventDefault();
    if (!selected || !selectedRoute) return;
    const data = new FormData(event.currentTarget);
    const payload = type === "scope" ? { scope: readScope(data), expected_review: selected.scope.review,
      ...(generation ? { metadata_generation: generation } : {}) } : {
      action: text(data, "eventAction"), publication: readPublication(data),
      corrects_event: text(data, "corrects") ? Number(data.get("corrects")) : null,
      withdrawal_event: text(data, "withdrawal") ? Number(data.get("withdrawal")) : null,
    };
    action("Recording metadata…", async () => {
      await request<FilingDetail>(`${selectedRoute}/${type}`, json("POST", { ...payload, confirmed: checked(data, "confirmed") }));
      setNotice(type === "scope" ? "Recorded a new reporting metadata review." : "Recorded publication evidence.");
      await Promise.all([refresh(), inspect(selected.series_id, selected.version)]);
    });
  }

  return <section className="panel document-panel" aria-label="Issuer documents" aria-busy={!!busy}>
    <div className="panel-head"><div><h3>Issuer documents</h3><p>{page?.issuer?.legal_name || "Original PDFs for this saved investigation"}</p></div></div>
    <KnowledgePanel key={caseId} base={base}/>
    <div className="document-body">
      {error && <p className="error-banner" role="alert">{error}</p>}
      {migration && <p>Use a new local database for a trial. An existing database needs the explicit v3 migration.</p>}
      {busy && <p className="status-note" role="status">{busy}</p>}
      {notice && <p className="status-note" role="status">{notice}</p>}
      {!page && !error && <p role="status">Loading documents…</p>}
      {page && !page.issuer && <form className="document-card" onSubmit={confirmIssuer}>
        <h4>Confirm legal issuer</h4>
        <div className="document-fields">
          <label>Issuer relationship<select aria-label="Issuer relationship" value={issuerMode} onChange={event => setIssuerMode(event.target.value)}>
            <option value="new">Create a confirmed issuer</option><option value="link">Link to a previously confirmed case</option>
          </select></label>
          {issuerMode === "new" ? <label>Issuer legal name<input name="legalName" required maxLength={160}/></label>
            : <label>Related saved case<select name="relatedCase" aria-label="Related saved case" required defaultValue=""><option value="" disabled>Select a case</option>
              {cases.filter(item => item.id !== caseId).map(item => <option key={item.id} value={item.id}>{item.company} · {item.universe}</option>)}
            </select></label>}
        </div>
        <label className="document-check"><input type="checkbox" name="confirmed" required/>I verified the legal entity for this case.</label>
        <button className="button primary" disabled={!!busy}>Confirm issuer</button>
      </form>}
      {page?.issuer && <>
        <div className="document-card">
          <h4 tabIndex={-1} ref={uploadHeading}>{replace ? `Replace ${page.filings.find(item => item.series_id === replace.series_id)?.label ?? "filing"} version ${replace.version}` : "Register a new filing"}</h4>
          {!stage ? <form onSubmit={event => {
            event.preventDefault();
            if (file) action("Uploading and checking PDF structure…", async () => setStage(await request<Schema["UploadPreview"]>(`${base}/stage`, upload(file))));
          }}>
            <FilePicker title={replace ? "Replacement PDF" : "Original PDF"} accept="application/pdf,.pdf" formats="PDF"
              files={file ? [file] : []} onFiles={files => { setFile(files[0]); setError(""); setNotice(""); }}
              required maxBytes={page.max_file_bytes} disabled={!!busy} hint="Stage the selected file before registration."/>
            <div className="form-actions">
              {replace && <button type="button" className="button outline" onClick={() => setReplace(undefined)} disabled={!!busy}>Cancel replacement</button>}
              <button className="button primary" disabled={!file || !!busy}>Stage PDF</button>
            </div>
          </form> : <form onSubmit={register}>
            <p className="status-note" role="status"><strong>Staged</strong> · {stage.display_filename} · {size(stage.byte_count)} · {stage.page_count} pages</p>
            <p>Expires {new Date(stage.expires_at * 1000).toLocaleString()}.</p>
            {stage.existing_registrations.length > 0 && <p role="status">Exact bytes already registered in {stage.existing_registrations.length} filing version(s).</p>}
            <div className="document-fields">
              {replace ? <label>Replacement kind<select name="versionKind" aria-label="Replacement kind" defaultValue="revised">
                <option value="revised">Revised</option><option value="restated">Restated</option><option value="corrigendum">Corrigendum</option>
              </select></label> : <>
                <label>Document type<select name="documentType" aria-label="Document type">{Object.entries(kinds).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label>
                <label>Filing series label<input name="filingLabel" required maxLength={160} placeholder="e.g. FY2025 annual report"/></label>
              </>}
            </div>
            <h5>Reporting scope</h5><p>Optional for filing inspection. Integrated evidence requires matching verified fiscal dates, reporting basis and currency.</p>
            <ScopeFields scope={replace?.scope}/>
            <details className="ui-disclosure" onInvalid={event => { event.currentTarget.open = true; }}>
              <summary>Historical chronology (optional)</summary>
              <div className="ui-disclosure-body"><PublicationFields/></div>
            </details>
            <label className="document-check"><input type="checkbox" name="confirmed" required/>I reviewed the issuer, filing identity and metadata.</label>
            <div className="form-actions">
              <button type="button" className="button outline" disabled={!!busy} onClick={() => action("Discarding staged file…", async () => {
                await request<Schema["DiscardedUpload"]>(`${base}/stage/${stage.upload_id}`, { method: "DELETE" });
                setStage(undefined); setFile(undefined);
              })}>Discard stage</button>
              <button className="button primary" disabled={!!busy}>Register PDF</button>
            </div>
          </form>}
        </div>
        <div className="document-card">
          <h4>Registered filings</h4>
          {!page.filings.length && <p>No filings registered.</p>}
          <ul className="document-list">
            {page.filings.map(item => <li key={item.series_id} className={selected?.series_id === item.series_id ? "document-selected" : undefined}>
              <div><strong>{item.label}</strong><p>{kinds[item.document_type]} · Latest registered v{item.latest_registered.version}</p></div>
              <Status filing={item.latest_registered}/>
              <button className="button" onClick={() => action("Loading filing history…", () => inspect(item.series_id, item.latest_registered.version))} disabled={!!busy}
                aria-current={selected?.series_id === item.series_id ? "true" : undefined}
                aria-label={`Inspect ${item.label}`}>Inspect</button>
            </li>)}
          </ul>
          {page.next_after && <button className="button" disabled={!!busy} onClick={() => action("Loading filings…", async () => {
            const next = await request<Schema["DocumentPage"]>(`${base}?after=${page.next_after}`);
            setPage({ ...next, filings: [...page.filings, ...next.filings] });
          })}>Show more</button>}
        </div>
      </>}
      {detail && history && selected && <div className="document-card">
        <h4 ref={inspectionHeading} tabIndex={-1}>{detail.label}</h4>
        <p>Inspect a registered version below. An as-of check uses reviewed publication evidence to identify the operative filing on a historical date.</p>
        <form className="document-inline" onSubmit={event => {
          event.preventDefault();
          action("Checking publication eligibility…", async () => setOperative(await request<Operative>(`${base}/${selected.series_id}/operative?as_of=${at}`)));
        }}>
          <label>As-of date<input type="date" value={at} required onChange={event => setAt(event.target.value)}/></label>
          <button className="button" disabled={!!busy}>Check operative filing</button>
        </form>
        {operative && <p>{operative.as_of} · {eligibility[operative.state]}{operative.filing ? ` · Version ${operative.filing.version}` : ""}</p>}
        {operative?.state === "operative" && operative.filing && <Status filing={operative.filing}/>}
        <div className="document-inline">
          <label>Filing version<select aria-label="Filing version" disabled={!!busy} value={selected.version} onChange={event => {
            const version = Number(event.target.value);
            action("Loading version…", () => inspect(selected.series_id, version));
          }}>{history.versions.map(item => <option value={item.version} key={item.version}>Version {item.version} · {item.version_kind}{item.deleted_at ? " · Deleted" : ""}</option>)}</select></label>
          {!stage && <button className="button" disabled={!!busy} onClick={() => setReplace(history.versions[0])}>Register new version</button>}
        </div>
        <Status filing={selected}/>
        <dl className="document-fields document-facts">
          <div><dt>Original filename</dt><dd>{selected.display_filename ?? "Revoked"}</dd></div>
          <div><dt>Original size</dt><dd>{size(selected.byte_count)} · {selected.page_count} pages</dd></div>
          <div><dt>Fiscal period</dt><dd>{[selected.scope.fiscal_start, selected.scope.fiscal_end].filter(Boolean).join(" to ") || "Unknown"}</dd></div>
          <div><dt>Reporting scope</dt><dd>{[selected.scope.reporting_basis, selected.scope.currency].filter(Boolean).join(" · ") || "Unknown"}</dd></div>
          <div><dt>Uploaded</dt><dd>{new Date(selected.uploaded_at).toLocaleString()}</dd></div>
          <div><dt>SHA-256</dt><dd><details><summary><code>{selected.sha256.slice(0, 12)}…</code></summary><code>{selected.sha256}</code></details></dd></div>
        </dl>
        {selected.status === "registered" && selectedRoute &&
          <DocumentExtractionPanel key={selectedRoute + "/" + selected.scope.review + "/" + detail.events.length} route={selectedRoute} filingVersion={selected.version}/>}
        <h5>Publication history</h5>
        <ol className="document-list publication-list">{detail.events.map(item => <li key={item.event_id}>
          <div><strong>{item.action === "publish" ? "Publication" : item.action === "withdraw" ? "Withdrawal" : "Reinstatement"} #{item.event_id}</strong>
            <p>{item.reviewed ? "Reviewed" : "Review required"} · {item.channel} · Published {item.publication_date ?? "unknown"}</p>
            <p>Available {item.available_on ?? "unknown"} · Operative {item.effective_on ?? "unknown"}{item.corrects_event ? ` · Corrects #${item.corrects_event}` : ""}</p>
            {item.source && <p>{item.source}{item.receipt ? ` · ${item.receipt}` : ""}</p>}
          </div>
        </li>)}</ol>
        {selected.status === "registered" && <>
          {detail && selectedRoute && <ScopeReviewForm key={selectedRoute + "/" + selected.scope.review}
            route={selectedRoute} detail={detail} busy={!!busy} save={(event, generation) => revise(event, "scope", generation)}/>}
          <details className="document-review" key={`events-${selected.version}-${detail.events.length}`}>
            <summary>Record publication action or correction</summary>
            <form onSubmit={event => revise(event, "events")}>
              <div className="document-fields">
                <label>Action<select name="eventAction" aria-label="Action"><option value="publish">Publication</option><option value="withdraw">Withdrawal</option><option value="reinstate">Reinstatement</option></select></label>
                <label>Correct prior event<select name="corrects" aria-label="Correct prior event"><option value="">New evidence</option>{detail.events.map(item => <option key={item.event_id} value={item.event_id}>#{item.event_id} · {item.action}</option>)}</select></label>
                <label>Withdrawal being reversed<select name="withdrawal" aria-label="Withdrawal being reversed"><option value="">None</option>{detail.events.filter(item => item.action === "withdraw").map(item => <option key={item.event_id} value={item.event_id}>#{item.event_id}</option>)}</select></label>
              </div>
              <PublicationFields/>
              <label className="document-check"><input type="checkbox" name="confirmed" required/>I reviewed this action and its source.</label>
              <button className="button primary" disabled={!!busy}>Save publication evidence</button>
            </form>
          </details>
          <div className="document-inline">
            <a className="button" href={`${API}${selectedRoute}/original`}>Download original</a>
            <button className="button destructive" disabled={!!busy} onClick={() => {
              if (!window.confirm("Delete this registered version and revoke access to its original? Shared originals and backups may remain.")) return;
              action("Revoking document access…", async () => {
                const deleted = await request<Schema["DocumentDeletion"]>(`${selectedRoute}`, { method: "DELETE" });
                setDetail(undefined); setHistory(undefined); setOperative(undefined);
                setNotice(deleted.original === "cleanup_pending" ? "Access revoked. Original-file cleanup is pending."
                  : deleted.original === "retained_for_other_filing" ? "Access revoked. Another filing still references the original."
                  : "Access revoked and the stored original removed.");
                await Promise.all([refresh(), inspect(selected.series_id, selected.version)]);
              });
            }}>Delete version</button>
          </div>
        </>}
      </div>}
    </div>
  </section>;
}
