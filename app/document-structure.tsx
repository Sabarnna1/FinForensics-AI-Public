"use client";

import { useEffect, useState } from "react";
import { request } from "./api";
import type { components } from "./api.generated";

type Structure = components["schemas"]["StructureView"];
type Item = components["schemas"]["StructureItem"];

export function DocumentStructurePanel({ route, onInspect, onGenerated }: {
  route: string; onInspect: (page: number) => void; onGenerated: () => void;
}) {
  const [view, setView] = useState<Structure>();
  const [selected, setSelected] = useState<Item>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [page, setPage] = useState("");
  const [cutoff, setCutoff] = useState("");
  const [filters, setFilters] = useState({page:"", cutoff:""});
  const query = new URLSearchParams();
  if (filters.cutoff) query.set("as_of", filters.cutoff);
  if (filters.page) query.set("page", filters.page);
  const search = query.toString();

  useEffect(() => {
    const abort = new AbortController();
    setView(undefined); setSelected(undefined); setError(""); setBusy(true);
    request<Structure>(route + "?" + search, {signal:abort.signal})
      .then(result => { if (!abort.signal.aborted) setView(result); })
      .catch(e => { if (!abort.signal.aborted) setError(e.message); })
      .finally(() => { if (!abort.signal.aborted) setBusy(false); });
    return () => abort.abort();
  }, [route, search]);

  function select(item?: Item) { setSelected(item); setNote(""); setConfirmed(false); }
  async function load(method: "GET" | "POST", after = 0) {
    setBusy(true); setError(""); select();
    try {
      const url = route + "?" + search + "&after=" + after;
      if (method === "POST") {
        await request<Structure>(url, {method});
        onGenerated();
      }
      setView(await request<Structure>(url));
    } catch (e) { setView(undefined); setError(e instanceof Error ? e.message : "Structure unavailable."); }
    finally { setBusy(false); }
  }
  async function review() {
    if (!view || !selected || !confirmed || !note.trim()) return;
    setBusy(true); setError("");
    try {
      const result = await request<Structure>(route + "/" + selected.ordinal + "/review?" + search, {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({binding:view.binding, confirmed, rationale:note.trim()})
      });
      const reviewed = result.items[0];
      setSelected(reviewed);
      setView({...view, items:view.items.map(item => item.ordinal === reviewed.ordinal ? reviewed : item)});
    } catch (e) { setView(undefined); select(); setError(e instanceof Error ? e.message : "Review unavailable."); }
    finally { setBusy(false); }
  }
  return <section className="document-card" aria-label="Document structure" style={{minWidth:0,overflowWrap:"anywhere"}}>
    <h4>Document structure</h4>
    <form className="document-inline" onSubmit={e => { e.preventDefault(); setFilters({page,cutoff}); }}>
      <label>Structure physical page<input type="number" min="1" max={view?.page_count ?? 2000} value={page} onChange={e=>setPage(e.target.value)}/></label>
      <label>Structure cutoff (optional)<input type="date" value={cutoff} onChange={e=>setCutoff(e.target.value)}/></label>
      <button className="button" disabled={busy}>Apply filters</button>
    </form>
    {error && <div><p className="error-banner" role="alert">{error}</p>
      <button className="button" disabled={busy} onClick={()=>void load("GET")}>Recheck structure availability</button></div>}
    {view && <p>{view.as_of ? "Operative at " + view.as_of : "Historical filing inspection"} · {view.native_pages} of {view.page_count} physical pages had usable native text.
      {" "}{view.review_pages} flagged for review, {view.scan_pages} suspected scans, {view.empty_pages} empty, {view.failed_pages} failed.
      {" "}Gaps and unsupported layouts can hide disclosures.</p>}
    {view?.state === "stale" && <p>Prior locations are stale. Generate structure for the current scope.</p>}
    {view && view.state !== "ready" && <button className="button primary" disabled={busy} onClick={()=>void load("POST")}>Generate document structure</button>}
    {busy && <p className="status-note" role="status">Checking source and structure…</p>}
    {view?.state === "ready" && <>
      <p>{view.item_count} source locations in this generation. Section end pages are candidate boundaries.</p>
      {view.warnings.map(w=><p key={w}>{w}</p>)}
      {view.items.length === 0 && <p>No supported location detected in this selection. Inspect the original.</p>}
      <ul>{view.items.map(item=><li key={item.ordinal}>
        <button className="text-button" disabled={busy} onClick={()=>select(item)}>#{item.ordinal} · p. {item.page_number} · {item.classification.replaceAll("_"," ")} · {item.kind}</button>
        {" "}{item.reviewed_at ? "Reviewed location" : item.assessment}
      </li>)}</ul>
      <div className="document-inline"><button className="button" disabled={busy} onClick={()=>void load("GET")}>First locations</button>
        {view.next_after != null && <button className="button" disabled={busy} onClick={()=>void load("GET",view.next_after!)}>Next locations</button>}</div>
      {selected && <div className="document-card">
        <h5>Source location #{selected.ordinal}</h5>
        <p>Physical p. {selected.page_number}{selected.end_page !== selected.page_number && "–" + selected.end_page}
        {selected.pdf_label && " · PDF label " + selected.pdf_label}{selected.parent && " · parent #" + selected.parent}</p>
        <blockquote className="source-excerpt">{selected.source.text}</blockquote>
        {selected.amount && <dl>{Object.entries({Row:selected.amount.row.text, Column:selected.amount.column.text,
          Basis:selected.amount.basis.text, Units:selected.amount.units.text, "Raw amount":selected.source.text,
          "Decimal (reported scale)":selected.amount.decimal_value}).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
        {selected.raw_previews && selected.raw_previews.length > 0 && <details><summary>Unassociated page tokens</summary>
          <p>Raw source text for inspection only. No amount, row, column or period has been verified for these tokens.</p>
          <ul>{selected.raw_previews.map(p=><li key={p.token.start}>{p.token.text} · characters [{p.token.start}, {p.token.end})</li>)}</ul>
        </details>}
        {selected.limitation && <p>{selected.limitation}</p>}
        <button className="button" disabled={busy} onClick={()=>onInspect(selected.page_number)}>Inspect source page</button>
        <details><summary>Exact provenance</summary><p>Generation {view.generation_id} · original {view.sha256} · page {selected.page_digest}
          {" "}· native characters [{selected.source.start}, {selected.source.end}) · scope review {view.scope_review}
          {" "}· workspace {view.workspace} · issuer {view.issuer_id} · series {view.series_id} · filing v{view.version}
          {" "}· pypdf {view.engine_version} · configuration {view.config_hash} · manifest {view.manifest_sha256} · {view.method}</p></details>
        {selected.reviewed_at ? <p>Reviewed {selected.reviewed_at} · {selected.rationale}</p> :
          selected.assessment !== "ambiguous" && <div>
            <label>Review note<input maxLength={500} value={note} onChange={e=>setNote(e.target.value)}/></label>
            <label><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/> I compared this location and its context with the original PDF.</label>
            <button className="button primary" disabled={busy || !confirmed || !note.trim()} onClick={()=>void review()}>Save location review</button>
          </div>}
      </div>}
    </>}
  </section>;
}
