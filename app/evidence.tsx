"use client";

import { Fragment, useState } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, ReferenceLine, Line, ComposedChart, Legend,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { currency, fixed, formatRatio, type Benford, type FinancialInterpretation, type Period, type Ratio, type Statement } from "./api";
import { Icon } from "./icons";
import { Inputs, inputIssueLabels } from "./input-evidence";

const viewOptions = [
  ["m", "Beneish M-Score"], ["altman", "Altman financial distress"], ["cash_pat", "CFO versus PAT"], ["CASH", "Cash conversion"], ["ACC", "Accruals"],
  ["receivables-comparison", "Receivables versus revenue growth"], ["REC", "Receivables gap (legacy rule)"], ["INV", "Inventory gap"], ["LEV", "Debt to assets"],
  ...["DSRI", "GMI", "AQI", "SGI", "DEPI", "SGAI", "LVGI", "TATA"].map(key => [key, key] as const)
] as const;

export function TrendChart({ periods }: { periods: Period[] }) {
  const [metric, setMetric] = useState<string>("m");
  const sample = periods.at(-1);
  const descriptive = metric === "receivables-comparison";
  const find = (period?: Period) => period && [...period.signals, ...period.beneish.indices, ...period.supplementary].find(item => item.id === metric);
  const threshold = metric === "m" ? sample?.beneish.threshold : metric === "altman" ? sample?.altman?.distress : find(sample)?.threshold;
  const upperThreshold = metric === "altman" ? sample?.altman?.safe : null;
  const unit = metric === "m" || metric === "altman" ? "score" : descriptive ? "percentage_points" : find(sample)?.unit ?? "multiple";
  const actual = new Map(periods.map(period => [period.year, period]));
  const firstYear = periods[0]?.year ?? 0;
  const plot = Array.from({ length: sample ? sample.year - firstYear + 1 : 0 }, (_, index) => {
    const year = firstYear + index;
    const period = actual.get(year);
    return {
      year: "FY " + year,
      value: metric === "m" ? period?.beneish.score ?? null : metric === "altman" ? period?.altman?.score ?? null :
        descriptive ? period?.receivables_comparison.value ?? null : find(period)?.value ?? null,
      CFO: period?.cfo ?? null, PAT: period?.pat ?? null,
    };
  });
  const chartValue = (value: number | null) => unit === "score" ? fixed(value) : formatRatio(value, unit);
  const maxMagnitude = Math.max(0, ...plot.map(point => Math.abs(point.value ?? 0)));
  const axisScale = maxMagnitude > 1e100 ? maxMagnitude : 1;
  const chartData = plot.map(point => ({ ...point, plotted: point.value == null ? null : point.value / axisScale }));
  const unavailable = metric === "m" ? sample?.beneish.reason : metric === "altman" ? sample?.altman?.reason :
    descriptive ? sample?.receivables_comparison.reason : find(sample)?.unavailable_reason;
  return <section className="panel trend-panel">
    <div className="panel-head">
      <div><h3>Historical signals</h3><p>{threshold == null ? "Annual observations" : metric === "altman" ? "Dashed lines mark distress zone boundaries" : "Dashed line marks the review threshold"}</p></div>
      <select aria-label="Trend metric" value={metric} onChange={event => setMetric(event.target.value)}>
        {[...viewOptions, ...(sample?.supplementary.map(item => [item.id, item.label]) ?? [])].map(([value, label]) => <option value={value} key={value}>{label}</option>)}
      </select>
    </div>
    {metric === "cash_pat" && plot.some(point => point.CFO !== null || point.PAT !== null) ? <div className="trend-chart">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <ComposedChart data={plot} margin={{ top: 10, right: 16, left: 4 }}>
          <CartesianGrid vertical={false} stroke="#e4ecef"/>
          <XAxis dataKey="year" axisLine={false} tickLine={false} minTickGap={22}/>
          <YAxis width={75} tickFormatter={value => currency.format(Number(value))}/>
          <Tooltip formatter={value => currency.format(Number(value)) + " crore " + sample?.currency}/>
          <Legend/>
          <Line dataKey="CFO" stroke="#087d6a" strokeWidth={2.5} connectNulls={false} isAnimationActive={false}/>
          <Line dataKey="PAT" stroke="#7451a6" strokeWidth={2.5} connectNulls={false} isAnimationActive={false}/>
        </ComposedChart>
      </ResponsiveContainer>
    </div> : plot.some(point => point.value !== null) ? <div className="trend-chart">
      <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
        <AreaChart data={chartData} margin={{ top: 13, right: 18, bottom: 0, left: 3 }}>
          <defs><linearGradient id="trend-fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#21ab92" stopOpacity={.4}/><stop offset="100%" stopColor="#21ab92" stopOpacity={.04}/></linearGradient></defs>
          <CartesianGrid vertical={false} stroke="#e4ecef"/>
          <XAxis dataKey="year" axisLine={false} tickLine={false} tick={{ fill: "#526579", fontSize: 12 }} tickMargin={9} minTickGap={22}/>
          <YAxis width={69} domain={[(minimum: number) => Math.min(threshold == null ? minimum : threshold / axisScale, minimum) - .05,
            (maximum: number) => Math.max((upperThreshold ?? threshold) == null ? maximum : (upperThreshold ?? threshold)! / axisScale, maximum) + .05]}
            axisLine={false} tickLine={false} tick={{ fill: "#526579", fontSize: 11 }}
            tickFormatter={value => axisScale === 1 ? chartValue(Number(value)) : fixed(Number(value), 1)}/>
          <Tooltip formatter={(_value, _name, item) => [chartValue(item.payload.value), viewOptions.find(([key]) => key === metric)?.[1] ?? find(sample)?.label]}/>
          {threshold != null && <ReferenceLine y={threshold / axisScale} stroke="#b36f29" strokeDasharray="5 4"/>}
          {upperThreshold != null && <ReferenceLine y={upperThreshold / axisScale} stroke="#087d6a" strokeDasharray="5 4"/>}
          <Area type="linear" dataKey="plotted" stroke="#087d6a" strokeWidth={2.6} fill="url(#trend-fill)" connectNulls={false} isAnimationActive={false} dot={{ r: 4, strokeWidth: 2, fill: "#fff" }}/>
        </AreaChart>
      </ResponsiveContainer>
    </div> : <div className="chart-empty">{unavailable ?? "No available observations for the selected signal."}</div>}
    <p className="trend-caption">{metric === "cash_pat" ? "Amounts in crore " + sample?.currency + ". Gaps indicate unavailable observations." :
      "Gaps indicate unavailable observations." + (axisScale === 1 ? "" : " Multiply axis ticks by " + fixed(axisScale) + ". Hover for the original value.")}</p>
  </section>;
}

