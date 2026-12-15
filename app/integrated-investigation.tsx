"use client";

import { useEffect, useState } from "react";
import { API, fixed, formatRatio, json, request } from "./api";
import type { components } from "./api.generated";

type Schema = components["schemas"];
type Scope = Schema["IntegratedScope"];
type Evidence = Schema["IntegratedEvidence"];
type Version = Schema["IntegratedReportVersion"];
type Claim = Schema["SynthesisClaim"];

const objectives = {
  audit_report_readback: "Auditor observations",
  disclosed_business_risks: "Disclosed business risks",
  management_highlights: "Management-reported highlights",
};

export function IntegratedPanel({ caseId, selection, reviewFinancial, reviewFiling }: {
  caseId: string; selection: Scope; reviewFinancial: () => void; reviewFiling: () => void;
}) {
  const base = "/api/cases/" + encodeURIComponent(caseId) + "/documents";
  const root = base + "/integrated";
  const [status, setStatus] = useState<Schema["IntegratedStatus"]>();
  const [filings, setFilings] = useState<Schema["FilingSeries"][]>([]);
  const [chosen, setChosen] = useState("");
  const [prepared, setPrepared] = useState<Evidence>();
  const [reconciliation, setReconciliation] = useState<Schema["FiscalReconciliation"]>();
  const [preview, setPreview] = useState<Schema["IntegratedPreview"]>();
  const [consent, setConsent] = useState(false);
  const [regenerate, setRegenerate] = useState(false);
  const [storeDraft, setStoreDraft] = useState(false);
  const [saved, setSaved] = useState<Version>();
  const [transient, setTransient] = useState<Schema["SynthesisResult"]>();
  const [history, setHistory] = useState<Schema["IntegratedReportSummary"][]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [exportConfirmed, setExportConfirmed] = useState(false);

  useEffect(() => {
    let active = true;
    request<Schema["IntegratedStatus"]>(root + "/status").then(async config => {
      if (!active) return;
      setStatus(config);
      if (config.storage_available) {
        const items = await request<Schema["IntegratedReportSummary"][]>(root + "/reports");
        if (active) setHistory(items);
      }
    }).catch(reason => { if (active) setError(reason.message); });
    if (!selection.synthetic) {
      request<Schema["DocumentPage"]>(base).then(page => { if (active) setFilings(page.filings); })
        .catch(reason => { if (active) setError(reason.message); });
    }
    return () => { active = false; };
  }, [root, base, selection.synthetic]);

  const filing = filings.find(item => item.series_id === chosen);
  const scope: Scope = filing
    ? { ...selection, filing: { series_id: filing.series_id, version: filing.latest_registered.version } }
    : selection;
  const evidence = saved ? saved.evidence : transient?.evidence ?? prepared;
  const claims = saved ? saved.claims : transient?.claims;
  const mode = saved?.mode ?? transient?.mode ?? "source_only";

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try { await action(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "The investigation could not be completed."); }
    finally { setBusy(false); }
  }

  async function openSaved(item: Version) {
    setSaved(item);
    setPrepared(undefined);
    setPreview(undefined);
    setTransient(undefined);
    setConsent(false);
    setExportConfirmed(false);
    if (item.delivery === "created" || item.delivery === "reused") {
      setNotice(item.delivery === "created" ? "Report version saved." : "Exact saved report reused.");
      setHistory(await request(root + "/reports"));
    }
  }

  async function prepare(financialOnly = false) {
    setSaved(undefined);
    setPrepared(undefined);
    setTransient(undefined);
    setPreview(undefined);
    setConsent(false);
    setRegenerate(false);
    setReconciliation(undefined);
    if (scope.filing && !financialOnly) {
      const review = await request<Schema["FiscalReconciliation"]>(root + "/reconcile", json("POST", scope));
      setReconciliation(review);
      if (review.state !== "compatible") return;
    }
    setPrepared(await request(root + "/prepare", json("POST", financialOnly ? selection : scope)));
  }

  async function previewRequest() {
    if (!evidence) return;
    setConsent(false);
    setRegenerate(false);
    setStoreDraft(false);
    const packet = await request<Schema["IntegratedPreview"]>(root + "/synthesis/preview", json("POST", evidence.scope));
    if (packet.fingerprint !== evidence.fingerprint) throw new Error("The evidence changed. Prepare a fresh investigation.");
    setPreview(packet);
  }

  async function send() {
    if (!preview || !consent) return;
    const { approval_id, request_id, body_sha256, fingerprint } = preview;
    setPreview(undefined);
    setConsent(false);
    const outcome = await request<Schema["SynthesisResponse"]>(root + "/synthesis", json("POST", {
      approval_id, request_id, body_sha256, fingerprint, confirmed: true, source_use_permitted: true,
      data_use_and_retention_acknowledged: true, account_limits_verified: true, regenerate, store_draft: storeDraft,
    }));
    if (outcome.saved) await openSaved(outcome.saved);
    else {
      setSaved(undefined);
      setTransient(outcome.synthesis ?? undefined);
    }
  }

  async function download() {
    if (!saved || !exportConfirmed) return;
    const response = await fetch(API + root + "/reports/" + saved.report.id + "/pdf", json("POST", { confirmed: true }));
    if (!response.ok) throw new Error("The report could not be exported. Reopen it to verify current access.");
    const url = URL.createObjectURL(await response.blob());
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "finforensics-" + saved.report.id + ".pdf";
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <section className="method-stack" aria-label="Integrated investigation">
    <section className="ui-card" aria-label="Investigation scope">
      <h2>Integrated investigation</h2>
      <p>FY {selection.start}–{selection.end}. The selected financial series supplies deterministic evidence.
        Choose a reviewed filing for compatible documentary evidence.</p>
      {!selection.synthetic && <p>Filing inspection uses reviewed uploads without assuming when they became public. Use the historical controls in Documents to check availability at a past date.</p>}
      {!selection.synthetic && <label className="ui-field">Documentary filing <select aria-label="Documentary filing" value={chosen} disabled={busy} onChange={event => {
        setChosen(event.target.value); setPrepared(undefined); setSaved(undefined); setPreview(undefined); setTransient(undefined);
        setReconciliation(undefined); setError(""); setNotice(""); setConsent(false);
      }}>
        <option value="">Financial evidence only</option>
        {filings.filter(item => item.latest_registered.extraction_status === "active").map(item =>
          <option key={item.series_id} value={item.series_id}>{item.label} · v{item.latest_registered.version}</option>)}
      </select></label>}
      <div className="ui-action-row">
        <button className="button primary" disabled={busy} onClick={() => void run(() => prepare())}>Prepare integrated evidence</button>
        {filing && <button className="button outline" disabled={busy} onClick={() => void run(() => prepare(true))}>Continue with financial evidence only</button>}
      </div>
      {status && !status.storage_available && <p className="status-note">Report storage and PDF export require the authorized SQLite v8 migration.</p>}
    </section>
    {busy && <p className="status-note" role="status">Working on the investigation…</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    {notice && <p className="status-note" role="status">{notice}</p>}
    {reconciliation && reconciliation.state !== "compatible" && <section className="ui-card" aria-label="Fiscal period reconciliation">
      <h3>Review source compatibility</h3>
      <p role="status">{reconciliation.message}</p>
      <dl className="document-fields document-facts">
        <div><dt>Saved financial series</dt><dd>FY {reconciliation.fiscal_year} · {reconciliation.financial_series}</dd>
          <dd>{reconciliation.fiscal_start ?? "Start unknown"} to {reconciliation.fiscal_end ?? "End unknown"}</dd>
          <dd>{reconciliation.financial_source}{reconciliation.restated ? " · Restated or revised" : ""}</dd></div>
        <div><dt>Reviewed filing · v{reconciliation.filing_version}</dt><dd>{reconciliation.issuer.legal_name}</dd>
          <dd>{reconciliation.filing_scope.fiscal_start ?? "Start unknown"} to {reconciliation.filing_scope.fiscal_end ?? "End unknown"}</dd>
          <dd>{reconciliation.filing_scope.reporting_basis ?? "Basis unknown"} · {reconciliation.filing_scope.currency ?? "Currency unknown"}</dd></div>
      </dl>
      {reconciliation.state === "financial_dates_missing" && <p>Review the workbook's period headers, audited comparative figures and filing locators against the current revision. Record the reviewer, decision and source reference before entering dates. For cases requiring independent approval, obtain it separately.</p>}
      <div className="ui-action-row">
        {reconciliation.state === "financial_dates_missing" && <button className="button outline" onClick={reviewFinancial}>Edit financial period after review</button>}
        <button className="button outline" onClick={reviewFiling}>Review filing metadata in Documents</button>
      </div>
    </section>}
    {saved && <div className="status-note">
      <p>Report version {saved.report.version} · {saved.report.state === "current" ? "Current" :
        saved.report.state === "stale_or_withheld" ? "Stale or withheld" : saved.report.state.replaceAll("_", " ")}</p>
      <details><summary>Report identifier</summary><code>{saved.report.id}</code></details>
    </div>}
    {evidence && <>
      <article className="ui-card">
        <h3>{evidence.state === "integrated" ? "Integrated evidence" :
          evidence.state === "financial_only" ? "Financial evidence only" : "Insufficient documentary evidence"}</h3>
        <p>{evidence.financial.company} · {evidence.financial.basis} · {evidence.financial.currency}</p>
        <p>{mode === "source_only" ? "Source-only" :
          mode === "source_only_fallback" ? "Source-only fallback. The synthesis was withheld." :
          mode === "injected_review_required" ? "Injected synthesis · review required" : "Hosted synthesis · review required"}</p>
        {transient?.reason && <p>{transient.reason.replaceAll("_", " ")}</p>}
        {(saved?.usage ?? transient?.usage)?.total_tokens != null &&
          <p>Provider usage: {(saved?.usage ?? transient?.usage)?.total_tokens} tokens</p>}
        <ul>{evidence.limitations.map(item => <li key={item}>{item}</li>)}</ul>
      </article>
      <article className="ui-card">
        <h3>D1 · Quantitative evidence</h3>
        <p>{evidence.findings.executive_summary.text} <small>[{evidence.findings.executive_summary.evidence_ids.join(", ")}]</small></p>
        {Object.entries(evidence.findings).filter(([, value]) => Array.isArray(value) && value.length > 0).map(([name, value]) =>
          <details className="document-review" key={name}><summary>{name.replaceAll("_", " ")}</summary>
            {(value as Schema["CitedFinding"][]).map((item, index) =>
              <p key={index}>{item.text} <small>[{item.evidence_ids.join(", ")}]</small></p>)}
          </details>)}
        <details className="document-review"><summary>Financial facts and citations</summary>
          {evidence.financial.facts.map(fact => <div key={fact.id}><p><strong>{fact.id}</strong> · {fact.label} ·
            {" "}{fact.value == null ? "Unavailable" : fact.unit === "crores" ? formatRatio(fact.value, fact.unit) + " " + evidence.financial.currency
              : fact.unit === "KS D" || !fact.unit ? fixed(fact.value, 5) : formatRatio(fact.value, fact.unit)}
            {fact.note && <small> · {fact.note}</small>}</p>
            {fact.sources?.map((source, index) => <p key={index}><small>FY {source.year} · {source.file} ·
              {" "}{source.sheet}!{source.cell} · {source.unit}</small></p>)}</div>)}
        </details>
      </article>
      {evidence.documents.map(document => <article key={document.objective} className="ui-card">
        <h3>D3 · {objectives[document.objective ?? "audit_report_readback"]}</h3>
        <p>{document.coverage.chunks} eligible chunks · {document.observations.length} attributable excerpts</p>
        {document.limitations.map(item => <p key={item}>{item}</p>)}
        {document.observations.map(item => <details className="document-review" key={item.observation_id}>
          <summary>{item.summary_label}</summary>
          <blockquote className="source-excerpt">{item.passage.text}</blockquote>
          <p className="evidence-reference">Evidence {item.observation_id}</p>
          <ul>{item.passage.spans.map((span, index) => <li key={index}>
            Physical page {span.page} · native offsets {span.start}–{span.end}
          </li>)}</ul>
        </details>)}
      </article>)}
      {claims?.map((claim, index) => <article className="ui-card" key={index}>
        <h3>Analytical lead {index + 1} · review required</h3>
        {claim ? <>
          <p>{claim.text}</p><p className="evidence-reference">{claim.kind.replaceAll("_", " ")} ·
            {" "}{claim.relation.replaceAll("_", " ")} · {claim.evidence_ids.join(", ")}</p>
          {saved && <ReviewForm claim={claim} busy={busy} submit={(review) => run(async () => openSaved(
            await request(root + "/reports/" + saved.report.id + "/reviews", json("POST", { ...review, claim_index: index, confirmed: true }))))}/>}
        </> : <p>This lead is withheld following operator review.</p>}
        {saved?.reviews?.filter(review => review.claim_index === index).map(review => <p key={review.review_id}>
          {review.reviewer} · {review.decision.replaceAll("_", " ")} · {review.rationale} · {review.reviewed_at}
          {!!review.contrary_ids.length && <> · Contrary evidence {review.contrary_ids.join(" ")}</>}
        </p>)}
      </article>)}
      <section className="ui-card" aria-label="Report actions and hosted synthesis">
        <h3>Report actions</h3>
        <div className="ui-action-row">
        {status?.storage_available && mode === "source_only" && <button className="button" disabled={busy}
          onClick={() => void run(async () => openSaved(await request(root + "/reports", json("POST", {
            scope: evidence.scope, fingerprint: evidence.fingerprint, confirmed: true, regenerate: !!saved,
          }))))}>{saved ? "Save a new source-only version" : "Save source-only report"}</button>}
        {status?.hosted_enabled && evidence.state === "integrated" &&
          <button className="button" disabled={busy} onClick={() => void run(previewRequest)}>Preview hosted synthesis</button>}
        </div>
        {!status?.hosted_enabled && <p>Hosted integrated synthesis is disabled.</p>}
      </section>
    </>}
    {preview && <article className="ui-card">
      <h3>Exact hosted request for approval</h3>
      <p>Groq · openai/gpt-oss-20b · strict schema · low reasoning · one attempt · {preview.timeout_seconds}s timeout</p>
      <p>{preview.budget.estimated_input_tokens} estimated input tokens · {preview.budget.completion_budget} completion cap</p>
      <p className="evidence-reference">SHA-256 {preview.body_sha256}</p>
      <details className="document-review" open><summary>Exact outbound JSON</summary><pre className="document-native-text">{preview.outbound_json}</pre></details>
      <label className="checkbox"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)}/>
        {" "}I authorize this exact payload, confirm source-use clearance and account limits, and accept Groq data use and retention.</label>
      {status?.storage_available && <label className="checkbox"><input type="checkbox" checked={storeDraft} onChange={event => setStoreDraft(event.target.checked)}/>
        {" "}Retain the generated draft and its evidence bindings locally.</label>}
      {saved && <label className="checkbox"><input type="checkbox" checked={regenerate} onChange={event => setRegenerate(event.target.checked)}/>
        {" "}Generate a new immutable version instead of reusing an exact report.</label>}
      <div className="ui-action-row"><button className="button primary" disabled={!consent || busy} onClick={() => void run(send)}>Authorize one request</button></div>
    </article>}
    {saved?.report.state === "current" && <section className="ui-card" aria-label="Report export">
      <h3>Report export</h3>
      <label className="checkbox"><input type="checkbox" checked={exportConfirmed} onChange={event => setExportConfirmed(event.target.checked)}/>
        {" "}I have permission to export the saved financial information and source locators.</label>
      <div className="ui-action-row"><button className="button primary" disabled={!exportConfirmed || busy} onClick={() => void run(download)}>Download report PDF</button></div>
      <details className="document-review"><summary>Manage saved content</summary><p>Erasure removes the saved draft and reviews from application access.</p>
        <button className="button destructive" disabled={busy} onClick={() => {
          if (!window.confirm("Erase this saved report content and its review history?")) return;
          void run(async () => {
            await openSaved(await request(root + "/reports/" + saved.report.id + "/erase", json("POST", {confirmed: true})));
            setHistory(await request(root + "/reports"));
          });
        }}>Erase saved content</button>
      </details>
    </section>}
    {status?.storage_available && <section className="ui-card" aria-label="Integrated report history">
      <h3>Integrated report history</h3>
      {history.length === 0 && <p>No saved versions.</p>}
      <ul className="document-list">{history.map(item => <li key={item.id}><button className="button outline" disabled={busy}
        onClick={() => void run(async () => openSaved(await request(root + "/reports/" + item.id)))}>
        Open · {item.created_at} · v{item.version}{item.state === "erased" ? " · erased" : ""}
      </button></li>)}</ul>
      {history.length > 0 && history.length % 20 === 0 && <button className="button" disabled={busy} onClick={() => void run(async () => {
        const older = await request<Schema["IntegratedReportSummary"][]>(root + "/reports?before=" + history.at(-1)?.id);
        if (older.length === 0) setNotice("No older versions.");
        else setHistory([...history, ...older]);
      })}>Load older versions</button>}
    </section>}
  </section>;
}

function ReviewForm({ claim, busy, submit }: { claim: Claim; busy: boolean; submit: (review: object) => Promise<void> }) {
  return <details className="ui-disclosure"><summary>Record operator review</summary>
    <form className="form-stack ui-disclosure-body" onSubmit={event => {
      event.preventDefault();
      const values = new FormData(event.currentTarget);
      const decision = values.get("decision");
      const contrary = String(values.get("contrary")).split(/\s+/).filter(Boolean);
      void submit({ decision, reviewer: values.get("reviewer"), rationale: values.get("rationale"),
        supporting_ids: decision === "source_checked" ? claim.evidence_ids : [], contrary_ids: contrary });
    }}>
      <label>Decision <select name="decision"><option value="source_checked">Source checked</option>
        <option value="insufficient">Insufficient evidence</option><option value="rejected">Rejected</option></select></label>
      <label>Reviewer name <input name="reviewer" required maxLength={80}/></label>
      <label>Rationale <input name="rationale" required maxLength={500}/></label>
      <label>Contrary evidence IDs (optional) <input name="contrary"/></label>
      <div className="ui-action-row"><button className="button primary" disabled={busy}>Save operator review</button></div>
    </form>
  </details>;
}
