"use client";

import { useEffect, useState } from "react";
import { API, fixed, request, type Detail, type RevisionEntry, type RevisionField, type RevisionPage, type SourceTrace } from "./api";
import { inputIssueLabels } from "./input-evidence";

const changeLabels: Record<RevisionField["change"], string> = {
  added: "Added", removed: "Removed", modified: "Modified", evidence_changed: "Evidence changed",
  unchanged: "Unchanged", unavailable: "Current unavailable"
};
const percentageReasons: Record<NonNullable<RevisionField["percentage_reason"]>, string> = {
  current_unavailable: "Current statement unavailable", missing_amount: "An amount is missing",
  zero_baseline: "Archived amount is zero", negative_baseline: "Archived amount is negative",
  non_finite: "Input or change is outside the numeric range", different_fiscal_close: "Fiscal closing months differ",
  different_fiscal_interval: "Disclosed fiscal dates differ", unavailable_input: "An amount could not be validated",
  numerical_underflow: "Nonzero change is too small to represent"
};

function Trace({ trace }: { trace: SourceTrace | null }) {
  const raw = trace?.raw_value ?? trace?.raw;
  return trace ? <small>{trace.file} · {trace.sheet}!{trace.cell}<br/>{trace.label} · {trace.unit}
    {raw != null && <> · raw {raw}</>}</small> : <small>Cell provenance unavailable</small>;
}