const comparisonScopes = {
  disclosed_intervals: "Disclosed fiscal intervals checked",
  disclosed_closes: "Closing dates checked. Full period duration is unavailable.",
  closing_month: "Closing months match. Full fiscal dates are unavailable."
};

export function ReceivablesComparisonPanel({ period }: { period: Period }) {
  const comparison = period.receivables_comparison;
  return <section className="panel" aria-labelledby="receivables-comparison-heading">
    <div className="panel-head"><div><h3 id="receivables-comparison-heading">Receivables versus revenue growth</h3>
      <p>Descriptive comparison · FY {period.year}{period.prior_year && " vs FY " + period.prior_year} · {period.basis} · {period.currency}</p></div></div>
    <div className="workbook-body form-stack">
      {comparison.value == null ? <p role="status">{comparison.reason}</p> : <>
        <dl className="meta-grid">
          <div><dt>Net trade receivables growth</dt><dd>{formatRatio(comparison.receivables_growth, "percent")}</dd></div>
          <div><dt>Net operating revenue growth</dt><dd>{formatRatio(comparison.revenue_growth, "percent")}</dd></div>
          <div><dt>Growth gap</dt><dd>{formatRatio(comparison.value, comparison.unit)}</dd></div>
        </dl>
        {comparison.investigation_lead ? <p>Investigation lead. Check billing timing, credit terms, ageing and subsequent collections for evidence that could explain or challenge the difference.</p>
          : <p>The receivables growth rate did not exceed the revenue growth rate. This comparison alone does not assess collectability.</p>}
        <p>This observation does not change the weighted review score.</p>
      </>}
      <details className="panel-details"><summary>Formula and source inputs</summary>
        <p>{comparison.formula} · {comparison.id} · {comparison.methodology_id}</p>
        {comparison.scope && <p>{comparisonScopes[comparison.scope]}</p>}
        <Inputs entries={comparison.inputs}/>
      </details>
    </div>
  </section>;
}

function thresholdText(ratio: Ratio) {
  return ratio.threshold === null ? "—" : (ratio.direction === "above" ? "> " : "< ") + formatRatio(ratio.threshold, ratio.unit);
}

