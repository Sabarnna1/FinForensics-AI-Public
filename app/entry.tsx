"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { API, json, request, upload, type AltmanVariant, type Basis, type CompanyCase, type CompanyMeta, type CompanyType, type Detail, type FieldCatalog, type Preview, type SaveCase, type Summary } from "./api";
import { Icon } from "./icons";
import { FilePicker, financialFileBytes } from "./file-picker";
import { blankMeta, MetaFields, reportingUnits, WorkbookForm } from "./workbook";
import type { components } from "./api.generated";

const metadataLabels: Record<string, string> = {
  symbol: "Ticker / case symbol", company: "Company name", universe: "Universe", sector: "Sector",
  fiscal_year: "Fiscal year ending", basis: "Reporting basis", source: "Filing reference",
  currency: "Reporting currency", unit: "Source amount unit", end_month: "Fiscal closing month", restated: "Restated",
  fiscal_start: "Exact fiscal start", fiscal_end: "Exact fiscal end",
};

export function Modal({ title, children, close }: { title: string; children: ReactNode; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
    return () => { if (dialog?.open) dialog.close(); };
  }, []);
  return <dialog ref={ref} aria-labelledby="dialog-title" onCancel={event => { event.preventDefault(); close(); }}>
    <header className="modal-head"><h2 id="dialog-title">{title}</h2><button className="icon-button" onClick={close} aria-label="Close"><Icon name="close"/></button></header>
    {children}
  </dialog>;
}

const defaultYear = new Date().getFullYear();
type DocumentedUnit = components["schemas"]["DocumentedAmount-Input"]["unit"];
type DocumentedDraft = { raw: string; unit: DocumentedUnit; reference: string };
const emptyDocumented: DocumentedDraft = { raw: "", unit: "crores", reference: "" };
type ManualPeriod = { year: number; basis: Basis; currency: string; month: number | null; source: string; restated: boolean; amounts: Record<string, string>;
  market: string; marketDate: string; marketSource: string; fiscalStart: string; fiscalEnd: string;
  documented: Record<string, DocumentedDraft> };
type PeriodSelection = Pick<ManualPeriod, "year" | "basis" | "currency">;

function manualPeriods(existing?: CompanyCase): ManualPeriod[] {
  return (existing?.statements ?? []).map(row => ({
    year: row.fiscal_year, basis: row.basis, currency: row.currency, month: row.end_month, source: row.source, restated: row.restated,
    market: row.market_equity ? String(row.market_equity.value) : "", marketDate: row.market_equity?.as_of ?? "", marketSource: row.market_equity?.source ?? "",
    fiscalStart: row.fiscal_start ?? "", fiscalEnd: row.fiscal_end ?? "",
    documented: Object.fromEntries(Object.entries(row.documented_inputs ?? {}).map(([key, item]) => [key, { ...item, raw: String(item.raw) }])),
    amounts: Object.fromEntries(Object.entries(row.amounts).map(([key, value]) => [key, value == null ? "" : String(value)]))
  })).sort((a, b) => b.year - a.year || a.basis.localeCompare(b.basis));
}

function emptyPeriod(year: number, basis: Basis = "Consolidated", currency = "INR"): ManualPeriod {
  return { year, basis, currency, month: null, source: "", restated: false, amounts: {}, market: "", marketDate: "", marketSource: "",
    fiscalStart: "", fiscalEnd: "", documented: {} };
}

function changedFiscalInterval(previous: ManualPeriod | undefined, current: ManualPeriod) {
  return previous != null && Boolean(
    previous.month && current.month && previous.month !== current.month ||
    previous.fiscalStart && current.fiscalStart && previous.fiscalStart !== current.fiscalStart ||
    previous.fiscalEnd && current.fiscalEnd && previous.fiscalEnd !== current.fiscalEnd
  );
}

function addsFiscalDates(previous: ManualPeriod | undefined, current: ManualPeriod) {
  return previous != null && Boolean(!previous.fiscalStart && current.fiscalStart || !previous.fiscalEnd && current.fiscalEnd);
}

