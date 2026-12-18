"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { API, HOSTED_WORKSPACE, downloadCsv, fixed, request, type Detail, type FieldCatalog, type Summary } from "./api";
import { DigitsDialog, ImportDialog } from "./entry";
import { DigitPanel, FinancialContext, RatioTable, ReceivablesComparisonPanel, StatementEvidence, TrendChart } from "./evidence";
import { RevisionHistory } from "./revisions";
import { AnalystPanel } from "./ai-analyst";
import { IntegratedPanel } from "./integrated-investigation";
import { DocumentsPanel } from "./documents";
import { Icon } from "./icons";
import { AltmanPanel, Completeness, StatementDigitPanel } from "./diagnostics";
import { canSelectRange, ranges, Timeline, type Range } from "./history";

const nav = [
  ["overview", "Overview", "grid"], ["listed", "Listed Companies", "building"],
  ["ipo", "IPO Candidates", "activity"], ["methodology", "Methodology", "layers"]
] as const;
type View = typeof nav[number][0];
const PRIORITIES = ["High", "Moderate", "Low", "Insufficient data"];
const legacy = ["CASH", "REC", "INV", "ACC", "LEV"];
const priorityTone = (priority: string) => ({ High: "high", Moderate: "medium", Low: "low" }[priority] || "neutral");

function Methodology() {
  return <div className="method-stack">
    <div className="section-title"><div><h1>Screening methodology</h1><p>Definitions and evidence for reproducible financial review.</p></div></div>
    <section className="panel method-card">
      <h2>Beneish M-Score · FAL edition</h2>
      <p className="formula-block">−4.840 + 0.920 DSRI + 0.528 GMI + 0.404 AQI + 0.892 SGI + 0.115 DEPI − 0.172 SGAI − 0.327 LVGI + 4.697 TATA</p>
      <p>Assignment 3 uses 4.697 for TATA and flags a score above −1.78. The published coefficient is 4.679. The app reproduces the coursework model and requires all eight inputs for each paired score. An index marker describes its coursework direction and does not determine the model’s final result.</p>
    </section>
    <section className="panel method-card">
      <h2>Benford’s Law and discrete KS</h2>
      <p>Expected first-digit probability is log₁₀(1 + 1/d). The KS statistic is the largest absolute cumulative gap across digits 1–9. The p-value uses 30,000 simulated samples from the discrete Benford distribution. A p-value of 0.05 or less flags a deviation for review.</p>
      <p>Use 41 or more non-zero observations over at least two orders of magnitude. Confirm a comparable, naturally occurring monetary population without identifiers, cutoffs or repeated totals. When those conditions are unmet, only descriptive figures are shown.</p>
      <p>If the M-Score and discrete KS result differ, investigate the signal that crossed its threshold and review each test’s inputs before reaching a conclusion.</p>
    </section>
    <section className="panel method-card">
      <h2>Cash quality, working capital and leverage</h2>
      <p>The original rules screen CFO/PAT below 0.70×, receivables or inventory growth gaps above 15 percentage points, accruals above 8% of average assets and interest-bearing debt above 55% of assets. The coursework cash-quality marker uses CFO/PAT below 1.00×. Days receivables, days inventory and operating, financial and combined leverage provide additional context.</p>
      <p>The review score is a weighted share of flags from at least three evaluable rules. High priority starts at 60 and moderate at 30. Ratios require comparable periods and meaningful denominators. Review individual flags and source disclosures before reaching conclusions.</p>
    </section>
    <section className="panel method-card">
      <h2>Filing sources</h2><p>Use the same currency scale and reporting basis in consecutive annual periods. Record a filing title, page or note, and URL if available.</p>
      <div className="flex flex-wrap gap-4"><a className="text-link" href="https://www.nseindia.com/companies-listing/corporate-filings-financial-results" target="_blank" rel="noreferrer">NSE financial results</a>
      <a className="text-link" href="https://www.sebi.gov.in/filings/public-issues.html" target="_blank" rel="noreferrer">SEBI public issue filings</a></div>
    </section>
  </div>;
}

