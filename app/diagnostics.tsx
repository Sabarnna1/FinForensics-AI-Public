"use client";

import { useEffect, useState } from "react";
import { currency, fixed, request, type AltmanResult, type FinancialInput, type StatementDigits } from "./api";
import { DigitPanel, RatioTable } from "./evidence";

import { Inputs } from "./input-evidence";

export function Completeness({ entries, filings, year, scope, years }: {
  entries: FinancialInput[]; filings: string[]; year: number; scope: string; years: number[];
}) {
  const [onlyMissing, setOnlyMissing] = useState(false);
  const missing = entries.filter(item => item.status === "missing").length;
  const derived = entries.filter(item => item.status === "derived").length;
  return <section className="panel">
    <div className="panel-head"><div><h3>Financial data completeness</h3>
      <p>FY {year} · {scope} · {entries.length - missing - derived} available · {derived} derived · {missing} missing</p></div></div>
    <div className="panel-head"><div><p><strong>Available years</strong> {years.join(", ")}</p>
      <p><strong>Sources for FY {year}</strong> {filings.join(" · ") || "No filing references"}</p></div>
      <label><input type="checkbox" checked={onlyMissing} onChange={e => setOnlyMissing(e.target.checked)}/> Missing fields only</label>
    </div>
    <Inputs entries={onlyMissing ? entries.filter(item => item.status === "missing") : entries}/>
  </section>;
}

export function AltmanPanel({ result, editable, edit }: { result: AltmanResult | null; editable: boolean; edit: () => void }) {
  return <section className="panel">
    <div className="panel-head"><div><h3>Altman financial distress</h3><p>{result?.model ?? "Model selection requires confirmed issuer classification."}</p></div>
      {editable && <button className="button outline" onClick={edit}>Edit model inputs</button>}</div>
    <div className="panel-head"><div><strong>{fixed(result?.score, 3)}</strong> {result?.zone && <span className="pill neutral">{result.zone}</span>}
      {result?.reason && <p>{result.reason}</p>}
      {result?.applicability && <p>Applicable issuer type · {result.applicability.replaceAll("_", " ")}</p>}
      {result?.distress != null && <p>Distress below {result.distress}. {result.safe != null ? "Safe above " + result.safe + ". Boundary values are in the grey zone." : "Values at or above the cutoff have no separate zone in this implementation."}</p>}
      {result?.market_equity && <p>Market equity · {currency.format(result.market_equity.value)} crore · {result.market_equity.as_of} · {result.market_equity.source}</p>}
      <p>Financial distress is shown separately from earnings manipulation flags. Use the historical chart selector to track Altman scores.</p>
    </div></div>
    {!!result?.components.length && <RatioTable values={result.components} coefficients/>}
  </section>;
}

export function StatementDigitPanel({ id, series, year, rangeStart, rangeEnd, synthetic }: {
  id: string; series: string; year: number; rangeStart?: number; rangeEnd?: number; synthetic: boolean;
}) {
  const [statement, setStatement] = useState("Balance sheet");
  const [pooled, setPooled] = useState(false);
  const params = new URLSearchParams({ series, statement, synthetic: String(synthetic) });
  const start = pooled ? rangeStart : year;
  const end = pooled ? rangeEnd : year;
  if (start != null) params.set("start", String(start));
  if (end != null) params.set("end", String(end));
  const url = "/api/cases/" + encodeURIComponent(id) + "/statement-digits?" + params.toString();
  const [loaded, setLoaded] = useState<{ url: string; result?: StatementDigits; error?: string } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    request<StatementDigits>(url, { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) setLoaded({ url, result });
    }).catch(error => {
      if (!controller.signal.aborted) setLoaded({ url, error: error.message });
    });
    return () => controller.abort();
  }, [url]);
  const data = loaded?.url === url ? loaded : null;
  const result = data?.result;
  return <>
    <div className="history-filters digit-controls">
      <label>Statement population<select aria-label="Statement population" value={statement} onChange={e => setStatement(e.target.value)}><option>Balance sheet</option><option>Profit and loss</option><option>Cash flow</option></select></label>
      <label><input type="checkbox" checked={pooled} onChange={e => setPooled(e.target.checked)}/> Include selected year range</label>
    </div>
    {!data && <p role="status">Preparing source observation preview…</p>}
    {data?.error && <p className="form-error" role="alert">{data.error}</p>}
    {result && <>
      <section className="panel">
        <div className="panel-head"><div><h3>Automatic statement sample</h3>
          <p>{result.population} · {result.basis} · {result.currency} · {result.years.length ? result.years.join(", ") : "No imported observations"}</p>
          <p>{result.included} included · {Object.values(result.excluded).reduce((a,b) => a+b, 0)} excluded
            {result.magnitude && " · Absolute range " + currency.format(result.magnitude.min) + "–" + currency.format(result.magnitude.max) + " crore"}</p>
          {result.files.length > 0 && <p>Files · {result.files.join(", ")}</p>}
          <ul>{result.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>
        </div></div>
        {Object.keys(result.excluded).length > 0 && <div className="panel-head"><div><h4>Exclusion reasons</h4>
          {Object.entries(result.excluded).map(([name, n]) => <p key={name}>{name} · {n}</p>)}</div></div>}
        {!!result.entries.length && <details className="panel-details"><summary>Review individual source observations</summary>
          <div className="table-scroll"><table className="data-table"><thead><tr><th>FY</th><th>Source cell</th><th>Original value</th><th>Selection</th></tr></thead>
            <tbody>{result.entries.map((entry, i) => <tr key={entry.year + entry.source.file + entry.source.cell + i}>
              <td>{entry.year}</td><td>{entry.source.file} / {entry.source.sheet}!{entry.source.cell}<small>{entry.source.label}</small></td>
              <td>{entry.source.raw_value ?? entry.source.raw ?? "—"} {entry.source.unit}</td><td>{entry.reason ?? "Included"}</td></tr>)}</tbody>
          </table></div></details>}
      </section>
      {result.result && <DigitPanel result={{
        ...result.result, reasons: result.result.reasons.filter(reason => !result.reasons.includes(reason))
      }} synthetic onAdd={() => {}}/>}
    </>}
  </>;
}
