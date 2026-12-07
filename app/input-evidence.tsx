import { currency, type FinancialInput } from "./api";

export const inputIssueLabels = {
  non_finite: "Non-finite input", invalid_input: "Invalid source amount", missing_formula_cache: "Formula has no cached value"
};

export function Inputs({ entries }: { entries: FinancialInput[] }) {
  return <div className="table-scroll"><table className="data-table">
    <thead><tr><th>Required field</th><th>FY</th><th>Value</th><th>Mapping and source</th></tr></thead>
    <tbody>{entries.map(item => <tr key={item.field + ":" + item.year}>
      <td>{item.label}</td><td>{item.year}</td><td>{item.value == null ? "Unavailable" : currency.format(item.value)}
        <small>{item.status === "derived" ? "Derived" : item.status === "available" ? "Available" : "Missing"}</small></td>
      <td>{item.formula && <div>{item.formula}</div>}
        {item.reason && <small>{item.reason}</small>}
        {item.missing_dependencies?.length > 0 && <small>Missing {item.missing_dependencies.join(", ")}</small>}
        {item.sources.length ? item.sources.map(source => <small key={source.file + source.sheet + source.cell}>
          {source.file} / {source.sheet}!{source.cell} · {source.label} · {source.raw_value ?? source.raw ?? "blank"} {source.unit}
        </small>) : item.filing ? <small>{item.filing}</small> : null}
      </td>
    </tr>)}</tbody>
  </table></div>;
}

