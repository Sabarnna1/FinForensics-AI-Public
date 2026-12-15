"use client";

import { useEffect, useRef, useState } from "react";
import { API, json, request } from "./api";
import type { components } from "./api.generated";

type Contract = components["schemas"];
type Report = Contract["InvestigationReport"];
type Observation = Contract["DocumentaryObservation"];
type Review = Contract["InvestigationReview"];
type Scope = Contract["InvestigationRequest"];

const objectives: Record<Scope["objective"], string> = {
  audit_report_readback: "Auditor report readback",
  disclosed_business_risks: "Disclosed business risks",
  management_highlights: "Management-reported highlights",
};

const statementForms: Record<Contract["BusinessDisclosure"]["statement_form"], string> = {
  reported_development: "Reported development", management_forecast: "Management forecast",
  reported_counterevidence: "Reported counterevidence", reported_mitigation: "Reported mitigation",
  conditional_scenario: "Conditional scenario", mixed_or_unclear: "Mixed or unclear timing",
  possible_future_risk: "Possible future risk", historical_disclosure: "Historical disclosure",
  reported_adverse_event: "Reported adverse event", current_disclosure: "Current disclosure",
};

const reasons: Record<Review["rationale"], string> = {
  source_and_qualifications_checked: "Source, scope and qualifications checked",
  scope_or_attribution_uncertain: "Scope or attribution uncertain",
  text_incomplete: "Text incomplete",
  conflicting_evidence: "Conflicting evidence",
  irrelevant: "Irrelevant to this objective",
};

function ReviewForm({ observation, observations, busy, onReview }: {
  observation: Observation;
  observations: Observation[];
  busy: boolean;
  onReview: (decision: Omit<Review, "packet_id">) => void;
}) {
  const [decision, setDecision] = useState<Review["decision"]>("reviewed");
  const [rationale, setRationale] = useState<Review["rationale"]>("source_and_qualifications_checked");

  return <details className="document-review">
    <summary>Review this attributed passage</summary>
    <form onSubmit={event => {
      event.preventDefault();
      const fields = new FormData(event.currentTarget);
      if (fields.get("confirmed") !== "on") return;
      onReview({ confirmed: true, decision, rationale, contrary_ids: fields.getAll("contrary").map(String) });
      event.currentTarget.reset();
    }}>
      <label>Decision<select aria-label="Decision" value={decision} onChange={event => {
        const next = event.target.value as Review["decision"];
        setDecision(next);
        setRationale(next === "reviewed" ? "source_and_qualifications_checked" : "text_incomplete");
      }}><option value="reviewed">Reviewed source observation</option><option value="rejected">Rejected</option>
        <option value="insufficient">Insufficient evidence</option></select></label>
      <label>Review rationale<select aria-label="Review rationale" value={rationale} onChange={event => setRationale(event.target.value as Review["rationale"])}>
        {(Object.keys(reasons) as Review["rationale"][]).filter(key => (key === "source_and_qualifications_checked") ===
          (decision === "reviewed")).map(key => <option key={key} value={key}>{reasons[key]}</option>)}
      </select></label>
      <fieldset><legend>Counterevidence or qualifications you reviewed</legend>
        {observations.filter(other => other.observation_id !== observation.observation_id).map(other =>
          <label className="document-check" key={other.observation_id}><input type="checkbox" name="contrary" value={other.observation_id}/>
            {other.summary_label} · passage {other.passage.ordinal}</label>)}
      </fieldset>
      <label className="document-check"><input type="checkbox" name="confirmed" required/>I checked the cited source and relevant qualifications.</label>
      <button className="button primary" disabled={busy}>Record passage review</button>
    </form>
  </details>;
}