export function FinancialContext({ entries, ratios }: { entries: FinancialInterpretation[]; ratios: Ratio[] }) {
  if (!entries.length) return null;
  const labels = new Map(ratios.map(ratio => [ratio.id, ratio.label]));
  const tones = {
    potentially_favourable: ["low", "Potentially favourable"],
    context: ["neutral", "Context"],
    review: ["neutral", "Needs review"],
  };
  return <section className="panel">
    <div className="panel-head"><div><h3>Financial interpretation</h3><p>Contextual observations are separate from the numerical review score.</p></div></div>
    <div className="table-scroll"><table className="data-table">
      <thead><tr><th>Observation</th><th>Interpretation</th></tr></thead>
      <tbody>{entries.map(entry => <tr key={entry.code}>
        <th scope="row">{entry.title}</th>
        <td><span className={"pill " + tones[entry.tone][0]}>{tones[entry.tone][1]}</span>
          <p>{entry.message}</p>
          {!!entry.related_metrics.length && <small>Related measures · {entry.related_metrics.map(id => labels.get(id) ?? id).join(", ")}</small>}
        </td>
      </tr>)}</tbody>
    </table></div>
  </section>;
}

export function RatioTable({ values, coefficients = false }: { values: Ratio[]; coefficients?: boolean }) {
  return <div className="table-scroll"><table className="data-table ratio-table">
    <thead><tr><th>Ratio and formula</th><th>Observed</th><th>Review threshold</th>{coefficients && <th>Coefficient / impact</th>}<th>Assessment</th></tr></thead>
    <tbody>{values.map(ratio => <Fragment key={ratio.id}><tr>
      <th scope="row"><span className="ratio-name">{ratio.label} <code>{ratio.id}</code></span><small>{ratio.formula}</small></th>
      <td><strong>{formatRatio(ratio.value, ratio.unit)}</strong></td><td>{thresholdText(ratio)}</td>
      {coefficients && <td>{fixed(ratio.coefficient, 3)} / {fixed(ratio.contribution, 3)}
        {ratio.value != null && ratio.contribution_reason_code === "non_finite" && <small>Non-finite weighted contribution.</small>}</td>}
      <td>{ratio.value === null ? <span className="pill neutral">Unavailable</span> : ratio.flagged ?
        <span className="pill high">Review</span> : ratio.threshold === null ? <span className="pill neutral">Context</span> : <span className="pill low">Within threshold</span>}
        <small>{ratio.unavailable_reason ?? ratio.explanation}</small></td>
    </tr>{!!ratio.inputs?.length && <tr><td colSpan={coefficients ? 5 : 4}>
      <details className="panel-details"><summary>{ratio.id} inputs and source mapping</summary>
        {ratio.value == null && ratio.recommended_action && <p>{ratio.recommended_action}</p>}
        <Inputs entries={ratio.inputs}/>
      </details>
    </td></tr>}</Fragment>)}</tbody>
  </table></div>;
}

