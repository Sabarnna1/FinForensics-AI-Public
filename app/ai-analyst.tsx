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
type ReportSummary = components["schemas"]["BriefReportSummary"];
type History = components["schemas"]["BriefReportHistory"];
type SavedBrief = components["schemas"]["SavedBrief"];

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

const reportModes = { hosted: "Hosted AI", mock: "Offline mock", deterministic: "Deterministic" };

function ReportMetadata({ report }: { report: ReportSummary }) {
  return <>
    <p>Version {report.version} · {reportModes[report.report_mode]}
      {report.provider && <> · {report.provider} / {report.model}</>}
      {" · "}<time dateTime={report.created_at}>{new Date(report.created_at).toLocaleString()}</time></p>
    <p>{report.basis} · {report.currency} · FY {report.start}–{report.end} · <strong>{report.freshness}</strong>
      {report.validation_status === "validated" && " · Validated · Analyst review pending"}</p>
  </>;
}

function ReportHistory({ url, busy, access }: {
  url: string; busy: boolean; access: (id: number, remove?: boolean) => void;
}) {
  const [history, setHistory] = useState<History>();
  const [before, setBefore] = useState<number>();
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState<number>();

  useEffect(() => {
    const controller = new AbortController();
    request<History>(url + (before == null ? "" : `&before_id=${before}`), { signal: controller.signal }).then(value => {
      if (!controller.signal.aborted) setHistory(value);
    }).catch((issue: Error) => {
      if (!controller.signal.aborted) setError(issue.message);
    });
    return () => controller.abort();
  }, [url, before]);

  function showPage(cursor?: number) {
    setHistory(undefined);
    setError("");
    setConfirm(undefined);
    setBefore(cursor);
  }

  return <details className="panel-details" open>
    <summary>Saved report history</summary>
    {error ? <p className="form-error" role="alert">{error}</p>
      : !history ? <p role="status">Loading report history…</p>
      : !history.reports.length && <p>No saved reports for this range.</p>}
    {!!history?.reports.length && <ul>
      {history.reports.map((report, index) => <li key={report.id}>
        {before == null && index === 0 && <strong>Latest saved version</strong>}
        <ReportMetadata report={report}/>
        {report.deleted_at ? <p>Saved report content deleted.</p> : <div className="flex flex-wrap gap-2">
          <button type="button" className="button" disabled={busy || report.freshness === "withheld"}
            onClick={() => access(report.id)}>Open version</button>
          {confirm === report.id ? <>
            <button type="button" className="button destructive" disabled={busy} onClick={() => access(report.id, true)}>Confirm deletion</button>
            <button type="button" className="button" disabled={busy} onClick={() => setConfirm(undefined)}>Cancel</button>
          </> : <button type="button" className="button" disabled={busy} onClick={() => setConfirm(report.id)}>Delete saved content</button>}
        </div>}
      </li>)}
    </ul>}
    <div className="flex flex-wrap gap-2">
      {before != null && <button type="button" className="button" disabled={busy} onClick={() => showPage()}>Latest versions</button>}
      {history?.next_before_id != null && <button type="button" className="button" disabled={busy}
        onClick={() => showPage(history.next_before_id ?? undefined)}>Older versions</button>}
    </div>
  </details>;
}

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
          {fact.receivables_lead && <p>Descriptive comparison with FY {fact.receivables_lead.prior_year} · {fact.receivables_lead.methodology_id}<br/>
            Net trade receivables growth {formatRatio(fact.receivables_lead.receivables_growth, "percent")} · Net operating revenue growth {formatRatio(fact.receivables_lead.revenue_growth, "percent")}</p>}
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
  const [historyBusy, setHistoryBusy] = useState(false);
  const [historyRevision, setHistoryRevision] = useState(0);
  const [error, setError] = useState("");
  const [diagnostic, setDiagnostic] = useState<Diagnostics>();
  const [blockedUntil, setBlockedUntil] = useState(0);
  const [seconds, setSeconds] = useState(0);
  const [result, setResult] = useState<Brief>();
  const [fallback, setFallback] = useState<DeterministicReport>();
  const [fallbackError, setFallbackError] = useState("");
  const [historyError, setHistoryError] = useState("");
  const running = useRef<AbortController | null>(null);
  const casePath = "/api/cases/" + encodeURIComponent(caseId);
  const route = casePath + "/ai-brief";
  const reportsPath = casePath + "/ai-reports";
  const { synthetic, series, end } = selection;
  const historyUrl = reportsPath + "?" + new URLSearchParams({ synthetic: String(synthetic), series,
    start: String(start), end: String(end) });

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

  async function generate(regenerate = false) {
    if (running.current || !status?.configured || !budget?.sendable || Date.now() < blockedUntil ||
        status.hosted && !consent) return;
    const controller = new AbortController();
    running.current = controller;
    setBusy(true);
    setError("");
    setDiagnostic(undefined);
    if (!regenerate) { setResult(undefined); setFallback(undefined); }
    setFallbackError("");
    setConsent(false);
    try {
      const brief = await request<Brief>(route + (regenerate ? "/regenerate" : ""), {
        ...json("POST", { synthetic, series, start, end, consent } satisfies Selection), signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setResult(brief);
        setFallback(undefined);
        if (brief.report) setHistoryRevision(value => value + 1);
      }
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

  async function generateFallback(regenerate = false) {
    if (running.current) return;
    const controller = new AbortController();
    running.current = controller;
    setFallbackBusy(true);
    setFallbackError("");
    try {
      const report = await request<DeterministicReport>(route + "/fallback" + (regenerate ? "?regenerate=true" : ""), {
        ...json("POST", { synthetic, series, start, end, consent: false } satisfies Selection),
        signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setFallback(report);
        setResult(undefined);
        if (report.report) setHistoryRevision(value => value + 1);
      }
    } catch (issue) {
      if (!controller.signal.aborted) setFallbackError((issue as Error).message);
    } finally {
      running.current = null;
      if (!controller.signal.aborted) setFallbackBusy(false);
    }
  }

  async function accessReport(id: number, remove = false) {
    if (running.current) return;
    const controller = new AbortController();
    running.current = controller;
    setHistoryBusy(true);
    setHistoryError("");
    const path = `${reportsPath}/${id}?synthetic=${synthetic}`;
    function clearOpenedVersion() {
      if (result?.report?.id === id) setResult(undefined);
      if (fallback?.report?.id === id) setFallback(undefined);
    }
    try {
      if (remove) {
        await request<ReportSummary>(path, { method: "DELETE", signal: controller.signal });
        if (controller.signal.aborted) return;
        clearOpenedVersion();
        setHistoryRevision(value => value + 1);
      } else {
        const saved = await request<SavedBrief>(path, { signal: controller.signal });
        if (controller.signal.aborted) return;
        if (!saved.payload) {
          clearOpenedVersion();
          setHistoryError("This report version was withheld and cannot be opened.");
          setHistoryRevision(value => value + 1);
          return;
        }
        const opened = { ...saved.payload, report: saved.report, delivery: "reopened" as const };
        setError("");
        setDiagnostic(undefined);
        setFallbackError("");
        setConsent(false);
        if ("provider" in opened) {
          setResult(opened);
          setFallback(undefined);
        } else {
          setFallback(opened);
          setResult(undefined);
        }
      }
    } catch (issue) {
      if (!controller.signal.aborted) setHistoryError((issue as Error).message);
    } finally {
      running.current = null;
      if (!controller.signal.aborted) setHistoryBusy(false);
    }
  }

  const working = busy || fallbackBusy || historyBusy;
  const generationDisabled = working || seconds > 0 || !budget?.sendable || !status?.configured || status.hosted && !consent;
  const report = result ?? fallback;
  const sameGenerationMode = result?.report?.report_mode === (status?.hosted ? "hosted" : "mock");
  const ledger = new Map(report?.evidence.facts.map(fact => [fact.id, fact]));
  const displayedBudget = diagnostic?.budget ?? (error ? budget : result?.budget ?? budget);
  const quota = error ? diagnostic?.quota : result?.quota;
  const usage = error ? diagnostic?.usage : result?.usage;
  const citation = diagnostic?.citation;
  const semantic = diagnostic?.semantic;
  const providerError = diagnostic?.provider_error;
  const responseMode = (error ? diagnostic?.response_mode : result?.response_mode) ?? status?.response_mode;
  return <section className="panel" aria-labelledby="ai-analyst-heading">
    <div className="panel-head"><div><h3 id="ai-analyst-heading">AI Financial Analyst</h3>
      <p>{company} · {series.replace(":", " · ")} · FY {start}–{end}</p></div>
      {status && <span className="pill neutral">{status.configured ? status.provider + " · " + status.model : "Unavailable"}</span>}
    </div>
    <div className="workbook-body form-stack">
      {!status && !error && <p role="status">Checking analyst configuration…</p>}
      {status && <p>{status.message}</p>}
      {responseMode && <p>Groq response mode · <code>{responseMode}</code></p>}
      {(status?.configured || status?.report_history) && selection.start < end && <label>AI evidence from fiscal year
        <select aria-label="AI evidence from fiscal year" value={start} disabled={working} onChange={event => {
          setStart(Number(event.target.value)); setBudget(undefined); setConsent(false);
          setResult(undefined); setDiagnostic(undefined); setError(""); setFallback(undefined); setFallbackError("");
          setHistoryError("");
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
        disabled={working} onChange={event => setConsent(event.target.checked)}/>
        I consent to send the company name, sector, selected financial results, warnings, digit summaries and limited cell coordinates to Groq.
        Original workbook files, source filenames and raw transaction amounts stay local.</label>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="button primary" disabled={generationDisabled}
          onClick={() => void generate()}>{busy ? "Generating…" : "Generate AI Analysis"}</button>
        {sameGenerationMode && <button type="button" className="button" disabled={generationDisabled}
          onClick={() => void generate(true)}>Regenerate AI report</button>}
      </div>
      {busy && <p className="status-note" role="status">Preparing and interpreting the selected financial evidence.</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      {(error || status && !status.configured) && !fallback && <div><button type="button" className="button" disabled={working}
        onClick={() => void generateFallback()}>{fallbackBusy ? "Preparing deterministic report…" : "Show deterministic report"}</button></div>}
      {fallback?.report && <div><button type="button" className="button" disabled={working}
        onClick={() => void generateFallback(true)}>Regenerate deterministic report</button></div>}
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
      {status?.report_history && <ReportHistory key={historyUrl + historyRevision} url={historyUrl} busy={working} access={accessReport}/>}
      {status && !status.report_history && <p>Report history requires the approved SQLite v2 migration.</p>}
      {historyError && <p className="form-error" role="alert">{historyError}</p>}
      {report && <>
        {report.report && <>
          <p role="status">{report.delivery === "reopened" ? "Reopened saved report" : "Newly generated and saved"}</p>
          <ReportMetadata report={report.report}/>
          {report.report.freshness === "stale" && <p>This version reflects the evidence available at generation. Regenerate for the current investigation.</p>}
        </>}
        {result ? <>
          <p className="status-note" role="status">AI-prioritized financial findings · {result.provider === "mock" ? "Mock provider" :
            result.provider === "groq" ? "Hosted Groq" : result.provider} · {result.duration_ms} ms</p>
          <p>The AI selects findings from the available candidates. The application verifies their numerical claims and renders the wording.</p>
          <p>AI selections · {result.coverage.selected_candidates} / {result.coverage.available_candidates} available candidates</p>
        </> : <h4>Deterministic financial report</h4>}
        {!!report.coverage.supplemented_sections.length && <p>Sections with rule-based findings · {report.coverage.supplemented_sections
          .map(section => sections.find(([key]) => key === section)?.[1] ?? section).join(", ")}</p>}
        <p>Investigation leads and hypotheses require analyst review.</p>
        <p>Document-level evidence has yet to be investigated. Review the deterministic evidence before using this brief.</p>
        <p>Fiscal years used · {report.evidence.years.join(", ")}</p>
        <section className="ui-card"><h4>Executive summary</h4><FindingView finding={report.brief.executive_summary} ledger={ledger}/></section>
        {sections.map(([key, heading]) => report.brief[key].length > 0 && <section className="ui-card" key={key}>
          <h4>{heading}</h4>
          {report.brief[key].map((finding, index) => <FindingView key={index} finding={finding} ledger={ledger}/>)}
        </section>)}
      </>}
    </div>
  </section>;
}