function Manual({ catalog, existing, saved, editPeriod }: {
  catalog: FieldCatalog; existing?: CompanyCase; saved: (id: string) => void; editPeriod?: PeriodSelection;
}) {
  const [meta, setMeta] = useState<CompanyMeta>(existing ? { company: existing.company, symbol: existing.symbol, sector: existing.sector, universe: existing.universe } : blankMeta);
  const [periods, setPeriods] = useState(() => existing ? manualPeriods(existing) : [emptyPeriod(defaultYear)]);
  const [companyType, setCompanyType] = useState<CompanyType>(existing?.company_type ?? "unclassified");
  const [variant, setVariant] = useState<AltmanVariant | "">(existing?.altman_variant ?? "");
  const [selected, setSelected] = useState(() => Math.max(0, periods.findIndex(item =>
    !!editPeriod && item.year === editPeriod.year && item.basis === editPeriod.basis && item.currency === editPeriod.currency)));
  const [replace, setReplace] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const period = periods[selected];
  const original = manualPeriods(existing);
  const originalPeriod = (item: ManualPeriod) => original.find(row => row.year === item.year && row.basis === item.basis && row.currency === item.currency);
  const replacesInterval = periods.some(item => changedFiscalInterval(originalPeriod(item), item));
  const suppliesDates = periods.some(item => addsFiscalDates(originalPeriod(item), item));
  function change(next: Partial<ManualPeriod>) {
    if (next.fiscalStart !== undefined || next.fiscalEnd !== undefined || next.month !== undefined) setReplace(false);
    setPeriods(rows => rows.map((row, index) => index === selected ? { ...row, ...next } : row));
  }
  function changeDocumented(field: string, next: Partial<DocumentedDraft>) {
    change({ documented: { ...period.documented, [field]: { ...(period.documented[field] ?? emptyDocumented), ...next } } });
  }
  function addYear() {
    const next = Math.min(2199, Math.max(defaultYear, period.year, ...periods.map(row => row.year)) + 1);
    setSelected(periods.length);
    setPeriods(rows => [...rows, emptyPeriod(next, period.basis, period.currency)]);
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(""); setBusy(true);
    try {
      const populated = periods.filter(item => item.source.trim() || item.market.trim() || item.fiscalEnd || item.fiscalStart ||
        Object.values(item.amounts).some(value => value.trim()) || Object.values(item.documented).some(value => value.raw.trim() || value.reference.trim()));
      if (!populated.length || populated.some(item => !item.source.trim())) throw new Error("Enter a filing reference for every populated fiscal year.");
      if (populated.some(item => (item.market || item.marketDate || item.marketSource) && !(Number(item.market) > 0 && item.marketDate && item.marketSource.trim())))
        throw new Error("Enter a positive market equity amount, as-of date and source, or clear all three market fields.");
      if (!replace && populated.some(item => {
        const old = originalPeriod(item);
        return old && Object.entries(item.amounts).some(([field, value]) => !value.trim() && old.amounts[field]?.trim());
      })) throw new Error("Confirm a revision before clearing a previously saved amount.");
      const result = await request<Detail>("/api/cases?replace=" + replace, json("POST", { ...meta, company_type: companyType, altman_variant: variant || null, statements: populated.map(item => {
        const old = originalPeriod(item);
        const newInterval = changedFiscalInterval(old, item);
        if (newInterval && !replace) throw new Error("Confirm the revised fiscal interval and the source of each figure before saving.");
        if (addsFiscalDates(old, item) && (!replace || old?.source.trim() === item.source.trim()))
          throw new Error("Add a filing reference for the verified exact dates and confirm the revision to preserve the prior period.");
        if (item.fiscalStart && !item.fiscalEnd) throw new Error("Enter the exact fiscal end alongside the start date, or clear the start date.");
        const marketChanged = old ? old.market !== item.market || old.marketDate !== item.marketDate || old.marketSource !== item.marketSource : !!item.market;
        if (!newInterval && (old?.fiscalEnd && !item.fiscalEnd || old?.fiscalStart && !item.fiscalStart))
          throw new Error("Replace saved exact fiscal dates with documented dates for the revised period.");
        const documented = Object.fromEntries(Object.entries(item.documented).flatMap<[string, DocumentedDraft | null]>(([field, value]) => {
          const previous = old?.documented[field];
          if (!value.raw.trim()) return previous ? [[field, null]] : [];
          if (!value.reference.trim()) throw new Error("Enter a source reference for " + catalog.documented[field] + ".");
          return !newInterval && previous?.raw === value.raw && previous?.unit === value.unit && previous?.reference === value.reference ? [] : [[field, value]];
        }));
        return { fiscal_year: item.year, basis: item.basis, currency: item.currency, end_month: item.month, source: item.source, restated: item.restated,
          ...(item.fiscalEnd ? { fiscal_end: item.fiscalEnd, fiscal_start: item.fiscalStart || null } : {}),
          ...(Object.keys(documented).length ? { documented_inputs: documented } : {}),
          ...(newInterval || marketChanged ? { market_equity: item.market ? { value: Number(item.market), as_of: item.marketDate, source: item.marketSource } : null } : {}),
          amounts: Object.fromEntries(Object.entries(item.amounts).filter(([field, value]) => newInterval || !old || value !== old.amounts[field])) };
      }) } satisfies SaveCase));
      saved(result.id);
    } catch (error) { setError((error as Error).message); } finally { setBusy(false); }
  }
  return <form className="form-stack" onSubmit={submit}>
    <p>Enter amounts in crores of the selected currency. Add each available annual period and leave unavailable figures blank.</p>
    <MetaFields value={meta} change={setMeta} editing={Boolean(existing)}/>
    <div className="meta-grid">
      <label>Confirmed issuer type<select aria-label="Confirmed issuer type" value={companyType} onChange={e => { setCompanyType(e.target.value as CompanyType); setVariant(""); }}>
        <option value="unclassified">Unclassified</option><option value="public_manufacturing">Public manufacturing</option>
        <option value="nonfinancial_nonmanufacturing">Nonfinancial non-manufacturing</option><option value="financial">Financial institution</option>
      </select></label>
      <label>Altman model<select aria-label="Altman model" value={variant} onChange={e => setVariant(e.target.value as AltmanVariant | "")}>
        <option value="">Choose after confirming scope</option>
        {companyType === "public_manufacturing" && meta.universe === "Listed" && <>
          <option value="original">Original public-manufacturing Z</option><option value="fal">FAL classroom Altman</option>
        </>}
        {companyType === "nonfinancial_nonmanufacturing" && <option value="nonmanufacturing">Nonfinancial non-manufacturing Z″</option>}
      </select></label>
    </div>
    <div className="meta-grid">
      <label>Period to edit<select aria-label="Period to edit" value={selected} onChange={e => setSelected(Number(e.target.value))}>{periods.map((item, index) =>
        <option value={index} key={index}>FY {item.year} · {item.basis} · {item.currency}</option>)}</select></label>
      <button type="button" className="button outline self-end" onClick={addYear}><Icon name="plus"/> Add fiscal year</button>
    </div>
    <fieldset className="panel workbook-body">
      <legend>Market equity for this year (optional)</legend>
      <div className="meta-grid">
        <label>Market equity in crore {period.currency}<input type="number" step="any" min="0" value={period.market} onChange={e => change({ market: e.target.value })}/></label>
        <label>As-of date<input type="date" value={period.marketDate} onChange={e => change({ marketDate: e.target.value })}/></label>
        <label>Market equity source<input value={period.marketSource} onChange={e => change({ marketSource: e.target.value })}/></label>
      </div>
      <p>Use a documented fiscal closing-month value. Published market-based models require market equity.</p>
    </fieldset>
    <div className="meta-grid">
      <label>Fiscal year ending<input required type="number" min={1900} max={2199} value={period.year || ""} disabled={selected < original.length}
        onChange={e => change({ year: Number(e.target.value) })}/></label>
      <label>Reporting basis<select aria-label="Reporting basis" disabled={selected < original.length} value={period.basis} onChange={e => change({ basis: e.target.value as Basis })}><option>Consolidated</option><option>Standalone</option></select></label>
      <label>Currency code<input required pattern="[A-Z]{3}" maxLength={3} disabled={selected < original.length} value={period.currency}
        onChange={e => change({ currency: e.target.value.toUpperCase() })}/></label>
      <label>Fiscal year-end month<select aria-label="Fiscal year-end month" value={period.month ?? ""} onChange={e => change({ month: e.target.value ? Number(e.target.value) : null })}><option value="">Unknown</option>
        {Array.from({ length: 12 }, (_, i) => <option value={i + 1} key={i}>{new Intl.DateTimeFormat("en-IN", { month: "long", timeZone: "UTC" }).format(new Date(Date.UTC(2020, i, 1)))}</option>)}</select></label>
      <label>Filing reference<input placeholder="Document / page" value={period.source} onChange={e => change({ source: e.target.value })}/></label>
      <label className="checkbox"><input type="checkbox" checked={period.restated} onChange={e => change({ restated: e.target.checked })}/> Mark as restated</label>
    </div>
    <details className="panel-details">
      <summary>Exact fiscal dates</summary>
      <p>Use dates supported by the financial source review. Record its locator in Filing reference. A month and year label alone leaves exact dates unknown.</p>
      <div className="meta-grid">
        <label>Fiscal period start<input type="date" value={period.fiscalStart} onChange={e => change({ fiscalStart: e.target.value })}/></label>
        <label>Fiscal period end<input type="date" value={period.fiscalEnd} onChange={e => {
          const end = e.target.value;
          change({ fiscalEnd: end, month: end ? Number(end.slice(5, 7)) : period.month });
        }}/></label>
      </div>
    </details>
    <details className="panel-details">
      <summary>Optional documented inputs</summary>
      <p>Use an exact reported amount and a source page, note or cell for this period. These inputs are stored as evidence for review.</p>
      {Object.entries(catalog.documented ?? {}).map(([field, label]) => {
        const item = period.documented[field] ?? emptyDocumented;
        return <fieldset key={field}><legend>{label}</legend><div className="meta-grid">
          <label>Reported amount<input inputMode="decimal" aria-label={label} value={item.raw} onChange={e => changeDocumented(field, { raw: e.target.value })}/></label>
          <label>Source unit<select aria-label={label + " source unit"} value={item.unit} onChange={e => changeDocumented(field, { unit: e.target.value as DocumentedUnit })}>
            {reportingUnits.map(unit => <option key={unit}>{unit}</option>)}
          </select></label>
          <label>Source reference<input aria-label={label + " source reference"} value={item.reference} maxLength={500}
            onChange={e => changeDocumented(field, { reference: e.target.value })}/></label>
        </div></fieldset>;
      })}
    </details>
    <div className="mapping-list">{Object.entries(catalog.financial).map(([key, name]) => <label key={key}>{name}
      <input inputMode="decimal" placeholder="—" value={period.amounts[key] ?? ""} onChange={e => change({ amounts: { ...period.amounts, [key]: e.target.value } })}/></label>)}</div>
    {replacesInterval && <p className="review-note">A changed fiscal interval replaces the saved period. Verify every amount and source against the new dates and clear any values outside that interval.</p>}
    <label className="checkbox"><input type="checkbox" checked={replace} onChange={e => setReplace(e.target.checked)}/>
      {replacesInterval ? "Apply the reviewed fiscal interval and all entered figures, and archive the previous period."
        : suppliesDates ? "Apply the reviewed exact dates and archive the previous period." :
          "Apply conflicting amounts as a revision and archive the previous period."}</label>
    {error && <p className="form-error" role="alert">{error}</p>}
    <div className="form-actions"><button className="button primary" disabled={busy}>{busy ? "Saving…" : "Save and analyze"}</button></div>
  </form>;
}
type RowMap = Record<string, { sheet: string; row: number }>;
type SheetColumns = Record<string, number[]>;
const normalize = (value: string) => value.trim().toLowerCase().replaceAll(" ", "_");

