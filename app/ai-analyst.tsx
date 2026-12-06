"use client";

import { useEffect, useRef, useState } from "react";
import type { components } from "./api.generated";
import { ApiError, fixed, formatRatio, json, request } from "./api";

type Status = components["schemas"]["BriefStatus"];
type Brief = components["schemas"]["BriefResponse"];
type DeterministicReport = components["schemas"]["DeterministicBrief"];
type Selection = components["schemas"]["BriefRequest"];
type Finding = components["schemas"]["CitedFinding"];
type Fact = components["schemas"]["EvidenceFact"];
type Budget = components["schemas"]["BriefBudget"];
type Diagnostics = components["schemas"]["BriefDiagnostics"];

const failureStages: Record<NonNullable<Diagnostics["stage"]>, string> = {
  provider_transport: "Provider connection",
  provider_http: "Provider HTTP",
  provider_envelope: "Provider response envelope",
  completion: "Completion",
  json_decode: "Brief JSON",
  wire_schema: "Brief structure",
  local_constraints: "Finding and citation limits",
  evidence: "Evidence validation",
  financial_semantics: "Financial claim validation",
  rendering: "Finding rendering",
  response_contract: "Application response contract",
  response_safety: "Response safety",
  candidate_selection: "Candidate selection",
};

const sections = [
  ["key_concerns", "Key financial concerns"], ["favourable_observations", "Potentially favourable observations"],
  ["historical_trends", "Historical trends"], ["earnings_quality", "Earnings quality"],
  ["financial_distress", "Financial distress"], ["alternative_explanations", "Alternative explanations"],
  ["data_limitations", "Data limitations"], ["investigation_questions", "Investigation questions"],
] as const;

function FindingView({ finding, ledger }: { finding: Finding; ledger: Map<string, Fact> }) {
  return <div>
    <p>{finding.text}</p>
    <details className="panel-details">
      <summary>Inspect evidence · {finding.evidence_ids.join(", ")}</summary>
      <ul>{finding.evidence_ids.map(id => {
        const fact = ledger.get(id);
        return fact && <li key={id}><strong>{fact.id} · {fact.label}</strong>
          {fact.value != null && <> · {fact.unit === "KS D" || !fact.unit ? fixed(fact.value, 5) : formatRatio(fact.value, fact.unit)}</>}
          {fact.status === "unavailable" && " · Unavailable"}
          {fact.reason_code && <> · {fact.reason_code.replaceAll("_", " ")}</>}
          {fact.note && <p>{fact.note}</p>}
          {!!(fact.sources ?? []).length && <ul>{fact.sources?.map(source => <li key={JSON.stringify(source)}>
            FY {source.year} · {source.file} / {source.sheet}!{source.cell} · {source.label} · {source.unit}
          </li>)}</ul>}
        </li>;
      })}</ul>
    </details>
  </div>;
}

