"use client";

import { useRef, useState, type FormEvent } from "react";
import { ApiError, json, request, uploadBatch, type Basis, type CompanyMeta, type FieldCatalog, type StagedConfirmation, type StagedPreview, type Summary, type WorkbookBlock } from "./api";
import { FilePicker, financialFileBytes } from "./file-picker";

export const blankMeta: CompanyMeta = { company: "", symbol: "", universe: "Listed", sector: "" };
export const reportingUnits = ["crores", "lakhs", "millions", "billions", "thousands", "units"];

export function MetaFields({ value, change, editing = false }: { value: CompanyMeta; change: (next: CompanyMeta) => void; editing?: boolean }) {
  return <div className="meta-grid">
    <label>Company name<input required value={value.company} maxLength={160} onChange={e => change({ ...value, company: e.target.value })}/></label>
    <label>Symbol<input required value={value.symbol} disabled={editing} maxLength={30} pattern="[A-Za-z0-9][A-Za-z0-9&._\-]{0,29}" onChange={e => change({ ...value, symbol: e.target.value })}/></label>
    <label>Universe<select aria-label="Universe" value={value.universe} disabled={editing} onChange={e => change({ ...value, universe: e.target.value as CompanyMeta["universe"] })}><option>Listed</option><option>IPO</option></select></label>
    <label>Sector (optional)<input value={value.sector} placeholder="Unknown" maxLength={100} onChange={e => change({ ...value, sector: e.target.value })}/></label>
  </div>;
}

type Selection = {
  id: string; selected: boolean; basis: string; currency: string; unit: string; periods: number[]; mapping: Record<string, number>;
};

function coordinate(value: number) {
  let column = "";
  for (let number = value + 1; number; number = Math.floor((number - 1) / 26)) {
    column = String.fromCharCode(65 + (number - 1) % 26) + column;
  }
  return column;
}

