import { fixed, formatRatio, type Period } from "./api";

export const ranges = ["2Y", "3Y", "5Y", "7Y", "10Y", "All", "Custom"] as const;
export type Range = typeof ranges[number];

export function canSelectRange(range: Range, years: number[]) {
  if (range === "All" || range === "Custom") return years.length > 0;
  const length = Number.parseInt(range, 10);
  const end = years.at(-1) ?? 0;
  const available = new Set(years);
  return Array.from({ length }, (_, index) => end - index).every(year => available.has(year));
}

export function Timeline({ periods, inspect }: { periods: Period[]; inspect: (year: number) => void }) {
  return <section className="panel">
    <div className="panel-head"><div><h3>Year-wise review</h3><p>Compare flags and open the financial evidence for any period.</p></div></div>
    <div className="table-scroll"><table className="data-table ratio-table"><thead><tr><th>Fiscal year</th><th>Comparison</th><th>Beneish M-Score</th><th>CFO / PAT</th><th>Accruals</th><th>Review flags</th><th>Validation</th></tr></thead>
      <tbody>{[...periods].reverse().map(period => {
        const cash = period.signals.find(item => item.id === "CASH");
        const accruals = period.signals.find(item => item.id === "ACC");
        return <tr key={period.year}>
        <th scope="row"><button className="text-link" onClick={() => inspect(period.year)}>FY {period.year}</button></th>
        <td>{period.prior_year ? "FY " + period.prior_year : "Unavailable"}</td>
        <td><strong>{fixed(period.beneish.score, 3)}</strong>{period.beneish.flagged && <small className="danger">Review</small>}
          {period.beneish.reason && <small>{period.beneish.reason}</small>}</td>
        <td>{formatRatio(cash?.value ?? null, "multiple")}{cash?.unavailable_reason && <small>{cash.unavailable_reason}</small>}</td>
        <td>{formatRatio(accruals?.value ?? null, "percent")}{accruals?.unavailable_reason && <small>{accruals.unavailable_reason}</small>}</td>
        <td>{period.flag_count} of {period.coverage} evaluated <small>{period.signals.filter(item => item.flagged).map(item => item.label).join(", ") || "—"}</small></td>
        <td>{period.warnings.length ? <details><summary>{period.warnings.length} {period.warnings.length === 1 ? "warning" : "warnings"}</summary>{period.warnings.map(warning =>
          <small key={warning}>{warning}</small>)}</details> : "—"}</td>
      </tr>})}</tbody></table></div>
  </section>;
}