function Revision({ item, documented }: { item: RevisionEntry; documented: Record<string, string> }) {
  const [all, setAll] = useState(false);
  const changed = item.fields.filter(field => field.change !== "unchanged");
  const rows = all ? item.fields : changed;
  const columns = [
    { title: "Archived version", statement: item.previous, warnings: item.previous_reconciliation },
    { title: "Current saved version", statement: item.current, warnings: item.current_reconciliation }
  ];
  return <details className="workbook-block">
    <summary><strong>FY {item.previous.fiscal_year} · {item.previous.basis} · {item.previous.currency}</strong>
      <span>Revision #{item.revision_id} · Archived {item.archived_at} · {changed.length} field changes</span></summary>
    <div className="workbook-body form-stack">
      <div className="audit-sources">
        {columns.map(({ title, statement, warnings }) => <section key={title}>
          <h4>{title}</h4>
          {statement ? <><p>{statement.source}</p>
            <p>Fiscal closing month {statement.end_month ?? "unavailable"} · Stored restatement marker {statement.restated ? "Yes" : "No"}</p>
            {statement.fiscal_end && <p>Disclosed fiscal dates {statement.fiscal_start ?? "Unknown start"} to {statement.fiscal_end}</p>}
            {Object.entries(statement.documented_inputs ?? {}).map(([field, input]) => <p key={field}>
              {documented[field]} · {input.raw} {input.unit} {statement.currency}<br/><small>{input.reference}</small></p>)}
            {statement.market_equity && <p>Market equity {fixed(statement.market_equity.value)} crore {statement.currency}
              {" · "}{statement.market_equity.as_of} · {statement.market_equity.source}</p>}
            {!!warnings.length && <ul>{warnings.map(warning => <li key={warning}>{warning}</li>)}</ul>}
          </> : <p>Current statement unavailable.</p>}
        </section>)}
      </div>
      <p>Amounts are in crore {item.previous.currency}. Change is current minus archived.</p>
      <label className="checkbox"><input type="checkbox" checked={all} onChange={event => setAll(event.target.checked)}/> Include unchanged amounts</label>
      {rows.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label="Revision field comparison"><table className="data-table audit-table">
        <thead><tr>{["Field", "Change", "Archived", "Current", "Absolute change", "Percentage change"].map(label =>
          <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{rows.map(field => <tr key={field.field}><th scope="row">{field.label}</th>
          <td><span className={"pill neutral audit-change-" + field.change}>
            {changeLabels[field.change]}</span></td>
          <td>{field.previous == null ? "Missing" : fixed(field.previous)}
            {field.previous_reason_code && <small>{inputIssueLabels[field.previous_reason_code]}</small>}
            <Trace trace={field.previous_source}/></td>
          <td>{item.current === null ? "Unavailable" : field.current == null ? "Missing" : fixed(field.current)}
            {field.current_reason_code && <small>{inputIssueLabels[field.current_reason_code]}</small>}
            <Trace trace={field.current_source}/></td>
          <td>{fixed(field.absolute_change)}</td>
          <td>{field.percentage_change == null ? (field.percentage_reason ? percentageReasons[field.percentage_reason] : "Unavailable")
            : fixed(field.percentage_change) + "%"}</td>
        </tr>)}</tbody>
      </table></div> : <p>No changes in recorded amounts or field evidence for this comparison. Review the statement metadata above.</p>}
    </div>
  </details>;
}

export function RevisionHistory({ company, year, documented }: { company: Detail; year: number; documented: Record<string, string> }) {
  const [series, setSeries] = useState(company.analysis.series);
  const [fiscalYear, setFiscalYear] = useState(String(year));
  const [cursors, setCursors] = useState<number[]>([]);
  const [reload, setReload] = useState(0);
  const [response, setResponse] = useState<{ key: string; data?: RevisionPage; error?: string }>();
  const params = new URLSearchParams({ limit: "10" });
  if (series) params.set("series", series);
  if (fiscalYear) params.set("year", fiscalYear);
  const cursor = cursors.at(-1);
  if (cursor !== undefined) params.set("before_id", String(cursor));
  const root = "/api/cases/" + encodeURIComponent(company.id) + "/revisions";
  const path = root + "?" + params;
  const requestKey = path + "#" + reload;

  useEffect(() => {
    const controller = new AbortController();
    request<RevisionPage>(path, { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setResponse({ key: requestKey, data });
    }).catch((error: Error) => {
      if (!controller.signal.aborted) setResponse({ key: requestKey, error: error.message });
    });
    return () => controller.abort();
  }, [path, requestKey]);

  const loaded = response?.key === requestKey ? response : undefined;
  const years = [...new Set(company.series.filter(item => !series || item.id === series).flatMap(item => item.years))].sort((a, b) => b - a);
  const next = loaded?.data?.next_before_id;
  return <section className="panel audit-panel" aria-labelledby="audit-heading">
    <div className="panel-head"><div><h3 id="audit-heading">Revision history</h3>
      <p>Previous snapshots compared with the current saved statement.</p></div></div>
    <div className="form-stack workbook-body">
      <p className="review-note">An archive records a change accepted in FinForensics. Issuer announcement dates and reasons are unavailable.
        The stored restatement marker can also reflect an application-level replacement. A revision alone does not establish irregularity.</p>
      <div className="history-filters">
        <label>Audit reporting series<select aria-label="Audit reporting series" value={series} onChange={event => {
          setSeries(event.target.value); setFiscalYear(""); setCursors([]);
        }}><option value="">All reporting series</option>{company.series.map(item =>
          <option key={item.id} value={item.id}>{item.basis} · {item.currency}</option>)}</select></label>
        <label>Audit fiscal year<select aria-label="Audit fiscal year" value={fiscalYear} onChange={event => {
          setFiscalYear(event.target.value); setCursors([]);
        }}><option value="">All fiscal years</option>{years.map(option => <option key={option}>{option}</option>)}</select></label>
        {!!loaded?.data?.items.length && <a className="button outline" href={API + root + "/export?" + params}>Download page CSV</a>}
      </div>
      {!loaded && <p role="status">Loading revision history…</p>}
      {loaded?.error && <div><p className="form-error" role="alert">{loaded.error}</p>
        <button type="button" className="button outline" onClick={() => setReload(value => value + 1)}>Retry</button></div>}
      {loaded?.data && <><p role="status">{loaded.data.items.length ? loaded.data.items.length + " archived versions on this page." : "No archived versions for this selection."}</p>
        {loaded.data.items.map(item => <Revision key={item.revision_id} item={item} documented={documented}/>)}</>}
      {(cursors.length > 0 || next != null) && <div className="form-actions">
        <button type="button" className="button outline" disabled={!loaded || !cursors.length} onClick={() => setCursors(list => list.slice(0, -1))}>Newer page</button>
        <button type="button" className="button outline" disabled={next == null} onClick={() => {
          if (next != null) setCursors(list => [...list, next]);
        }}>Older page</button>
      </div>}
    </div>
  </section>;
}