export default function Dashboard() {
  const [view, setView] = useState<View>("overview");
  const [hosted, setHosted] = useState<{ financial_uploads: boolean; hosted_analysis: boolean;
    idle_minutes: number; maximum_minutes: number } | null>(null);
  useEffect(() => {
    if (!HOSTED_WORKSPACE) return;
    const controller = new AbortController();
    request<NonNullable<typeof hosted>>("/workspace/capabilities", { signal: controller.signal })
      .then(setHosted).catch(() => {});
    return () => controller.abort();
  }, []);
  const [synthetic, setSynthetic] = useState(true);
  const [list, setList] = useState<Summary[]>([]);
  const [catalog, setCatalog] = useState<FieldCatalog | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [fy, setFY] = useState<number | null>(null);
  const [series, setSeries] = useState("");
  const [range, setRange] = useState<Range>("All");
  const [custom, setCustom] = useState<{ start?: number; end?: number }>({});
  const [digitMode, setDigitMode] = useState("year");
  const [digitHistory, setDigitHistory] = useState<{ key: string; data: Detail["analysis"]["digit_history"] } | null>(null);
  const [digitError, setDigitError] = useState("");
  const [savedNotice, setSavedNotice] = useState<{ id: string; message: string } | null>(null);
  const [query, setQuery] = useState("");
  const [risk, setRisk] = useState("");
  const [universe, setUniverse] = useState("");
  const [descending, setDescending] = useState(true);
  const [dialog, setDialog] = useState<"import" | "edit" | "digits" | null>(null);
  const [tab, setTab] = useState<"ratios" | "altman" | "history" | "digits" | "inputs" | "mapping" | "audit" | "documents" | "ai" | "integrated">("ratios");
  const [error, setError] = useState("");
  const [detailError, setDetailError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const detailAnchor = useRef<HTMLElement>(null);
  const scrollAfterDetail = useRef(false);

  useEffect(() => {
    function readHash() {
      const key = location.hash.slice(1);
      setView(nav.some(([candidate]) => candidate === key) ? key as View : "overview");
      setUniverse("");
    }
    readHash();
    addEventListener("hashchange", readHash);
    return () => removeEventListener("hashchange", readHash);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    request<FieldCatalog>("/api/fields", { signal: controller.signal }).then(setCatalog).catch(error => {
      if (!controller.signal.aborted) setError(error.message);
    });
    request<Summary[]>("/api/cases?synthetic=" + synthetic, { signal: controller.signal }).then(records => {
      setList(records);
      setError("");
    }).catch(error => { if (!controller.signal.aborted) setError(error.message); }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [synthetic, revision]);

  useEffect(() => {
    if (selected === null) return;
    const controller = new AbortController();
    const params = new URLSearchParams({ synthetic: String(synthetic), ...(series ? { series } : {}) });
    request<Detail>("/api/cases/" + encodeURIComponent(selected) + "?" + params, { signal: controller.signal }).then(result => {
      setDetail(result);
      setFY(result.analysis.periods.at(-1)?.year ?? null);
      setDetailError("");
    }).catch(error => { if (!controller.signal.aborted) setDetailError(error.message); });
    return () => controller.abort();
  }, [selected, synthetic, revision, series]);

  useEffect(() => {
    if (detail && detail.id === selected && scrollAfterDetail.current) {
      detailAnchor.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      scrollAfterDetail.current = false;
    }
  }, [detail, selected]);

  const scope = view === "listed" ? "Listed" : view === "ipo" ? "IPO" : universe;
  const scoped = list.filter(company => !scope || company.universe === scope);
  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return list.filter(company => (!scope || company.universe === scope) &&
      (!risk || company.priority === risk) && [company.company, company.symbol, company.sector].some(value => value.toLowerCase().includes(needle)))
      .sort((a, b) => {
        if (a.review_score === null || b.review_score === null) return Number(a.review_score === null) - Number(b.review_score === null);
        return (descending ? b.review_score - a.review_score : a.review_score - b.review_score) || a.company.localeCompare(b.company);
      });
  }, [list, scope, risk, query, descending]);

  const activeId = selected && scoped.some(company => company.id === selected) ? selected : null;
  const active = detail?.id === activeId && detail?.synthetic === synthetic && (!series || detail.analysis.series === series) ? detail : null;
  const allPeriods = active?.analysis.periods ?? [];
  const availableYears = allPeriods.map(item => item.year);
  const lastYear = availableYears.at(-1);
  const start = range === "Custom" ? custom.start : range !== "All" && lastYear ? lastYear - parseInt(range, 10) + 1 : undefined;
  const end = range === "Custom" ? custom.end : undefined;
  const periods = allPeriods.filter(item => (start === undefined || item.year >= start) && (end === undefined || item.year <= end));
  const period = periods.find(item => item.year === fy) ?? periods.at(-1);
  const bounds = new URLSearchParams({ synthetic: String(synthetic), ...(active ? { series: active.analysis.series } : {}),
    ...(start !== undefined ? { start: String(start) } : {}), ...(end !== undefined ? { end: String(end) } : {}) });
  const scopedDigits = activeId && active && tab === "digits" && digitMode !== "statement" && (start !== undefined || end !== undefined)
    ? "/api/cases/" + encodeURIComponent(activeId) + "/digits/history?" + bounds : null;

  useEffect(() => {
    if (!scopedDigits) return;
    const controller = new AbortController();
    request<Detail["analysis"]["digit_history"]>(scopedDigits, { signal: controller.signal }).then(data => {
      setDigitHistory({ key: scopedDigits, data });
      setDigitError("");
    }).catch(error => { if (!controller.signal.aborted) setDigitError(error.message); });
    return () => controller.abort();
  }, [scopedDigits, detail]);

  const digitResults = scopedDigits ? (digitHistory?.key === scopedDigits ? digitHistory.data : null) : active?.analysis.digit_history;
  const selectedDigits = digitMode === "pool" ? digitResults?.pooled : digitMode === "legacy" ? active?.analysis.benford :
    digitResults?.annual.find(item => item.year === period?.year)?.result;
  const periodDigits = active?.analysis.digit_history.annual.find(item => item.year === period?.year)?.result;
  const statements = active?.case.statements.filter(row => row.basis + ":" + row.currency === active.analysis.series &&
    periods.some(item => item.year === row.fiscal_year)).sort((a, b) => a.fiscal_year - b.fiscal_year) ?? [];
  function exportUrl(format: "csv" | "xlsx", full = false) {
    return API + "/api/cases/" + encodeURIComponent(activeId ?? "") + "/export/" + format + "?" +
      (full ? "synthetic=" + synthetic : bounds.toString());
  }
  const title = nav.find(([key]) => view === key)?.[1] ?? "Overview";
  function select(company: Summary) {
    setTab("ratios");
    setDetailError("");
    if (selected === company.id && active) {
      detailAnchor.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    } else {
      scrollAfterDetail.current = true;
      setSeries(""); setRange("All"); setCustom({}); setDigitMode(company.synthetic ? "year" : "statement");
      setSelected(company.id);
    }
  }
  function dataset(demo: boolean) {
    if (demo === synthetic) return;
    setLoading(true); setError(""); setList([]); setSelected(null); setDetail(null); setSynthetic(demo);
    if (demo && (tab === "audit" || tab === "documents")) setTab("ratios");
    setSeries(""); setRange("All"); setCustom({}); setDigitMode("year");
  }
  function onSaved(id: string, message?: string) {
    setSavedNotice(message ? { id, message } : null);
    setDialog(null); setQuery(""); setRisk(""); setUniverse(""); setTab("ratios"); setSynthetic(false);
    setLoading(true); setError(""); setDetailError(""); setDetail(null); setSelected(id); setRevision(value => value + 1);
    if (selected !== id || synthetic) { setSeries(""); setRange("All"); setCustom({}); setDigitMode("statement"); }
    scrollAfterDetail.current = true;
    location.hash = "overview";
  }
  function exportResults() {
    downloadCsv("finforensics-screening.csv", [
      ["dataset", "symbol", "company", "universe", "sector", "fiscal_year", "m_score_fal", "m_flagged", "review_score", "priority", "rules_evaluated",
        "flagged_rule_ids", "current_source", "prior_source", "m_reason_code", "m_reason",
        ...legacy.flatMap(rule => [rule + "_observed", rule + "_flagged", rule + "_reason_code", rule + "_reason"])],
      ...visible.map(item => [item.synthetic ? "Fictional demo" : "User case", item.symbol, item.company, item.universe, item.sector, item.year,
        item.m_score, item.m_flagged, item.review_score, item.priority, item.coverage, legacy.filter(rule => item.signals[rule]?.flagged).join(" | "),
        item.source, item.prior_source, item.m_reason_code, item.m_reason,
        ...legacy.flatMap(rule => [item.signals[rule]?.value, item.signals[rule]?.flagged,
          item.signals[rule]?.reason_code, item.signals[rule]?.unavailable_reason])])
    ]);
  }

  return <div className="shell">
    <aside className="sidebar">
      <a className="brand" href="#overview" aria-label="FinForensics AI overview"><span className="brand-mark"><Icon name="logo" size={25}/></span><span>FinForensics <b>AI</b><small>FORENSIC INTELLIGENCE</small></span></a>
      <nav aria-label="Primary" className="nav-group"><p>WORKSPACE</p>{nav.slice(0,3).map(([key, label, icon]) =>
        <a key={key} href={"#" + key} aria-current={view === key ? "page" : undefined}><Icon name={icon}/>{label}</a>)}</nav>
      <nav aria-label="Research" className="nav-group"><p>RESEARCH</p><a href="#methodology" aria-current={view === "methodology" ? "page" : undefined}><Icon name="layers"/>Methodology</a></nav>
      <div className="sidebar-foot"><span className="foot-icon"><Icon name="flask"/></span><span>Research workspace<small>India markets · INR</small></span></div>
    </aside>
    <div className="shell-main">
      <header className="topbar">
        <div className="breadcrumb"><span>Workspace</span><Icon name="chevron" size={13}/><strong>{title}</strong></div>
        <div className="top-actions">
          <div className="segmented" role="group" aria-label="Dataset"><button aria-pressed={synthetic} onClick={() => dataset(true)}>Synthetic demo</button><button aria-pressed={!synthetic} onClick={() => dataset(false)}>My cases</button></div>
          {(!HOSTED_WORKSPACE || hosted?.financial_uploads) && <button className="button primary" disabled={!catalog} onClick={() => setDialog("import")}><Icon name="plus"/>Add financials</button>}
        </div>
      </header>
      <main>
        {HOSTED_WORKSPACE && <section className="panel" aria-label="Temporary hosted workspace">
          <strong>Temporary hosted workspace</strong>
          <p>Download reports before deleting your workspace. Closing the browser does not delete it.</p>
          {hosted && <p>Expires after {hosted.idle_minutes} minutes of inactivity or {hosted.maximum_minutes} minutes total.</p>}
          <p>Do not enter confidential information. {hosted?.financial_uploads
            ? "CSV and manual financial entry are available. Workbook and PDF uploads are unavailable."
            : "File uploads are unavailable."}</p>
          <p>{hosted?.hosted_analysis
            ? "Documentary and integrated AI leads require consent and review. Financial results are deterministic."
            : "Hosted AI is disabled. Financial results are deterministic."}</p>
          <form action="/access/logout" method="post"><button className="button outline" type="submit">Delete workspace</button></form>
        </section>}
        {error && <div className="error-banner" role="alert"><Icon name="alert"/><span>{error}</span>
          <button className="button outline" onClick={() => { setLoading(true); setRevision(value => value + 1); }}>Retry</button></div>}
        {view === "methodology" ? <Methodology/> : <>
          {view === "overview" && <section className="hero">
            <div className="hero-content">
              <span className="market-label"><i/> INDIAN EQUITY RESEARCH</span>
              <h1>Read Between the<br/>Balance Sheets.</h1>
              <p>Trace unusual financial signals from the company screener to the figures and filing references behind them.</p>
              <a className="button hero-button" href="#methodology"><Icon name="layers"/>View methodology</a>
            </div>
            <div className="hero-art" aria-hidden="true">
              <svg width="100%" height="100%" viewBox="0 0 640 318" preserveAspectRatio="xMidYMid slice" fill="none">
                <defs>
                  <linearGradient id="area" x1="0" y1="70" x2="0" y2="280" gradientUnits="userSpaceOnUse"><stop stopColor="#56ebc7" stopOpacity=".29"/><stop offset="1" stopColor="#55e3c4" stopOpacity="0"/></linearGradient>
                  <linearGradient id="stroke" x1="0" x2="640" gradientUnits="userSpaceOnUse"><stop stopColor="#62e3c8" stopOpacity=".02"/><stop offset=".55" stopColor="#6beacc"/><stop offset="1" stopColor="#66eacb" stopOpacity=".37"/></linearGradient>
                </defs>
                <path fill="url(#area)" d="M0 245L48 236L88 244L126 206L162 213L198 172L235 183L269 148L311 161L347 118L384 129L424 91L463 106L504 57L542 75L584 34L640 52V310H0Z"/>
                <path stroke="url(#stroke)" strokeWidth="2" d="M0 245L48 236L88 244L126 206L162 213L198 172L235 183L269 148L311 161L347 118L384 129L424 91L463 106L504 57L542 75L584 34L640 52"/>
                {[ [269,148], [424,91], [504,57] ].map(([x,y]) => <g key={x}><circle cx={x} cy={y} r="10" fill="#6beacc" fillOpacity=".16"/><circle cx={x} cy={y} r="3.2" fill="#a5ffe9"/></g>)}
                {Array.from({ length: 22 }, (_, index) => <rect key={index} x={24 + index * 29} y={265 - (index * 5 + (index % 4) * 9)} width="8" height={index * 5 + (index % 4) * 9 + 19} rx="2" fill="url(#area)" opacity=".68"/>)}
              </svg>
            </div>
          </section>}
          <div className="stats">
            {[["building", "Companies in view", scoped.length, synthetic ? "Fictional issuers" : "Saved research cases", "teal"],
              ["alert", "High review priority", scoped.filter(item => item.priority === "High").length, "Weighted score ≥ 60", "amber"],
              ["flag", "Signals flagged", scoped.reduce((total, item) => total + item.flag_count, 0), "Across latest fiscal years", "blue"],
              ["activity", "Beneish flags", scoped.filter(item => item.m_flagged).length, "FAL M-Score > −1.78", "violet"]].map(([icon, label, value, caption, tone]) =>
              <article className="stat" key={label}><div><span className={"stat-icon " + tone}><Icon name={String(icon)}/></span><h2>{label}</h2></div><strong>{loading ? "—" : value}</strong><p>{caption}</p></article>)}
          </div>
          <section className="screener">
            <div className="section-title"><div><h2>{view === "overview" ? "Company screener" : title}</h2><p>Select an issuer to inspect its financial evidence.</p></div>
              <button className="button outline" disabled={!visible.length} onClick={exportResults}><Icon name="download"/>Export CSV</button></div>
            <div className="panel">
              <div className="filters">
                <label className="search"><Icon name="search"/><input type="search" aria-label="Search company, ticker or sector" placeholder="Search company, ticker or sector…" value={query} onChange={event => setQuery(event.target.value)}/></label>
                {view === "overview" && <select aria-label="Company universe" value={universe} onChange={event => setUniverse(event.target.value)}><option value="">All companies</option><option value="Listed">Listed companies</option><option value="IPO">IPO candidates</option></select>}
                <select aria-label="Review priority" value={risk} onChange={event => setRisk(event.target.value)}><option value="">All priorities</option>{PRIORITIES.map(priority => <option key={priority}>{priority}</option>)}</select>
              </div>
              <div className="table-scroll" role="region" aria-label="Company screening results" tabIndex={0}><table className="data-table screen-table">
                <thead><tr><th>Company</th><th>Universe</th><th>Latest FY</th><th>Beneish M-Score</th>
                  <th aria-sort={descending ? "descending" : "ascending"}><button onClick={() => setDescending(value => !value)}>Review score <Icon name="down" size={14}/></button></th><th>Priority</th><th><span className="sr-only">Inspect</span></th></tr></thead>
                <tbody>{visible.map(company => <tr key={company.id} className={company.id === activeId ? "selected" : ""}>
                  <th scope="row"><div className="issuer"><span className={"ticker-icon " + (company.universe === "IPO" ? "purple" : "")}>{company.symbol.slice(0,2)}</span>
                    <div><button onClick={() => select(company)}>{company.company}</button><small>{company.symbol} · {company.sector}</small></div></div></th>
                  <td><span className="pill neutral">{company.universe === "IPO" ? "IPO candidate" : "Listed"}</span></td>
                  <td>FY {company.year}</td><td className={company.m_flagged ? "danger" : ""}><strong>{fixed(company.m_score, 3)}</strong>
                    {company.m_flagged && <small>Flagged for review</small>}</td>
                  <td><div className={"score " + priorityTone(company.priority)}><strong>{company.review_score ?? "—"}</strong><span><i style={{ width: (company.review_score ?? 0) + "%" }}/></span></div></td>
                  <td><span className={"pill " + priorityTone(company.priority)}>{company.priority}</span></td>
                  <td><button className="icon-button" onClick={() => select(company)} aria-label={"Inspect " + company.company}><Icon name="chevron" size={16}/></button></td>
                </tr>)}</tbody>
              </table></div>
              {!visible.length && <div className="empty-state" role="status">{loading ? "Loading financial cases…" : scoped.length ? "No companies match these filters." : synthetic ? "No sample cases are available." : "No saved cases in this universe. Add financials to begin."}</div>}
              <div className="table-foot"><span>{loading ? "Loading…" : "Showing " + visible.length + " of " + scoped.length + " companies"}</span><span>{synthetic ? "Synthetic data · ₹ crore" : "Locally saved data · ₹ crore"}</span></div>
            </div>
          </section>
          {activeId && <section ref={detailAnchor} className="case-evidence" aria-label="Company evidence">
            {savedNotice?.id === activeId && <p className="upload-success" role="status">{savedNotice.message}</p>}
            {detailError && <p className="form-error" role="alert">{detailError}</p>}
            {!active || !period ? <div className="panel empty-state" role="status">Loading company evidence…</div> : <>
              <div className="section-title case-title"><div>
                <div className="case-tags"><span>{active.case.symbol} · {active.case.sector}</span>{synthetic && <span className="pill neutral">Fictional issuer</span>}</div>
                <h2>{active.case.company}</h2><p>Filing evidence and annual financial signals</p>
              </div><div className="top-actions">
                {!synthetic && <button className="button outline" disabled={!catalog} onClick={() => setDialog("edit")}>Add or edit fiscal years</button>}
              </div></div>
              <section className="panel history-controls" aria-label="Historical period filters">
                <div className="history-filters">
                  <label>Reporting series<select aria-label="Reporting series" value={active.analysis.series} onChange={e => { setSeries(e.target.value); setRange("All"); setCustom({}); setDigitMode(synthetic ? "year" : "statement"); }}>
                    {active.series.map(item => <option key={item.id} value={item.id}>{item.basis} · {item.currency}</option>)}
                  </select></label>
                  <label>Review fiscal year<select aria-label="Review fiscal year" value={period.year} onChange={e => setFY(Number(e.target.value))}>{periods.map(item =>
                    <option value={item.year} key={item.year}>FY {item.year}</option>)}</select></label>
                  <div className="range-control"><span>Historical range</span><div className="segmented" aria-label="Historical range">
                    {ranges.map(item => <button key={item} type="button" aria-pressed={range === item}
                      disabled={!canSelectRange(item, availableYears)} onClick={() => { setRange(item); setCustom({}); }}>{item}</button>)}
                  </div></div>
                </div>
                {range === "Custom" && <div className="history-filters">
                  <label>From fiscal year<select aria-label="From fiscal year" value={custom.start ?? availableYears[0]} onChange={e => setCustom(value => ({ ...value, start: Number(e.target.value) }))}>
                    {availableYears.filter(year => !custom.end || year <= custom.end).map(year => <option key={year} value={year}>FY {year}</option>)}
                  </select></label>
                  <label>Through fiscal year<select aria-label="Through fiscal year" value={custom.end ?? lastYear} onChange={e => setCustom(value => ({ ...value, end: Number(e.target.value) }))}>
                    {availableYears.filter(year => !custom.start || year >= custom.start).map(year => <option key={year} value={year}>FY {year}</option>)}
                  </select></label>
                </div>}
                <div className="history-export"><span>{periods.length} reported {periods.length === 1 ? "year" : "years"} · FY {periods[0]?.year}–{periods.at(-1)?.year}</span>
                  <div className="top-actions">
                    <a className="button outline" href={exportUrl("csv")} download>Range CSV</a><a className="button outline" href={exportUrl("xlsx")} download>Range Excel</a>
                    <details className="export-options"><summary className="button outline">Complete history</summary>
                      <a className="text-link" href={exportUrl("csv", true)} download>Download all series CSV</a>
                      <a className="text-link" href={exportUrl("xlsx", true)} download>Download all series Excel</a>
                    </details>
                  </div>
                </div>
              </section>
              {active.analysis.diagnostics.length > 0 && <ul className="diagnostics">{active.analysis.diagnostics.map(text => <li key={text}>{text}</li>)}</ul>}
              {period.beneish.flagged !== null && periodDigits?.flagged != null &&
                period.beneish.flagged !== periodDigits.flagged &&
                <p className="review-note"><Icon name="alert"/> Beneish and Benford give different signals. Review the flagged result and confirm that its inputs cover the decision period.</p>}
              {period.warnings.length > 0 && <details className="period-warnings"><summary>FY {period.year} validation · {period.warnings.length} {period.warnings.length === 1 ? "warning" : "warnings"}</summary>
                <ul className="diagnostics">{period.warnings.map(warning => <li key={warning}>{warning}</li>)}</ul>
              </details>}
              <div className="evidence-grid">
                <div className="panel case-score"><div><span className="stat-icon teal"><Icon name="activity"/></span><h3>Beneish M-Score</h3></div>
                  <strong>{fixed(period.beneish.score, 3)}</strong><p>FAL cutoff &gt; {fixed(period.beneish.threshold)}</p>
                  <span className={"pill " + (period.beneish.flagged === null ? "neutral" : period.beneish.flagged ? "high" : "low")}>
                    {period.beneish.status === "incompatible_periods" ? "No comparable prior period" :
                      period.beneish.status === "not_applicable" ? "Model not applicable" :
                      period.beneish.flagged === null ? "Score unavailable" : period.beneish.flagged ? "Above review threshold" : "At or below review threshold"}</span>
                  <p>FY {period.year} {period.prior_year ? "vs FY " + period.prior_year : "· no comparable prior FY"}</p>
                  {period.beneish.reason && <p>{period.beneish.reason}</p>}
                </div>
                <TrendChart periods={periods}/>
              </div>
              <div className="segmented evidence-tabs" aria-label="Evidence view">
                {([["ratios", "Financial ratios"], ["altman", "Altman distress"], ["history", "Year-wise review"], ["digits", "Benford & KS"],
                  ["inputs", "Source figures"], ["mapping", "Mapping diagnostics"]] as const).map(([key, label]) =>
                  <button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}
                {!synthetic && <button aria-pressed={tab === "audit"} onClick={() => setTab("audit")}>Revision history</button>}
                {!synthetic && <button aria-pressed={tab === "documents"} onClick={() => setTab("documents")}>Documents</button>}
                <button aria-pressed={tab === "ai"} onClick={() => setTab("ai")}>AI Financial Analyst</button>
                <button aria-pressed={tab === "integrated"} onClick={() => setTab("integrated")}>Integrated Investigation</button>
              </div>
              {tab === "ratios" && <div className="method-stack">
                <section className="panel"><div className="panel-head"><div><h3>Eight Beneish components</h3><p>Intercept −4.840 plus weighted contributions</p></div></div><RatioTable values={period.beneish.indices} coefficients/></section>
                <section className="panel"><div className="panel-head"><div><h3>Review signals</h3><p>{period.coverage} of 5 rules evaluated · {period.flag_count} flagged</p></div><span className={"pill " + priorityTone(period.priority)}>{period.priority}</span></div><RatioTable values={period.signals}/></section>
                <ReceivablesComparisonPanel period={period}/>
                <FinancialContext entries={period.interpretations ?? []} ratios={[...period.signals, ...period.supplementary, ...period.beneish.indices]}/>
                <section className="panel"><div className="panel-head"><div><h3>Cash quality and financial context</h3><p>Coursework ratios and year-over-year measures</p></div></div><RatioTable values={period.supplementary}/></section>
              </div>}
              {tab === "altman" && <AltmanPanel result={period.altman} editable={!synthetic && !!catalog} edit={() => setDialog("edit")}/>}
              {tab === "mapping" && <Completeness entries={period.financial_inputs} year={period.year}
                scope={period.basis + " · " + period.currency} years={availableYears}
                filings={statements.find(row => row.fiscal_year === period.year)?.source.split(" · ") ?? []}/>}
              {tab === "history" && <Timeline periods={periods} inspect={year => { setFY(year); setTab("ratios"); detailAnchor.current?.scrollIntoView({ behavior: "smooth" }); }}/>}
              {tab === "digits" && <>
                <div className="history-filters digit-controls">
                  <label>Digit population<select aria-label="Digit population" value={digitMode === "legacy" && !active.analysis.benford ? "year" : digitMode} onChange={e => setDigitMode(e.target.value)}>
                    {!synthetic && <option value="statement">Automatic financial statement sample</option>}
                    <option value="year">FY {period.year} transaction sample</option><option value="pool">Pool compatible transaction years</option>
                    {active.analysis.benford && <option value="legacy">Unassigned / demonstration sample</option>}
                  </select></label>
                  {digitMode === "pool" && digitResults?.years.length ? <span>Available samples: {digitResults.years.join(", ")}</span> : null}
                </div>
                {scopedDigits && !digitResults && <p className={digitError ? "form-error" : "review-note"} role="status">{digitError || "Evaluating the selected digit population…"}</p>}
                {digitMode === "pool" && digitResults?.pool_reason && <p className="review-note">{digitResults.pool_reason}</p>}
                {digitMode === "statement" ? <StatementDigitPanel id={active.id} series={active.analysis.series} year={period.year}
                  rangeStart={start} rangeEnd={end} synthetic={synthetic}/> :
                  <DigitPanel result={selectedDigits ?? null} synthetic={synthetic} onAdd={() => setDialog("digits")}/>}
              </>}
              {tab === "inputs" && <StatementEvidence periods={statements} financial={catalog?.financial ?? {}} documented={catalog?.documented ?? {}}/>}
              {tab === "documents" && !synthetic && <DocumentsPanel key={active.id} caseId={active.id} cases={list}/>}
              {tab === "integrated" && <IntegratedPanel key={JSON.stringify([active.id, synthetic, active.analysis.series, start, period.year, revision])}
                caseId={active.id} reviewFinancial={() => setDialog("edit")} reviewFiling={() => setTab("documents")}
                selection={{ synthetic, series: active.analysis.series,
                  start: Math.max(start ?? availableYears[0], period.year - 4), end: period.year }}/>}
              {tab === "ai" && <AnalystPanel key={JSON.stringify([active.id, synthetic, active.analysis.series, start, period.year, revision])}
                caseId={active.id} company={active.case.company} selection={{ synthetic, series: active.analysis.series,
                  start: Math.max(start ?? availableYears[0], period.year - 2), end: period.year }}/>}
              {tab === "audit" && !synthetic && <RevisionHistory key={active.id + active.analysis.series + period.year}
                company={active} year={period.year} documented={catalog?.documented ?? {}}/>}
            </>}
          </section>}
        </>}
        <footer><span>FinForensics AI</span><span>Research screening for Indian equities and IPOs</span></footer>
      </main>
    </div>
    {catalog && (dialog === "import" || dialog === "edit" && active) && <ImportDialog csvOnly={HOSTED_WORKSPACE} catalog={catalog} onClose={() => setDialog(null)} saved={onSaved}
      existing={dialog === "edit" ? active?.case : undefined} editPeriod={dialog === "edit" && period ?
        { year: period.year, basis: period.basis, currency: period.currency } : undefined}/>}
    {dialog === "digits" && active && period && <DigitsDialog id={active.id} years={availableYears} year={period.year} basis={period.basis} currency={period.currency}
      onClose={() => setDialog(null)} saved={result => {
        if (result.analysis.series === active.analysis.series) setDetail(result); else setRevision(value => value + 1);
        setDigitMode("year"); setDialog(null);
      }}/>}
  </div>;
}
