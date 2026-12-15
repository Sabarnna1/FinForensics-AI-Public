"use client";

import { useEffect, useRef, useState } from "react";
import { API, json, request } from "./api";
import type { components } from "./api.generated";

type Schema = components["schemas"];
type Selection = Schema["LexicalSelection"];
type Readiness = Schema["LexicalReadiness"] | Schema["SemanticReadiness"];
type Results = Schema["LexicalResult"] | Schema["SemanticResult"];
type Passage = Schema["LexicalPassage"];
type Citation = Schema["LexicalCitation"];
type NativePage = Schema["ExtractionPage"];

export type DocumentSearchMethod = "lexical" | "semantic";

function label(name: string) { return name.replaceAll("_", " "); }

export function DocumentLexicalPanel({ route, version, method, onMethodChange }: {
  route: string; version: number; method: DocumentSearchMethod; onMethodChange: (method: DocumentSearchMethod) => void;
}) {
  const [mode, setMode] = useState<Selection["mode"]>("filing_inspection");
  const [cutoff, setCutoff] = useState("");
  const [section, setSection] = useState<Selection["section"]>(null);
  const [query, setQuery] = useState("");
  const [ready, setReady] = useState<Readiness>();
  const [result, setResult] = useState<Results>();
  const [pages, setPages] = useState<NativePage[]>([]);
  const [opened, setOpened] = useState("");
  const [busy, setBusy] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  const base = route.replace(/\/versions\/\d+$/, "");
  const semantic = method === "semantic";
  const heading = semantic ? "Semantic document search" : "Lexical document search";
  const endpoint = base + "/" + method + "/";
  const usable = mode === "filing_inspection" || !!cutoff;
  const selection: Selection = mode === "filing_inspection" ? { mode, version, section } : { mode, as_of: cutoff, section };

  function clearResult() {
    setResult(undefined);
    setPages([]);
    setOpened("");
  }

  function invalidate() {
    pending.current?.abort();
    clearResult();
  }

  async function run<T>(operation: string, body: object, apply: (value: T, signal: AbortSignal) => void | Promise<void>) {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setPreparing(semantic && operation === "prepare");
    setError("");
    try {
      const value = await request<T>(endpoint + operation, { ...json("POST", body), signal: controller.signal });
      if (!controller.signal.aborted) await apply(value, controller.signal);
    } catch (e) {
      if (!controller.signal.aborted) {
        clearResult();
        if (!semantic || operation !== "prepare") setReady(undefined);
        setError(e instanceof Error ? e.message : "Documentary search is unavailable.");
      }
    } finally {
      if (!controller.signal.aborted) { setBusy(false); setPreparing(false); }
    }
  }

  useEffect(() => {
    clearResult();
    setReady(undefined);
    setError("");
    if (usable) void run<Readiness>("status", selection, setReady);
    else setBusy(false);
    return () => pending.current?.abort();
    // Changes to the exact selection invalidate every previously rendered result.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [endpoint, version, mode, cutoff, section]);

  useEffect(() => {
    const corpus = result?.corpus_id;
    if (!corpus || busy) return;
    const controller = new AbortController();
    let checking = false;
    async function recheck() {
      if (document.visibilityState !== "visible" || checking) return;
      checking = true;
      try {
        const current = await request<Readiness>(endpoint + "status", { ...json("POST", selection), signal: controller.signal });
        if (!controller.signal.aborted && current.corpus_id !== corpus) {
          clearResult();
          setReady(current);
          setError("The searchable source changed. Search again when the current passages are ready.");
        }
      } catch {
        if (!controller.signal.aborted) {
          clearResult();
          setReady(undefined);
          setError("The current source could not be revalidated.");
        }
      } finally {
        checking = false;
      }
    }
    document.addEventListener("visibilitychange", recheck);
    const timer = window.setInterval(recheck, 12000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", recheck);
    };
    // The current body is determined by the scope fields and corpus below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [endpoint, version, mode, cutoff, section, result?.corpus_id, busy]);

  function inspect(item: Passage, download = false) {
    if (!result?.corpus_id) return;
    const proof = { ...selection, corpus_id: result.corpus_id, chunk_id: item.chunk_id };
    if (!download) {
      setPages([]);
      setOpened("");
    }
    void run<Citation>("citation", proof, async ({ source, passage }, signal) => {
      const filing = base + "/versions/" + source.version;
      const verifyAgain = () => request<Citation>(endpoint + "citation", { ...json("POST", proof), signal });
      if (download) {
        const response = await fetch(API + filing + "/original", { signal, cache: "no-store" });
        if (!response.ok) throw new Error("The registered original is no longer available.");
        const blob = await response.blob();
        await verifyAgain();
        if (signal.aborted) return;
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "registered-original.pdf";
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        return;
      }
      const sources = await Promise.all(passage.spans.map(async span => {
        const page = await request<NativePage>(filing + "/extractions/" + source.generation_id + "/pages/" + span.page, { signal });
        if (page.page_number !== span.page || page.content_sha256 !== span.page_sha256 || page.sha256 !== source.original_sha256) {
          throw new Error("The native page no longer matches the citation.");
        }
        return page;
      }));
      const exact = sources.map((page, i) => Array.from(page.text).slice(passage.spans[i].start, passage.spans[i].end).join(""));
      if (exact.join("\n\n") !== passage.text) throw new Error("Source offsets no longer reproduce this passage.");
      await verifyAgain();
      if (!signal.aborted) {
        setOpened(passage.chunk_id);
        setPages(sources);
      }
    });
  }

  const prepareAllowed = semantic ? ready?.state === "not_prepared" && !!ready.source ||
    ready?.state === "stale" || !!ready && "can_prepare" in ready && ready.can_prepare :
    !ready?.reason || ready.state === "not_prepared";
  return <section className="document-card" aria-label={heading} style={{ minWidth: 0, overflowWrap: "anywhere" }}>
    <h4>{heading}</h4>
    <label className="document-inline">Search method <select aria-label="Search method" value={method} onChange={event => {
      invalidate(); setSection(null); onMethodChange(event.target.value as DocumentSearchMethod);
    }}><option value="lexical">Lexical</option><option value="semantic">Semantic (local model)</option></select></label>
    <p>{semantic ? "Find passages by meaning. Similarity ranks candidates and does not verify a claim or establish financial risk."
      : "Find term matches in reviewed narrative passages. Scores measure lexical relevance."}
      {" "}Monetary values in narrative remain unverified, and withheld tables stay outside the search corpus.</p>
    {ready && "model" in ready && <p>{ready.model} · {ready.dimensions} dimensions · Local CPU</p>}
    <form className="document-inline" onSubmit={event => {
      event.preventDefault();
      clearResult();
      void run<Results>("search", { ...selection, query }, value => {
        setReady({ ...value, state: value.state === "empty_corpus" ? "empty_corpus" : "ready" });
        setResult(value);
      });
    }}>
      <label>Search mode<select aria-label="Search mode" value={mode} onChange={event => {
        invalidate(); setMode(event.target.value as Selection["mode"]); setSection(null);
      }}><option value="filing_inspection">Filing inspection</option><option value="as_of">As-of retrieval</option></select></label>
      {mode === "filing_inspection" ? <span>Selected filing v{version}</span> :
        <label>Search cutoff<input type="date" value={cutoff} required onChange={event => { invalidate(); setCutoff(event.target.value); }} /></label>}
      <label>Search section<select aria-label="Search section" value={section ?? ""} onChange={event => {
        invalidate(); setSection((event.target.value || null) as Selection["section"]);
      }}><option value="">All narrative sections</option>
        {(ready?.sections ?? (section ? [section] : [])).map(name => <option key={name} value={name}>{label(name)}</option>)}
      </select></label>
      <label>Search terms<input value={query} maxLength={240} required disabled={busy} onChange={event => {
        setQuery(event.target.value); clearResult();
      }} /></label>
      <button className="button primary" disabled={busy || !usable || !query.trim() || !ready?.source ||
        semantic && ready.state !== "ready"}>Search passages</button>
    </form>
    <button className="button" disabled={busy || !usable || !prepareAllowed} onClick={() => {
      clearResult(); void run<Readiness>("prepare", selection, setReady);
    }}>{semantic ? "Prepare local embeddings" : "Prepare search passages"}</button>
    {semantic && ready?.state === "preparing" && !busy && <button className="button" onClick={() => {
      void run<Readiness>("status", selection, setReady);
    }}>Refresh embedding status</button>}
    {(busy || ready?.state === "preparing") && <p className="status-note" role="status">{preparing || ready?.state === "preparing"
      ? "Preparing embeddings on the local CPU…" : "Checking documentary evidence…"}</p>}
    {error && <p className="error-banner" role="alert">{error}</p>}
    {ready?.reason && ready.state !== "not_prepared" && <p role="status">{ready.reason}</p>}
    {ready?.state === "not_prepared" && <p>{semantic ? ready.source ? "Prepare embeddings for this reviewed filing."
      : "Prepare search passages in lexical mode before creating embeddings." : "Prepare search passages for this reviewed filing."}</p>}
    {ready?.state === "stale" && <p>Prepare embeddings again for the current reviewed source.</p>}
    {ready?.source && <p>{ready.source.temporal_mode === "filing_inspection" ? "Filing inspection only" :
      "Operative filing at " + ready.source.as_of} · v{ready.source.version} · {ready.eligible_chunks} eligible passages.
      {" "}{semantic ? "Similarity uses vectors from this authorized selection." : "The index is built from this selection at search time."}</p>}
    {ready?.coverage && <p>Filing coverage · {ready.coverage.pages_considered} physical pages considered · {ready.coverage.withheld_table_page_count} table or grid pages withheld.
      Coverage gaps can hide disclosures.</p>}
    {ready?.state === "empty_corpus" && <p>No eligible narrative passages in this selection.</p>}
    {result?.state === "no_match" && <p>No matching eligible passages. This does not establish that the original lacks a disclosure.</p>}
    {result?.items.map((item, index) => <article key={item.chunk_id} className="document-card">
      <h5>{index + 1}. {item.headings.at(-1)?.text}</h5>
      <p>{label(item.headings.at(-1)?.classification ?? "")} · Physical {item.spans.length === 1 ? "page " : "pages "}
        {item.spans.map(span => span.page).join(", ")}</p>
      {semantic && item.score != null && <p>Semantic similarity {item.score.toFixed(3)} · Review the exact passage before drawing conclusions.</p>}
      <blockquote className="source-excerpt">{item.text}</blockquote>
      <div className="document-inline">
        <button className="button" disabled={busy} onClick={() => inspect(item)}>Inspect passage source</button>
        <button className="button" disabled={busy} onClick={() => inspect(item, true)}>Download passage original</button>
      </div>
      {opened === item.chunk_id && result.source && <div>
        <h6>Exact passage provenance</h6>
        <p>Issuer {result.source.issuer_id} · filing v{result.source.version} · original SHA-256 {result.source.original_sha256}
          {" "}· generation {result.source.generation_id} · manifest {result.source.manifest_sha256}
          {" "}· structure {result.source.structure_binding} · chunk {item.chunk_id} · content {item.content_sha256}</p>
        {item.spans.map((span, i) => <details key={span.page}>
          <summary>Native page {span.page} · offsets [{span.start}, {span.end})</summary>
          <p>Page SHA-256 {span.page_sha256}{span.flags.length ? " · " + span.flags.join(", ") : ""}</p>
          <pre className="document-native-text">{pages[i]?.text}</pre>
        </details>)}
      </div>}
    </article>)}
  </section>;
}
