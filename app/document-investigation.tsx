"use client";

import { useEffect, useRef, useState } from "react";
import { API, json, request } from "./api";
import type { components } from "./api.generated";

type Contract = components["schemas"];
type Report = Contract["InvestigationReport"];
type Observation = Contract["DocumentaryObservation"];
type Review = Contract["InvestigationReview"];
type Scope = Contract["InvestigationRequest"];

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
      <button className="button" disabled={busy}>Record passage review</button>
    </form>
  </details>;
}

export function DocumentInvestigationPanel({ route, version, active }: { route: string; version: number; active: boolean }) {
  const series = route.slice(0, route.lastIndexOf("/versions/"));
  const endpoint = series + "/investigations";
  const storageKey = "document-investigation:" + route;
  const [report, setReport] = useState<Report>();
  const [basis, setBasis] = useState<Scope["reporting_basis"]>("Standalone");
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
        if (!controller.signal.aborted) setReport(value);
      } catch {
        if (!controller.signal.aborted) {
          sessionStorage.removeItem(storageKey);
          setReport(undefined);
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

  const scope: Scope = { mode, reporting_basis: basis, objective: "audit_report_readback", generation,
    ...(mode === "filing_inspection" ? { version } : mode === "historical" ? { cutoff } : {}) };

  return <details className="document-review" aria-label="Documentary investigation">
    <summary>Documentary investigation</summary>
    <div className="document-card" style={{ minWidth: 0, overflowWrap: "anywhere" }}>
      <p>Auditor report readback · Regulatory context withheld · Hosted inference unavailable</p>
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
        <label>Reporting basis<select aria-label="Reporting basis" value={basis} onChange={event => { clear(); setBasis(event.target.value as Scope["reporting_basis"]); }}>
          <option>Standalone</option><option>Consolidated</option></select></label>
        <label>Investigation scope<select aria-label="Investigation scope" value={mode} onChange={event => { clear(); setMode(event.target.value as Scope["mode"]); }}>
          <option value="filing_inspection">Filing inspection</option><option value="current_operative">Current operative</option>
          <option value="historical">Verified historical cutoff</option></select></label>
        {mode === "historical" && <label>Cutoff<input type="date" value={cutoff} required onChange={event => { clear(); setCutoff(event.target.value); }}/></label>}
        <label>Preparation<select aria-label="Preparation" value={generation} onChange={event => { clear(); setGeneration(event.target.value as Scope["generation"]); }}>
          <option value="source_only">Offline source-only draft</option><option value="mock">Mock evidence selection</option></select></label>
        <button className="button" disabled={busy || (!active && mode === "filing_inspection")}>Generate source draft</button>
      </form>
      {busy && <p role="status">Verifying documentary evidence…</p>}
      {error && <p className="error-banner" role="alert">{error}</p>}
      {report && <>
        <h4>{report.state === "insufficient_evidence" ? "Insufficient evidence" : "Auditor report source draft"}</h4>
        <p>{report.scope.issuer_name} · {report.scope.reporting_basis} · Filing v{report.source.version} · {report.scope.fiscal_end ?? "Fiscal end unknown"}
          {report.scope.effective_cutoff ? " · Operative at " + report.scope.effective_cutoff : " · Filing inspection only"}</p>
        <p>{report.provider_state === "mock" ? "Mock selection · no hosted inference" : report.provider_state === "mock_withheld" ?
          "Mock selection withheld · offline source-only fallback" : "Deterministic source readback"} · {report.coverage.pages_considered} physical pages considered · {report.coverage.withheld_table_page_count} table or grid pages withheld</p>
        <ul>{report.limitations.map(limit => <li key={limit}>{limit}</li>)}</ul>
        <p>Passage reviews last for this server session and expire after 20 minutes. Review supporting passages and qualifications together.</p>
        <details><summary>Future hosted request preview</summary>
          <p>{report.hosted_preview.provider} · {report.hosted_preview.model} · {report.hosted_preview.candidate_ids.length} exact passages · {report.hosted_preview.estimated_input_tokens} estimated input tokens.</p>
          <p>Provider acceptance and separate packet-specific consent required. No text is sent.</p>
          <code>{report.hosted_preview.packet_id}</code>
        </details>
        {report.observations.map(observation => <article className="document-card" key={observation.observation_id}
          id={"documentary-" + observation.observation_id}>
          <h5>{observation.summary_label} · passage {observation.passage.ordinal}</h5>
          <p>Auditor report · Physical page {observation.passage.spans[0]?.page} · {observation.review?.decision ?? "Review required"}
            {report.preferred_ids.includes(observation.observation_id) ? " · Mock-selected for attention" : ""}</p>
          <blockquote style={{ whiteSpace: "pre-wrap" }}>{observation.passage.text}</blockquote>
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