export function ImportDialog({ catalog, onClose, saved, existing, editPeriod, csvOnly = false }: {
  catalog: FieldCatalog; onClose: () => void; saved: (id: string, message?: string) => void; existing?: CompanyCase; editPeriod?: PeriodSelection; csvOnly?: boolean;
}) {
  const [tab, setTab] = useState<"manual" | "csv" | "excel" | "workbooks">(existing ? "manual" : csvOnly ? "csv" : "workbooks");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [header, setHeader] = useState(1);
  const [layout, setLayout] = useState<"table" | "statements">("table");
  const [columns, setColumns] = useState<Record<string, number>>({});
  const [fieldRows, setFieldRows] = useState<RowMap>({});
  const [sheetColumns, setSheetColumns] = useState<SheetColumns>({});
  const [years, setYears] = useState([defaultYear]);
  const [sources, setSources] = useState([""]);
  const [unit, setUnit] = useState("crores");
  const [reportingCurrency, setReportingCurrency] = useState("INR");
  const [replace, setReplace] = useState(false);
  const [basis, setBasis] = useState<Basis>("Consolidated");
  const [meta, setMeta] = useState(blankMeta);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loadedRow, setLoadedRow] = useState(1);
  const [fileActivity, setFileActivity] = useState("");

  function chooseTab(value: typeof tab) { setTab(value); setFile(null); setPreview(null); setError(""); }
  async function inspect(selected: File, sheet?: string, row = header) {
    setBusy(true);
    setFileActivity("Uploading and previewing workbook…");
    setError("");
    setPreview(null);
    try {
      const result = await request<Preview>("/api/import/excel/preview", upload(selected, { ...(sheet ? { sheet } : {}), header_row: String(row) }));
      setPreview(result);
      setLoadedRow(row);
      const keys = [...catalog.metadata, ...catalog.optional_metadata, ...Object.keys(catalog.financial)];
      const mapped = result.headers.flatMap((value, index) => keys.includes(normalize(value)) ? [[normalize(value), index]] : []);
      setColumns(Object.fromEntries(mapped));
    } catch (error) { setError((error as Error).message); } finally { setBusy(false); setFileActivity(""); }
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !file) return;
    setError("");
    setBusy(true);
    setFileActivity("Importing financial statements…");
    try {
      const sheetNames = [...new Set(Object.values(fieldRows).map(item => item.sheet).filter(Boolean))];
      if (tab === "excel" && !preview) throw new Error("Preview the workbook before importing.");
      if (tab === "excel" && layout === "statements" && new Set(years).size !== years.length) throw new Error("Each mapped fiscal year must be unique.");
      const mapping = layout === "table" ? { layout, sheet: preview?.sheet, header_row: loadedRow, columns } : {
        layout, ...meta, field_rows: Object.fromEntries(Object.entries(fieldRows).filter(([, value]) => value.sheet)),
        periods: years.map((fiscal_year, index) => ({ fiscal_year, basis, source: sources[index], currency: reportingCurrency, unit,
          columns: Object.fromEntries(sheetNames.map(sheet => [sheet, sheetColumns[sheet]?.[index] || index + 2])) }))
      };
      const endpoint = tab === "csv" ? "csv" : "excel";
      const entries = await request<Summary[]>("/api/import/" + endpoint + "?replace=" + replace, upload(file, tab === "excel" ? { mapping: JSON.stringify(mapping) } : {}));
      saved(entries[0].id);
    } catch (error) { setError((error as Error).message); } finally { setBusy(false); setFileActivity(""); }
  }

  return <Modal title={existing ? "Edit financial statements" : "Add financial statements"} close={onClose}>
    {!existing && <div className="segmented import-tabs" aria-label="Input method">
      {([["workbooks", "Original workbooks"], ["csv", "CSV upload"], ["excel", "Excel manual mapping"], ["manual", "Manual entry"]] as const)
        .filter(([key]) => !csvOnly || key === "csv" || key === "manual").map(([key, label]) =>
        <button type="button" key={key} aria-pressed={tab === key} disabled={busy} onClick={() => chooseTab(key)}>{label}</button>)}
    </div>}
    {tab === "manual" ? <Manual catalog={catalog} existing={existing} saved={saved} editPeriod={editPeriod}/> : tab === "workbooks" ? <WorkbookForm catalog={catalog} saved={saved}/> :
      <form className="form-stack" onSubmit={submit}>
        <p>{tab === "csv" ? "Use one row per company and fiscal year. Include filing references and use ₹ crore." : "Upload a worksheet with fiscal years in rows, or map statement line items across sheets with years in columns."}</p>
        <div className="flex flex-wrap gap-3">
          <a className="button outline" download href={API + "/api/templates/financials.csv?blank=true"}><Icon name="download"/> Blank CSV template</a>
          {!csvOnly && <><a className="button outline" download href={API + "/api/templates/financials.xlsx?blank=true"}><Icon name="download"/> Blank Excel template</a>
          <a className="text-link self-center" download href={API + "/api/templates/financials.xlsx"}>Excel example</a></>}
        </div>
        <FilePicker title="Financial statements file" key={tab} files={file ? [file] : []} required
          accept={tab === "csv" ? ".csv,text/csv" : ".xlsx,.xls"} formats={tab === "csv" ? "CSV" : "XLSX or XLS"}
          maxBytes={csvOnly ? 500 * 1024 : financialFileBytes} processing={fileActivity} disabled={busy} onFiles={files => {
            const chosen = files[0] ?? null;
            setFile(chosen); setPreview(null); setFieldRows({}); setSheetColumns({}); setError("");
            if (tab === "excel" && chosen) void inspect(chosen);
          }}/>
        {tab === "excel" && preview && <>
          <p className="status-note" role="status">Workbook preview ready. Review the field mapping before importing.</p>
          <div className="meta-grid">
            <label>Layout<select value={layout} onChange={e => { setLayout(e.target.value as typeof layout); }}>
              <option value="table">One row per fiscal year</option><option value="statements">Line items across sheet rows</option>
            </select></label>
            <label>Preview sheet<select value={preview.sheet} onChange={e => file && void inspect(file, e.target.value)}>{preview.sheets.map(sheet => <option key={sheet}>{sheet}</option>)}</select></label>
            <label>{layout === "table" ? "Header row" : "First row to preview"}<input type="number" min={1} max={5000} value={header || ""} onChange={e => setHeader(Number(e.target.value))}/></label>
            <button className="button outline self-end" type="button" disabled={!header || busy} onClick={() => file && void inspect(file, preview.sheet)}>Refresh preview</button>
          </div>
          <div className="preview-scroll" aria-label="Spreadsheet preview"><table><thead><tr><th scope="col">Row</th>{preview.headers.map((value, index) => <th scope="col" key={index}>{value || "Column " + (index + 1)}</th>)}</tr></thead>
            <tbody>{preview.rows.map((row, index) => <tr key={index}><th scope="row">{loadedRow + index + 1}</th>{row.map((value, i) => <td key={i}>{value}</td>)}</tr>)}</tbody></table></div>
          {layout === "table" ? <div className="mapping-list">
            {[...catalog.metadata, ...catalog.optional_metadata, ...Object.keys(catalog.financial)].map(field => <label key={field}>{metadataLabels[field] ?? catalog.financial[field]}
              <select required={catalog.metadata.includes(field) && field !== "sector"} value={columns[field] ?? ""} onChange={e => {
                const next = { ...columns };
                if (e.target.value === "") delete next[field]; else next[field] = Number(e.target.value);
                setColumns(next);
              }}><option value="">Unmapped</option>{preview.headers.map((value, index) => <option value={index} key={index}>{index + 1} · {value || "Blank header"}</option>)}</select>
            </label>)}
          </div> : <>
            <MetaFields value={meta} change={setMeta}/>
            <label>Reporting basis<select aria-label="Reporting basis" value={basis} onChange={e => setBasis(e.target.value as Basis)}><option>Consolidated</option><option>Standalone</option></select></label>
            <div className="meta-grid">
              <label>Currency code<input required pattern="[A-Z]{3}" maxLength={3} value={reportingCurrency} onChange={e => setReportingCurrency(e.target.value.toUpperCase())}/></label>
              <label>Source unit<select value={unit} onChange={e => setUnit(e.target.value)}>{reportingUnits.map(item => <option key={item}>{item}</option>)}</select></label>
              <button className="button outline self-end" type="button" onClick={() => { setYears(items => [...items, Math.min(2199, Math.max(...items) + 1)]); setSources(items => [...items, ""]); }}>Add fiscal year</button>
              <button className="button outline self-end" type="button" disabled={years.length <= 1} onClick={() => { setYears(items => items.slice(0, -1)); setSources(items => items.slice(0, -1)); setSheetColumns(items => Object.fromEntries(Object.entries(items).map(([sheet, cols]) => [sheet, cols.slice(0, years.length - 1)]))); }}>Remove last year</button>
            </div>
            <div className="finance-form-scroll"><table className="finance-form"><thead><tr><th>Period mapping</th>{years.map((year, index) => <th key={index}>FY {year || "—"}</th>)}</tr></thead>
              <tbody><tr><th scope="row">Fiscal year ending</th>{years.map((year, index) => <td key={index}><input aria-label={"Fiscal year " + (index + 1)} type="number" min={1900} max={2199} required value={year || ""}
                onChange={e => { const value = Number(e.target.value); setYears(values => values.map((old, i) => i === index ? value : old)); }}/></td>)}</tr>
                <tr><th scope="row">Filing reference</th>{sources.map((source, index) => <td key={index}><input aria-label={"Filing reference " + (index + 1)} required value={source}
                  onChange={e => setSources(items => items.map((item, i) => i === index ? e.target.value : item))}/></td>)}</tr>
                {[...new Set(Object.values(fieldRows).map(item => item.sheet).filter(Boolean))].map(sheet => <tr key={sheet}><th scope="row">{sheet} column number</th>
                  {years.map((_, index) => sheetColumns[sheet]?.[index] || index + 2).map((column, index) => <td key={index}><input aria-label={sheet + " column for FY " + years[index]} type="number" min={1} max={320} required value={column || ""}
                    onChange={e => setSheetColumns({ ...sheetColumns, [sheet]: years.map((_, i) => i === index ? Number(e.target.value) : sheetColumns[sheet]?.[i] || i + 2) })}/></td>)}</tr>)}
              </tbody></table></div>
            <div className="mapping-list">
              {Object.entries(catalog.financial).map(([field, label]) => <fieldset key={field}><legend>{label}</legend>
                <label>Sheet<select value={fieldRows[field]?.sheet ?? ""} onChange={e => setFieldRows({ ...fieldRows, [field]: { sheet: e.target.value, row: fieldRows[field]?.row ?? 0 } })}>
                  <option value="">Unmapped</option>{preview.sheets.map(sheet => <option key={sheet}>{sheet}</option>)}
                </select></label>
                {fieldRows[field]?.sheet && <label>Row number<input type="number" min={1} max={5000} required value={fieldRows[field].row || ""} onChange={e => setFieldRows({ ...fieldRows, [field]: { ...fieldRows[field], row: Number(e.target.value) } })}/></label>}
              </fieldset>)}
            </div>
          </>}
        </>}
        {error && <p className="form-error" role="alert">{error}</p>}
        <label className="checkbox"><input type="checkbox" checked={replace} onChange={e => setReplace(e.target.checked)}/> Apply conflicting amounts as a revision and archive the previous period.</label>
        <div className="form-actions"><button className="button primary" disabled={busy || !file || tab === "excel" && !preview}>{busy ? "Reading financials…" : "Import and analyze"}</button></div>
      </form>}
  </Modal>;
}