export function DocumentInvestigationPanel({ route, version, active }: { route: string; version: number; active: boolean }) {
  const series = route.slice(0, route.lastIndexOf("/versions/"));
  const endpoint = series + "/investigations";
  const storageKey = "document-investigation:" + route;
  const [report, setReport] = useState<Report>();
  const [hosted, setHosted] = useState<Contract["DocumentaryHostedPreview"]>();
  const [basis, setBasis] = useState<Scope["reporting_basis"]>("Standalone");
  const [objective, setObjective] = useState<Scope["objective"]>("audit_report_readback");
  const [mode, setMode] = useState<Scope["mode"]>("filing_inspection");
  const [generation, setGeneration] = useState<Scope["generation"]>("source_only");
  const [cutoff, setCutoff] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [page, setPage] = useState<{ id: string; text: string }>();
  const pending = useRef<AbortController | null>(null);

  function clear() {
    pending.current?.abort();
    setReport(undefined);
    setHosted(undefined);
    setPage(undefined);
    setError("");
    setBusy(false);
    sessionStorage.removeItem(storageKey);
  }

  useEffect(() => {
    async function recheck() {
      const id = sessionStorage.getItem(storageKey);
      if (!id || pending.current || document.visibilityState !== "visible") return;
      const controller = new AbortController();
      pending.current = controller;
      try {
        const value = await request<Report>(endpoint + "/" + id, { signal: controller.signal });
        if (!controller.signal.aborted) {
          setReport(value);
          setObjective(value.objective ?? "audit_report_readback");
          if (value.scope.reporting_basis !== "Issuer") setBasis(value.scope.reporting_basis);
          setMode(value.scope.mode);
          setCutoff(value.scope.effective_cutoff ?? "");
        }
      } catch {
        if (!controller.signal.aborted) {
          sessionStorage.removeItem(storageKey);
          setReport(undefined);
          setHosted(undefined);
          setPage(undefined);
          setError("The investigation expired or its source changed. Generate a fresh draft.");
        }
      } finally {
        if (pending.current === controller) pending.current = null;
      }
    }
    void recheck();
    const timer = window.setInterval(() => void recheck(), 8000);
    return () => { window.clearInterval(timer); pending.current?.abort(); pending.current = null; };
  }, [endpoint, storageKey]);

  async function run(action: (signal: AbortSignal) => Promise<void>) {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    setError("");
    setBusy(true);
    try {
      await action(controller.signal);
    } catch (failure) {
      if (!controller.signal.aborted) {
        sessionStorage.removeItem(storageKey);
        setReport(undefined);
        setHosted(undefined);
        setPage(undefined);
        setError(failure instanceof Error ? failure.message : "The source could not be verified.");
      }
    } finally {
      if (pending.current === controller) { pending.current = null; setBusy(false); }
    }
  }

  async function openPage(observation: Observation) {
    if (!report?.report_id) return;
    const current = report;
    const id = report.report_id;
    await run(async signal => {
      const checked = await request<Report>(endpoint + "/" + id, { signal });
      const verified = checked.observations.find(item => item.observation_id === observation.observation_id);
      const span = verified?.passage.spans[0];
      if (!verified || !span || checked.packet_id !== current.packet_id) throw new Error("The source changed.");
      const original = series + "/versions/" + checked.source.version;
      const nativePage = await request<Contract["ExtractionPage"]>(
        original + "/extractions/" + checked.source.generation_id + "/pages/" + span.page, { signal });
      if (nativePage.sha256 !== checked.source.original_sha256 || nativePage.content_sha256 !== span.page_sha256 ||
        Array.from(nativePage.text ?? "").slice(span.start, span.end).join("") !== verified.passage.text) {
        throw new Error("The native page did not reproduce this passage.");
      }
      const final = await request<Report>(endpoint + "/" + id, { signal });
      if (final.packet_id !== checked.packet_id) throw new Error("The source changed.");
      if (!signal.aborted) setPage({ id: verified.observation_id, text: nativePage.text ?? "" });
    });
  }

  const scope: Scope = { mode, reporting_basis: objective === "audit_report_readback" ? basis : "Issuer", objective, generation,
    ...(mode === "filing_inspection" ? { version } : mode === "historical" ? { cutoff } : {}) };
  const reportObjective = report?.objective ?? "audit_report_readback";
  const coveredSections = report?.covered_sections ?? [];

  return <details className="document-review" aria-label="Documentary investigation">
    <summary>Documentary investigation</summary>
    <div className="document-card" style={{ minWidth: 0, overflowWrap: "anywhere" }}>
      <p>{objectives[objective]} · Regulatory context withheld{!report?.hosted_preview.transmission_enabled && " · Hosted inference unavailable"}</p>
      <p>Review and activate native extraction, generate document structure, then prepare search passages in lexical mode.</p>
      <form className="document-inline" onSubmit={event => {
        event.preventDefault();
        clear();
        void run(async signal => {
          const value = await request<Report>(endpoint, { ...json("POST", scope), signal });
          if (signal.aborted) return;
          if (value.report_id) sessionStorage.setItem(storageKey, value.report_id);
          setReport(value);
        });
      }}>
        <label>Investigation objective<select aria-label="Investigation objective" value={objective}
          onChange={event => { clear(); setObjective(event.target.value as Scope["objective"]); }}>
          {Object.entries(objectives).map(([id, label]) => <option value={id} key={id}>{label}</option>)}</select></label>
        {objective === "audit_report_readback" && <label>Reporting basis<select aria-label="Reporting basis" value={basis} onChange={event => { clear(); setBasis(event.target.value as Scope["reporting_basis"]); }}>
          <option>Standalone</option><option>Consolidated</option></select></label>}
        <label>Investigation scope<select aria-label="Investigation scope" value={mode} onChange={event => { clear(); setMode(event.target.value as Scope["mode"]); }}>
          <option value="filing_inspection">Filing inspection</option><option value="current_operative">Current operative</option>
          <option value="historical">Verified historical cutoff</option></select></label>
        {mode === "historical" && <label>Cutoff<input type="date" value={cutoff} required onChange={event => { clear(); setCutoff(event.target.value); }}/></label>}
        <label>Preparation<select aria-label="Preparation" value={generation} onChange={event => { clear(); setGeneration(event.target.value as Scope["generation"]); }}>
          <option value="source_only">Offline source-only draft</option><option value="mock">Mock evidence selection</option></select></label>
        <button className="button primary" disabled={busy || (!active && mode === "filing_inspection")}>Generate source draft</button>
      </form>
      {busy && <p className="status-note" role="status">Verifying documentary evidence…</p>}
      {error && <p className="error-banner" role="alert">{error}</p>}
      {report && <>
        <h4>{report.state === "insufficient_evidence" ? "Insufficient evidence" :
          reportObjective === "audit_report_readback" ? "Auditor report source draft" : objectives[reportObjective] + " source draft"}</h4>
        <p>{report.scope.issuer_name} · {report.scope.reporting_basis} · Filing v{report.source.version} · {report.scope.fiscal_end ?? "Fiscal end unknown"}
          {report.scope.effective_cutoff ? " · Operative at " + report.scope.effective_cutoff : " · Filing inspection only"}</p>
        <p>{({ mock: "Mock selection · no hosted inference", mock_withheld: "Mock selection withheld · offline source-only fallback",
          hosted: "Hosted Groq selection · independent claim review pending", hosted_withheld: "Hosted selection withheld · source-only fallback",
          offline_source_only: "Deterministic source readback" })[report.provider_state]} · {report.coverage.pages_considered} physical pages considered · {report.coverage.withheld_table_page_count} table or grid pages withheld</p>
        {report.hosted_outcome && <p>Approved request <code>{report.hosted_outcome.request_id}</code>
          {report.hosted_outcome.usage?.total_tokens != null && <> · {report.hosted_outcome.usage.total_tokens} actual total tokens</>}
          {report.hosted_outcome.error_code && <> · {report.hosted_outcome.error_code.replaceAll("_", " ")}. Prepare a fresh approval to try again.</>}
          {report.hosted_outcome.cooldown_seconds != null && <> · Cooldown at response {report.hosted_outcome.cooldown_seconds}s</>}
        </p>}
        <ul>{report.limitations.map(limit => <li key={limit}>{limit}</li>)}</ul>
        {reportObjective !== "audit_report_readback" && <p>Prepared sections in scope · {coveredSections.length ?
          coveredSections.map(section => section.replaceAll("_", " ")).join(", ") : "Unavailable"}</p>}
        <p>Passage reviews last for this server session and expire after 20 minutes. Review supporting passages and qualifications together.</p>
        <details><summary>Hosted request preview</summary>
          <p>{report.hosted_preview.provider} · {report.hosted_preview.model} · {report.hosted_preview.candidate_ids.length} exact passages · {report.hosted_preview.estimated_input_tokens} estimated input tokens.</p>
          <p>Documentary provider acceptance pending. {report.hosted_preview.transmission_enabled ?
            "Consent required for each live request." : "Hosted inference unavailable. Source-only and mock modes remain available."}</p>
          <code>{report.hosted_preview.packet_id}</code>
          {report.report_id && report.hosted_preview.transmission_enabled && <div>
            <button type="button" className="button" disabled={busy} onClick={() => {
              const id = report.report_id;
              void run(async signal => {
                const preview = await request<Contract["DocumentaryHostedPreview"]>(endpoint + "/" + id + "/hosted/preview", { method: "POST", signal });
                if (!signal.aborted) setHosted(preview);
              });
            }}>Prepare exact outbound preview</button>
            {hosted && <form className="document-card" key={hosted.approval_id} onSubmit={event => {
              event.preventDefault();
              const id = report.report_id;
              const approved = hosted;
              setHosted(undefined);
              void run(async signal => {
                const value = await request<Report>(endpoint + "/" + id + "/hosted", { ...json("POST", {
                  approval_id: approved.approval_id, request_id: approved.request_id, body_sha256: approved.body_sha256,
                  confirmed: true, source_use_permitted: true, data_use_and_retention_acknowledged: true, account_limits_verified: true,
                }), signal });
                if (signal.aborted) return;
                if (value.report_id) sessionStorage.setItem(storageKey, value.report_id);
                setReport(value);
                setPage(undefined);
              });
            }}>
              <p>{report.scope.issuer_name} · {report.scope.reporting_basis} · {report.scope.fiscal_end} · {objectives[hosted.purpose ?? reportObjective]}</p>
              <p>{hosted.provider} · {hosted.model} · {hosted.response_mode} · {hosted.reasoning_effort} reasoning</p>
              <p>{hosted.budget.estimated_input_tokens} estimated input + {hosted.budget.completion_budget} completion tokens ·
                {" "}{hosted.maximum_attempts} attempt · {hosted.timeout_seconds}s timeout · preview valid for up to {hosted.expires_in_seconds}s</p>
              <p>Packet <code>{hosted.packet_id}</code> · Request <code>{hosted.request_id}</code> · Body SHA-256 <code>{hosted.body_sha256}</code></p>
              <pre className="document-native-text" aria-label="Exact outbound JSON">{hosted.outbound_json}</pre>
              <label className="document-check"><input type="checkbox" required/>I verified permission to send these exact source excerpts to Groq for this purpose.</label>
              <label className="document-check"><input type="checkbox" required/>I checked the configured account’s current allowance and applicable costs.</label>
              <label className="document-check"><input type="checkbox" required/>I reviewed and accept the applicable data-use and retention conditions.</label>
              <p><a href="https://console.groq.com/docs/your-data" target="_blank" rel="noreferrer">Review Groq data controls</a></p>
              <label className="document-check"><input type="checkbox" required/>I approve one transmission of this exact request.</label>
              <button className="button primary" disabled={busy}>Send one approved Groq request</button>
            </form>}
          </div>}
        </details>
        {report.observations.map(observation => <article className="document-card" key={observation.observation_id}
          id={"documentary-" + observation.observation_id}>
          <h5>{observation.summary_label} · passage {observation.passage.ordinal}</h5>
          <p>{observation.business ? "Issuer disclosure" : "Auditor report"} · Physical page {observation.passage.spans[0]?.page} · {observation.review?.decision ?? "Review required"}
            {report.preferred_ids.includes(observation.observation_id) ?
              report.provider_state === "hosted" ? " · Groq-selected for attention" : " · Mock-selected for attention" : ""}</p>
          {observation.business && <p>{statementForms[observation.business.statement_form]}
            {observation.business.explicit_impact && " · Explicit impact wording in source"}
            {report.preferred_ids.includes(observation.observation_id) &&
              ` · Selection rank ${report.preferred_ids.indexOf(observation.observation_id) + 1}`}</p>}
          <blockquote className="source-excerpt">{observation.passage.text}</blockquote>
          <details><summary>Exact citation binding</summary>
            <p>Issuer {report.source.issuer_id} · Original {report.source.original_sha256} · Generation {report.source.generation_id} · Manifest {report.source.manifest_sha256}</p>
            <p>Structure {report.source.structure_binding} · Corpus {report.corpus_id} · Chunk {observation.passage.chunk_id} · Content {observation.passage.content_sha256}</p>
            {observation.passage.spans.map(span => <p key={span.page}>Physical page {span.page} · [{span.start}, {span.end}) · {span.page_sha256}</p>)}
            <a className="button" href={API + series + "/versions/" + report.source.version + "/original"}>Download verified original</a>
          </details>
          <button className="button" disabled={busy} onClick={() => void openPage(observation)}>Verify exact native page</button>
          {page?.id === observation.observation_id && <pre className="document-native-text">{page.text}</pre>}
          {observation.review && <p>{reasons[observation.review.rationale as Review["rationale"]]} · {observation.review.contrary_ids.length} qualification links</p>}
          {!!observation.review?.contrary_ids.length && <ul>
            {report.observations.filter(other => observation.review?.contrary_ids.includes(other.observation_id)).map(other =>
              <li key={other.observation_id}><a href={"#documentary-" + other.observation_id}>
                {other.summary_label} · passage {other.passage.ordinal}
              </a></li>)}
          </ul>}
          <ReviewForm observation={observation} observations={report.observations} busy={busy} onReview={review => {
            if (!report.report_id) return;
            const current = report;
            void run(async signal => {
              const path = endpoint + "/" + current.report_id + "/observations/" + observation.observation_id + "/review";
              const value = await request<Report>(path, { ...json("POST", { ...review, packet_id: current.packet_id }), signal });
              if (!signal.aborted) setReport(value);
            });
          }}/>
        </article>)}
      </>}
    </div>
  </details>;
}