export function WorkbookForm({ catalog, saved }: { catalog: FieldCatalog; saved: (id: string, message?: string) => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const [blocks, setBlocks] = useState<WorkbookBlock[]>([]);
  const [uploadId, setUploadId] = useState("");
  const [selection, setSelection] = useState<Record<string, Selection>>({});
  const [meta, setMeta] = useState(blankMeta);
  const [replace, setReplace] = useState(false);
  const [phase, setPhase] = useState<"ready" | "scanning" | "saving">("ready");
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState("");
  const autoCompany = useRef("");
  const previousUpload = useRef("");
  const busy = phase !== "ready";
  const selected = Object.values(selection).filter(item => item.selected);

  async function chosen(files: File[]) {
    setFiles(files); setBlocks([]); setSelection({}); setUploadId(""); setError(""); setConfirmed(false);
    if (!files.length) { fillCompany(""); return; }
    setPhase("scanning");
    try {
      const { upload_id, blocks: found } = await request<StagedPreview>(
        "/api/import/workbooks/preview?stage=true", uploadBatch(files, previousUpload.current));
      previousUpload.current = upload_id;
      setUploadId(upload_id);
      setBlocks(found);
      const companies = [...new Set(found.map(block => block.company).filter(Boolean))];
      fillCompany(companies.length === 1 ? companies[0]! : "");
      if (companies.length > 1) setError("Different company labels were detected. Check the files belong to the same company before proceeding.");
      setSelection(Object.fromEntries(found.map(block => [block.id, {
        id: block.id, selected: Object.keys(block.mapping).length > 0 && block.periods.some(period => !period.scope_conflict),
        basis: block.basis ?? "", currency: block.currency ?? block.suggested_currency ?? "",
        unit: block.unit ?? block.suggested_unit ?? "", periods: block.periods.filter(period => !period.scope_conflict).map(period => period.position), mapping: block.mapping
      }])));
    } catch (error) { setError((error as Error).message); } finally { setPhase("ready"); }
  }
  function fillCompany(company: string) {
    const previous = autoCompany.current;
    const symbol = (name: string) => name.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 30);
    autoCompany.current = company;
    setMeta(old => ({ ...old, company: !old.company || old.company === previous ? company : old.company,
      symbol: !old.symbol || old.symbol === symbol(previous) ? symbol(company) : old.symbol }));
  }
  function update(id: string, change: Partial<Selection>) {
    setSelection(previous => ({ ...previous, [id]: { ...previous[id], ...change } }));
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !confirmed || !uploadId) return;
    setPhase("saving"); setError("");
    try {
      if (!selected.length || selected.some(item => !item.basis || !item.currency || !item.unit)) {
        throw new Error("Select at least one block and confirm its reporting basis, currency and units.");
      }
      if (selected.some(item => !item.periods.length || !Object.keys(item.mapping).length)) {
        throw new Error("Select at least one period and map at least one field for each included block.");
      }
      const result = await request<Summary>("/api/import/workbooks/confirm?replace=" + replace, json("POST", {
        upload_id: uploadId, mapping: { ...meta,
          blocks: selected.map(({ id, basis, currency, unit, mapping, periods }) => ({ id, basis, currency, unit, mapping, periods })) }
      } satisfies StagedConfirmation));
      saved(result.id, "Financial history saved from " + files.length + (files.length === 1 ? " workbook." : " workbooks."));
    } catch (error) {
      if (error instanceof ApiError && ["upload_expired", "upload_not_found", "upload_id_invalid", "upload_consumed"].includes(error.code ?? "")) {
        setUploadId("");
      }
      setError((error as Error).message);
    } finally { setPhase("ready"); }
  }

  return <form className="form-stack" onSubmit={submit}>
    <FilePicker title="Original financial workbooks" accept=".xlsx,.xls" formats="XLSX or XLS"
      files={files} onFiles={next => void chosen(next)} listLabel="Selected workbooks" multiple required
      maxBytes={financialFileBytes} maxFiles={12} maxTotalBytes={25_000_000}
      hint="Select balance sheet, profit and loss, and cash flow files for one company."
      processing={phase === "scanning" ? "Uploading and previewing workbook files…" :
        phase === "saving" ? "Saving mapped financial history…" : undefined}/>
    {blocks.length > 0 && <p className="status-note" role="status">{blocks.length} {blocks.length === 1 ? "statement block" : "statement blocks"} detected. Review the mappings below.</p>}
    {blocks.length > 0 && <>
      <MetaFields value={meta} change={setMeta}/>
      <p>Review each source and confirm any inferred metadata. Unmapped fields stay unavailable.</p>
      {blocks.map(block => {
        const item = selection[block.id];
        if (!item) return null;
        const source = block.orientation === "years_in_columns" ? (position: number) => "Row " + (position + 1) : (position: number) => "Column " + coordinate(position);
        const first = Math.min(...block.periods.map(period => period.year));
        const last = Math.max(...block.periods.map(period => period.year));
        return <details className="workbook-block" key={block.id}>
          <summary><strong>{block.kind} · {block.sheet}</strong><span>{block.file} · {block.adapter === "moneycontrol" ? "Moneycontrol · " : ""}{block.periods.length} periods · FY {first}–{last} · {Object.keys(item.mapping).length} fields mapped · {item.selected ? "Included" : "Skipped"}</span></summary>
          <div className="form-stack workbook-body">
            <label className="checkbox"><input type="checkbox" checked={item.selected} onChange={e => update(block.id, { selected: e.target.checked })}/> Include this statement block</label>
            {block.warnings.map(message => <p key={message} className="review-note">{message}</p>)}
            <div className="meta-grid">
              <label>Reporting basis<select aria-label="Reporting basis" disabled={!item.selected || !!block.basis} value={item.basis} onChange={e => update(block.id, { basis: e.target.value })}><option value="">Select basis</option><option>Standalone</option><option>Consolidated</option></select></label>
              <label>Currency code<input disabled={!item.selected || !!block.currency} value={item.currency} maxLength={3} onChange={e => update(block.id, { currency: e.target.value.toUpperCase() })}/></label>
              <label>Source unit<select aria-label="Source unit" disabled={!item.selected || !!block.unit} value={item.unit} onChange={e => update(block.id, { unit: e.target.value })}><option value="">Select unit</option>{reportingUnits.map(unit => <option key={unit}>{unit}</option>)}</select></label>
            </div>
            <fieldset><legend>Fiscal periods</legend><div className="period-options">
              {block.periods.map(period => <label className="checkbox" key={period.position}>
                <input type="checkbox" disabled={!item.selected || period.scope_conflict} checked={item.periods.includes(period.position)}
                  onChange={event => update(block.id, { periods: event.target.checked ? [...item.periods, period.position] : item.periods.filter(pos => pos !== period.position) })}/>
                <span>{period.label}{period.cell && ` · ${block.sheet}!${period.cell}`}
                  {period.scope_conflict && " · Conflicting scope"}
                  <small>{period.fiscal_start && period.fiscal_end ? ` · ${period.fiscal_start} to ${period.fiscal_end}` :
                    period.fiscal_end ? ` · Closes ${period.fiscal_end}, opening date unknown` : " · Exact dates unknown"}
                    {period.restated && " · Restated or revised"}{period.comparative && " · Comparative"}</small></span>
              </label>)}
            </div></fieldset>
            <div className="mapping-list">
              {Object.entries(catalog.financial).map(([field, name]) => <label key={field}>{name}
                <select aria-label={name} disabled={!item.selected} value={item.mapping[field] ?? ""} onChange={event => {
                  const mapping = { ...item.mapping };
                  if (event.target.value === "") delete mapping[field]; else mapping[field] = Number(event.target.value);
                  update(block.id, { mapping });
                }}><option value="">Unmapped</option>{Object.entries(block.lines).map(([position, label]) =>
                  <option key={position} value={position} disabled={Object.entries(item.mapping).some(([other, used]) => other !== field && used === Number(position))}>
                    {source(Number(position))} · {label}</option>)}</select>
                {!!block.ambiguous_fields?.[field]?.length && <small>Review {block.ambiguous_fields[field].map(source).join(", ")}.</small>}
              </label>)}
            </div>
          </div>
        </details>;
      })}
      <label className="checkbox"><input type="checkbox" required checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/> I confirm the selected blocks belong to this company and their reporting bases, currencies and units are correct.</label>
      <label className="checkbox"><input type="checkbox" checked={replace} onChange={e => setReplace(e.target.checked)}/> Apply conflicting amounts as a revision and archive the previous period.</label>
    </>}
    {error && <p className="form-error" role="alert">{error}</p>}
    <div className="form-actions">
      {!uploadId && files.length > 0 && !busy && <button type="button" className="button outline" onClick={() => void chosen(files)}>Preview selected files again</button>}
      <button className="button primary" disabled={busy || !uploadId || !selected.length}>{phase === "saving" ? "Saving…" : "Save mapped history"}</button>
    </div>
  </form>;
}