export function DigitsDialog({ id, years, year, basis, currency, onClose, saved }: {
  id: string; years: number[]; year: number; basis: Basis; currency: string;
  onClose: () => void; saved: (result: Detail) => void;
}) {
  const [name, setName] = useState("");
  const [source, setSource] = useState("");
  const [values, setValues] = useState("");
  const [eligible, setEligible] = useState(false);
  const [sampleYear, setSampleYear] = useState(String(year));
  const [population, setPopulation] = useState("");
  const [sampleUnit, setSampleUnit] = useState("");
  const [independent, setIndependent] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [column, setColumn] = useState(1);
  const [start, setStart] = useState(2);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function selectFile(selected: File | null, sheet?: string) {
    setFile(selected); setPreview(null); setError("");
    if (!selected || !/\.xlsx?$/i.test(selected.name)) return;
    setBusy(true);
    try { setPreview(await request<Preview>("/api/import/excel/preview", upload(selected, sheet ? { sheet } : {}))); }
    catch (error) { setError((error as Error).message); } finally { setBusy(false); }
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      const endpoint = "/api/cases/" + encodeURIComponent(id) + "/digits";
      const scope = sampleYear ? { fiscal_year: sampleYear, basis, currency,
        ...(sampleUnit ? { unit: sampleUnit } : {}), ...(population ? { population } : {}),
        independent_across_years: String(independent) } : {};
      const result = file ? await request<Detail>(endpoint + "/import", upload(file, {
        name, source, eligible: String(eligible), ...scope,
        ...(preview ? { sheet: preview.sheet, column: String(column), first_row: String(start) } : {})
      })) : await request<Detail>(endpoint, json("PUT", {
        name, source, eligible, ...scope, values: values.trim().split(/[\n\t]+/).map(item => item.trim()).filter(Boolean)
      }));
      saved(result);
    } catch (error) { setError((error as Error).message); } finally { setBusy(false); }
  }
  return <Modal title="Add a first-digit sample" close={onClose}><form className="form-stack" onSubmit={submit}>
    <p>Use independent monetary observations from one comparable population. Avoid IDs, bounded series, subtotals and repeated statements. The analysis excludes blanks and zeros and uses absolute values.</p>
    <div className="meta-grid">
      <label>Population name<input required maxLength={100} value={name} placeholder="Trade receivable transactions" onChange={e => setName(e.target.value)}/></label>
      <label>Source reference<input required maxLength={500} value={source} placeholder="Ledger and period" onChange={e => setSource(e.target.value)}/></label>
      <label>Financial year<select aria-label="Financial year" value={sampleYear} onChange={e => setSampleYear(e.target.value)}>
        {years.map(item => <option key={item} value={item}>FY {item} · {basis} · {currency}</option>)}<option value="">Unassigned sample</option>
      </select></label>
    </div>
    {sampleYear && <details className="workbook-block"><summary>Multi-year pooling metadata</summary><div className="form-stack workbook-body">
      <div className="meta-grid">
        <label>Comparable population identifier<input maxLength={100} value={population} placeholder="e.g. domestic invoice postings" onChange={e => setPopulation(e.target.value)}/></label>
        <label>Original amount unit<select aria-label="Original amount unit" value={sampleUnit} onChange={e => setSampleUnit(e.target.value)}>
          <option value="">Unknown</option>{reportingUnits.map(item => <option key={item}>{item}</option>)}
        </select></label>
      </div>
      <label className="checkbox"><input type="checkbox" checked={independent} onChange={e => setIndependent(e.target.checked)}/> These annual records do not overlap and were collected from the same population under comparable rules.</label>
    </div></details>}
    <label className="checkbox"><input type="checkbox" checked={eligible} onChange={e => setEligible(e.target.checked)}/> I reviewed this population for suitability and excluded IDs, repeated records and subtotals, and checked for cutoffs.</label>
    <FilePicker title="Amount CSV or Excel workbook" files={file ? [file] : []}
      accept=".csv,.xlsx,.xls" formats="CSV, XLSX or XLS" maxBytes={financialFileBytes}
      disabled={busy} processing={busy && file ? "Processing amount file…" : undefined}
      onFiles={files => void selectFile(files[0] ?? null)}/>
    <a className="text-link" download href={API + "/api/templates/digits.csv"}>Download amount CSV template</a>
    {preview && <div className="meta-grid">
      <label>Worksheet<select aria-label="Worksheet" value={preview.sheet} onChange={e => void selectFile(file, e.target.value)}>{preview.sheets.map(sheet => <option key={sheet}>{sheet}</option>)}</select></label>
      <label>Amount column<select aria-label="Amount column" value={column} onChange={e => setColumn(Number(e.target.value))}>{preview.headers.map((header, index) => <option key={index} value={index + 1}>{index + 1} · {header || "Blank header"}</option>)}</select></label>
      <label>First amount row<input type="number" min={1} max={5000} required value={start} onChange={e => setStart(Number(e.target.value))}/></label>
    </div>}
    {!file && <label>Paste one amount per line<textarea required rows={6} value={values} onChange={e => setValues(e.target.value)} placeholder="1240&#10;-359.25&#10;18,590"/></label>}
    {error && <p className="form-error" role="alert">{error}</p>}
    <div className="form-actions"><button className="button primary" disabled={busy || !!file && /\.xlsx?$/i.test(file.name) && !preview}>Run digit analysis</button></div>
  </form></Modal>;
}