export function AnalystPanel({ caseId, company, selection }: {
  caseId: string; company: string; selection: Omit<Selection, "consent">;
}) {
  const [status, setStatus] = useState<Status>();
  const [budget, setBudget] = useState<Budget>();
  const [start, setStart] = useState(selection.start);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [fallbackBusy, setFallbackBusy] = useState(false);
  const [error, setError] = useState("");
  const [diagnostic, setDiagnostic] = useState<Diagnostics>();
  const [blockedUntil, setBlockedUntil] = useState(0);
  const [seconds, setSeconds] = useState(0);
  const [result, setResult] = useState<Brief>();
  const [fallback, setFallback] = useState<DeterministicReport>();
  const [fallbackError, setFallbackError] = useState("");
  const running = useRef<AbortController | null>(null);
  const route = "/api/cases/" + encodeURIComponent(caseId) + "/ai-brief";
  const { synthetic, series, end } = selection;

  useEffect(() => {
    const controller = new AbortController();
    request<Status>("/api/ai/status", { signal: controller.signal }).then(value => {
      if (!controller.signal.aborted) {
        setStatus(value);
        if (value.cooldown_seconds) {
          setSeconds(value.cooldown_seconds);
          setBlockedUntil(Date.now() + value.cooldown_seconds * 1000);
        }
      }
    }).catch((issue: Error) => {
      if (!controller.signal.aborted) setError(issue.message);
    });
    return () => { controller.abort(); running.current?.abort(); running.current = null; };
  }, []);

  useEffect(() => {
    if (!status?.configured) return;
    const controller = new AbortController();
    request<Budget>(route + "/budget", {
      ...json("POST", { synthetic, series, start, end, consent: false } satisfies Selection), signal: controller.signal,
    }).then(value => {
      if (!controller.signal.aborted) setBudget(value);
    }).catch((issue: Error) => {
      if (!controller.signal.aborted) setError(issue.message);
    });
    return () => controller.abort();
  }, [status?.configured, route, synthetic, series, start, end]);

  useEffect(() => {
    if (!blockedUntil) return;
    const timer = window.setInterval(() => {
      const remaining = Math.max(0, Math.ceil((blockedUntil - Date.now()) / 1000));
      setSeconds(remaining);
      if (!remaining) window.clearInterval(timer);
    }, 500);
    return () => window.clearInterval(timer);
  }, [blockedUntil]);

  async function generate() {
    if (running.current || !status?.configured || !budget?.sendable || Date.now() < blockedUntil ||
        status.hosted && !consent) return;
    const controller = new AbortController();
    running.current = controller;
    setBusy(true);
    setError("");
    setDiagnostic(undefined);
    setResult(undefined);
    setFallback(undefined);
    setFallbackError("");
    try {
      const brief = await request<Brief>(route, {
        ...json("POST", { synthetic, series, start, end, consent } satisfies Selection), signal: controller.signal,
      });
      if (!controller.signal.aborted) setResult(brief);
    } catch (issue) {
      if (!controller.signal.aborted) {
        setError((issue as Error).message);
        if (issue instanceof ApiError) {
          const details = issue.diagnostic as Diagnostics | undefined;
          setDiagnostic(details);
          if (details?.budget) setBudget(details.budget);
          if (issue.retryAfter) {
            setSeconds(issue.retryAfter);
            setBlockedUntil(Date.now() + issue.retryAfter * 1000);
          }
        }
      }
    } finally {
      running.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  async function generateFallback() {
    if (running.current) return;
    const controller = new AbortController();
    running.current = controller;
    setFallbackBusy(true);
    setFallbackError("");
    try {
      const report = await request<DeterministicReport>(route + "/fallback", {
        ...json("POST", { synthetic, series, start, end, consent: false } satisfies Selection),
        signal: controller.signal,
      });
      if (!controller.signal.aborted) setFallback(report);
    } catch (issue) {
      if (!controller.signal.aborted) setFallbackError((issue as Error).message);
    } finally {
      running.current = null;
      if (!controller.signal.aborted) setFallbackBusy(false);
    }
  }

  const report = result ?? fallback;
  const ledger = new Map(report?.evidence.facts.map(fact => [fact.id, fact]));
  const displayedBudget = result?.budget ?? budget;
  const quota = result?.quota ?? diagnostic?.quota;
  const usage = result?.usage ?? diagnostic?.usage;
  const citation = diagnostic?.citation;
  const semantic = diagnostic?.semantic;
  const providerError = diagnostic?.provider_error;
  const responseMode = result?.response_mode ?? diagnostic?.response_mode ?? status?.response_mode;
  return <section className="panel" aria-labelledby="ai-analyst-heading">
    <div className="panel-head"><div><h3 id="ai-analyst-heading">AI Financial Analyst</h3>
      <p>{company} · {series.replace(":", " · ")} · FY {start}–{end}</p></div>
      {status && <span className="pill neutral">{status.configured ? status.provider + " · " + status.model : "Unavailable"}</span>}
    </div>
    <div className="workbook-body form-stack">
      {!status && !error && <p role="status">Checking analyst configuration…</p>}
      {status && <p>{status.message}</p>}
      {responseMode && <p>Groq response mode · <code>{responseMode}</code></p>}
      {status?.configured && selection.start < end && <label>AI evidence from fiscal year
        <select aria-label="AI evidence from fiscal year" value={start} disabled={busy || fallbackBusy} onChange={event => {
          setStart(Number(event.target.value)); setBudget(undefined); setConsent(false);
          setResult(undefined); setDiagnostic(undefined); setError(""); setFallback(undefined); setFallbackError("");
        }}>
          {Array.from({ length: end - selection.start + 1 }, (_, index) => selection.start + index)
            .map(year => <option key={year} value={year}>FY {year}</option>)}
        </select>
      </label>}
      {status?.configured && !displayedBudget && !error && <p role="status">Estimating the request locally…</p>}
      {displayedBudget && <div>
        <p>Estimated input {displayedBudget.estimated_input_tokens.toLocaleString()} · Completion allowance{" "}
          {displayedBudget.completion_budget.toLocaleString()} (configured {displayedBudget.configured_completion_tokens.toLocaleString()})
          {" · "}Combined {displayedBudget.estimated_total_tokens.toLocaleString()} / {displayedBudget.request_target.toLocaleString()}</p>
        <p>{displayedBudget.tokenizer === "o200k_harmony" ? "GPT-OSS tokenizer estimate" : "Conservative UTF-8 estimate"}
          {" · "}{displayedBudget.sent_records} / {displayedBudget.evidence_records} evidence records
          {" · "}{displayedBudget.compacted ? "Additional compaction applied" : "Standard compact ledger"}</p>
        {!displayedBudget.sendable && <p role="status">This scope exceeds the budget. Select a shorter analysis range.
          {displayedBudget.tokenizer === "utf8_upper_bound" && status?.model?.startsWith("openai/gpt-oss-") &&
            " Preparing the local GPT-OSS tokenizer gives a tighter estimate."}</p>}
      </div>}
      {status?.configured && status.hosted && <label className="checkbox"><input type="checkbox" checked={consent}
        disabled={busy} onChange={event => setConsent(event.target.checked)}/>
        I consent to send the company name, sector, selected financial results, warnings, digit summaries and limited cell coordinates to Groq.
        Original workbook files, source filenames and raw transaction amounts stay local.</label>}
      <div><button type="button" className="button primary" disabled={busy || fallbackBusy || seconds > 0 || !budget?.sendable ||
          !status?.configured || status.hosted && !consent}
        onClick={generate}>{busy ? "Generating…" : "Generate AI Analysis"}</button></div>
      {busy && <p role="status">Preparing and interpreting the selected financial evidence.</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      {error && !fallback && <div><button type="button" className="button" disabled={busy || fallbackBusy}
        onClick={generateFallback}>{fallbackBusy ? "Preparing deterministic report…" : "Show deterministic report"}</button></div>}
      {fallbackError && <p className="form-error" role="alert">{fallbackError}</p>}
      {seconds > 0 && <p>Cooldown · {seconds}s remaining</p>}
      {diagnostic?.finish_reason && <p>Provider finish reason · {diagnostic.finish_reason}</p>}
      {diagnostic?.stage && <p>Failure stage · {failureStages[diagnostic.stage]}
        {diagnostic.rule && !citation && !semantic && <> · {diagnostic.rule.replaceAll("_", " ")}</>}
        {diagnostic.field_path && <> · <code className="break-all">{diagnostic.field_path}</code></>}
      </p>}
      {diagnostic?.withheld_candidates != null && <p>Hosted selections withheld · {diagnostic.withheld_candidates}</p>}
      {citation && <details className="panel-details">
        <summary>Citation validation details</summary>
        <p>{citation.section.replaceAll("_", " ")} · Finding {citation.finding_number} · {citation.rule.replaceAll("_", " ")}</p>
        <p>{citation.required_support}</p>
        {!!citation.invalid_ids.length && <ul>{citation.invalid_ids.map((id, index) =>
          <li key={index}>{id}{citation.cited_categories[id] && ` · ${citation.cited_categories[id]}`}</li>)}</ul>}
        <p>Eligible evidence for this rule</p>
        {citation.expected_ids.length ? <ul>{citation.expected_ids.map(id => <li key={id}>{id}</li>)}</ul>
          : <p>No eligible evidence was sent for this section.</p>}
        <p>You can request a new brief when the budget and cooldown allow it.</p>
      </details>}
      {semantic && <details className="panel-details">
        <summary>Financial claim validation details</summary>
        <p>{semantic.section.replaceAll("_", " ")} · Finding {semantic.finding_number} · {semantic.rule.replaceAll("_", " ")}</p>
        <p>{semantic.required_support}</p>
        <ul>{semantic.evidence_ids.map(id => <li key={id}>{id}</li>)}</ul>
      </details>}
      {diagnostic?.upstream_status && <p>Groq HTTP status · {diagnostic.upstream_status}</p>}
      {providerError && <details className="panel-details">
        <summary>Provider rejection details</summary>
        {providerError.message !== error && <p>{providerError.message}</p>}
        {providerError.code && <p>Provider code <code>{providerError.code}</code></p>}
        {providerError.error_type && <p>Provider type <code>{providerError.error_type}</code></p>}
        {providerError.parameter && <p>Affected parameter <code>{providerError.parameter}</code></p>}
        {providerError.failed_generation && <p>Returned fragment structure <code>{providerError.failed_generation}</code></p>}
      </details>}
      {quota && <p>Groq quota headers
        {quota.remaining_tokens != null && <> · {quota.remaining_tokens.toLocaleString()} tokens remaining</>}
        {quota.limit_tokens != null && <> / {quota.limit_tokens.toLocaleString()} TPM</>}
        {quota.reset_tokens_seconds != null && <> · Token window reset in {quota.reset_tokens_seconds}s at response</>}
        {quota.remaining_requests != null && <> · {quota.remaining_requests.toLocaleString()} daily requests remaining</>}
        {quota.reset_requests_seconds != null && <> · Daily request window reset in {quota.reset_requests_seconds}s at response</>}
      </p>}
      {usage && <p>Actual usage
        {usage.prompt_tokens != null && <> · {usage.prompt_tokens.toLocaleString()} input</>}
        {usage.completion_tokens != null && <> · {usage.completion_tokens.toLocaleString()} completion</>}
        {usage.reasoning_tokens != null && <> · {usage.reasoning_tokens.toLocaleString()} reasoning</>}
        {usage.total_tokens != null && <> · {usage.total_tokens.toLocaleString()} total tokens</>}
      </p>}
      {report && <>
        {result ? <>
          <p role="status">AI-prioritized financial findings · {result.provider} · {result.duration_ms} ms</p>
          <p>The AI selects findings from the available candidates. The application verifies their numerical claims and renders the wording.</p>
          <p>AI selections · {result.coverage.selected_candidates} / {result.coverage.available_candidates} available candidates</p>
        </> : <h4>Deterministic financial report</h4>}
        {!!report.coverage.supplemented_sections.length && <p>Sections with rule-based findings · {report.coverage.supplemented_sections
          .map(section => sections.find(([key]) => key === section)?.[1] ?? section).join(", ")}</p>}
        <p>Investigation leads and hypotheses require analyst review.</p>
        <p>Document-level evidence has yet to be investigated. Review the deterministic evidence before using this brief.</p>
        <p>Fiscal years used · {report.evidence.years.join(", ")}</p>
        <section><h4>Executive summary</h4><FindingView finding={report.brief.executive_summary} ledger={ledger}/></section>
        {sections.map(([key, heading]) => report.brief[key].length > 0 && <section key={key}>
          <h4>{heading}</h4>
          {report.brief[key].map((finding, index) => <FindingView key={index} finding={finding} ledger={ledger}/>)}
        </section>)}
      </>}
    </div>
  </section>;
}