export function DigitPanel({ result, synthetic, onAdd }: { result: Benford | null; synthetic: boolean; onAdd: () => void }) {
  return <section className="panel">
    <div className="panel-head"><div><h3>Benford first-digit analysis</h3><p>Goodness of fit for a reviewed population of monetary amounts</p></div>
      {!synthetic && <button className="button outline" onClick={onAdd}><Icon name="plus"/>{result ? "Replace sample" : "Add sample"}</button>}
    </div>
    {!result ? <div className="empty-state">Add a reviewed sample of monetary amounts to compare the observed digits with Benford’s distribution.</div> : <>
      <div className="digit-intro"><strong>{result.name}</strong> <span>· {result.source}</span>
        <span className={"pill " + (result.flagged ? "high" : result.suitable ? "low" : "neutral")}>
          {result.flagged ? "Deviation flagged" : result.suitable ? "No significant deviation" : "Descriptive sample only"}
        </span>
      </div>
      <div className="digit-metrics">
        {[["Observations", result.n.toLocaleString("en-IN")], ["Discrete KS D", fixed(result.statistic, 4)],
          ["Monte Carlo p", fixed(result.p_value, 5)], ["Excluded observations", result.excluded]].map(([label, value]) =>
          <div key={label}><span>{label}</span><strong>{value}</strong></div>)}
      </div>
      {result.reasons.length > 0 && <ul className="diagnostics">{[...new Set([result.reason, ...result.reasons])].filter(Boolean).map(reason => <li key={reason}>{reason}</li>)}</ul>}
      <div className="digit-chart"><ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
        <BarChart data={result.digits} margin={{ top: 12, right: 12, bottom: 1, left: 0 }} barGap={4}>
          <CartesianGrid vertical={false} stroke="#e4ecef"/>
          <XAxis dataKey="digit" axisLine={false} tickLine={false}/><YAxis axisLine={false} tickLine={false} tickFormatter={value => fixed(value * 100, 0) + "%"}/>
          <Tooltip formatter={value => fixed(Number(value) * 100, 2) + "%"}/>
          <Bar dataKey="observed" name="Observed" fill="#078b75" radius={[4,4,0,0]} isAnimationActive={false}/>
          <Bar dataKey="expected" name="Expected" fill="#a8b9d6" radius={[4,4,0,0]} isAnimationActive={false}/>
        </BarChart>
      </ResponsiveContainer></div>
      <div className="chart-key"><span><i/> Observed</span><span><i/> Benford expected</span></div>
      <details className="panel-details"><summary>Digit counts and test settings</summary>
        <div className="table-scroll"><table className="data-table"><thead><tr><th>Digit</th><th>Count</th><th>Observed</th><th>Expected</th><th>Cumulative gap</th></tr></thead>
          <tbody>{result.digits.map(digit => <tr key={digit.digit}><td>{digit.digit}</td><td>{digit.count}</td>
            <td>{result.n ? formatRatio(digit.observed, "percent") : "—"}</td><td>{formatRatio(digit.expected, "percent")}</td>
            <td>{formatRatio(digit.cumulative_gap, "percentage_points")}</td></tr>)}</tbody></table></div>
        <p>Simulations {result.trials.toLocaleString("en-IN")} · α {result.alpha} · Amount range {fixed(result.orders_of_magnitude)} orders of magnitude.</p>
        <p>Coursework comparison using three-significant-digit amounts and rounded expected frequencies. D = {fixed(result.coursework_d, 4)}, continuous cutoff = {fixed(result.coursework_cutoff, 4)}. The app tests unrounded leading digits with the discrete Monte Carlo p-value.</p>
      </details>
    </>}
  </section>;
}

export function StatementEvidence({ periods, financial, documented }: {
  periods: Statement[]; financial: Record<string, string>; documented: Record<string, string>;
}) {
  return <section className="panel">
    <div className="panel-head"><div><h3>Source figures</h3><p>Financial inputs in crore {periods[0]?.currency}. Expand a mapped value to see its source.</p></div></div>
    <div className="table-scroll"><table className="data-table ratio-table history-table"><thead><tr><th>Financial field</th>{periods.map(row => <th key={row.fiscal_year}>FY {row.fiscal_year}</th>)}</tr></thead>
      <tbody>
        <tr><th>Reporting basis</th>{periods.map(row => <td key={row.fiscal_year}>{row.basis}</td>)}</tr>
        <tr><th>Filing reference</th>{periods.map(row => <td key={row.fiscal_year}>{row.source}</td>)}</tr>
        {periods.some(row => row.fiscal_end) && <tr><th>Disclosed fiscal dates</th>{periods.map(row => <td key={row.fiscal_year}>
          {row.fiscal_start && row.fiscal_start + " to "}{row.fiscal_end ?? "Unavailable"}</td>)}</tr>}
        {Object.entries(financial).map(([key, label]) => <tr key={key}><th scope="row">{label}</th>{periods.map(row => {
          const amount = row.amounts[key] == null ? "—" : currency.format(row.amounts[key]!);
          const trace = row.provenance[key];
          const issue = row.amount_issues[key];
          return <td key={row.fiscal_year}>{trace ? <details><summary>{amount}</summary><small>{trace.file} · {trace.sheet}!{trace.cell}<br/>
            {trace.label} · {trace.raw_value ?? trace.raw ?? "blank"} {trace.unit}</small></details> : amount}
            {issue && <small>{inputIssueLabels[issue]}</small>}</td>;
        })}</tr>)}
      </tbody></table></div>
    {periods.some(row => Object.keys(row.documented_inputs ?? {}).length) && <details className="panel-details workbook-body">
      <summary>Documented inputs</summary>
      <ul>{periods.flatMap(row => Object.entries(row.documented_inputs ?? {}).map(([field, item]) =>
        <li key={row.fiscal_year + field}>FY {row.fiscal_year} · {documented[field]} · {item.raw} {item.unit} {row.currency}<br/>
          <small>{item.reference}</small></li>))}</ul>
    </details>}
  </section>;
}
