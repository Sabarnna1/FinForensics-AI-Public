"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { json, request } from "./api";
import type { components } from "./api.generated";

type Schema = components["schemas"];
type Passage = Schema["KnowledgePassage"];
const label = (state: string) => state.replaceAll("_", " ");

export function KnowledgePanel({ base }: { base: string }) {
  const [open, setOpen] = useState(false);
  const [overview, setOverview] = useState<Schema["KnowledgeOverview"]>();
  const [context, setContext] = useState("");
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<Schema["KnowledgeResult"]>();
  const [citation, setCitation] = useState<Passage>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  const route = base + "/knowledge";

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    request<Schema["KnowledgeOverview"]>(route, { signal: controller.signal }).then(setOverview).catch(problem => {
      if (!controller.signal.aborted) setError(String(problem.message));
    });
    return () => {
      controller.abort();
      pending.current?.abort();
    };
  }, [open, route]);

  function clear() {
    pending.current?.abort();
    setResult(undefined);
    setCitation(undefined);
    setBusy(false);
    setError("");
  }

  useEffect(() => {
    const first = result?.passages?.[0];
    if (!result?.corpus_id || !first) return;
    const controller = new AbortController();
    const timer = window.setInterval(() => {
      void request<Passage>(route + "/citation", {
        ...json("POST", {context_id: context, corpus_id: result.corpus_id, passage_id: first.passage_id}),
        signal: controller.signal,
      }).catch(() => {
        if (!controller.signal.aborted) {
          setResult(undefined);
          setCitation(undefined);
          setError("The current authority evidence is unavailable.");
        }
      });
    }, 12000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [result, context, route]);

  async function run<T>(operation: string, payload: object, apply: (value: T) => void) {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError("");
    try {
      const value = await request<T>(route + operation, { ...json("POST", payload), signal: controller.signal });
      if (!controller.signal.aborted) apply(value);
    } catch (problem) {
      if (!controller.signal.aborted) {
        setResult(undefined);
        setCitation(undefined);
        setError(problem instanceof Error ? problem.message : "Reviewed knowledge is unavailable.");
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function search(event: FormEvent) {
    event.preventDefault();
    clear();
    void run<Schema["KnowledgeResult"]>("/search", { context_id: context || null, query }, setResult);
  }

  return <details className="document-card" aria-label="Authoritative knowledge" onToggle={event => {
    const shown = event.currentTarget.open;
    if (!shown) { clear(); setOverview(undefined); }
    setOpen(shown);
  }}>
    <summary><strong>Authoritative knowledge</strong></summary>
    <p>Authority context (D2) is separate from issuer disclosures (D3). Search identifies passages for review. An empty result does not establish the absence of a requirement.</p>
    {overview && <ul>{overview.sources.map((source, i) => <li key={source.instrument + "-" + i}>
      <a href={source.official_url} target="_blank" rel="noopener noreferrer">{source.title}</a>
      {" · "}{source.authority}{" · "}{label(source.state)}
      {source.edition && <> · {source.edition}</>}
      {source.effective_from && <> · Effective from {source.effective_from}{source.effective_before && " until " + source.effective_before + " (exclusive)"}</>}
    </li>)}</ul>}
    {overview?.state === "no_eligible_authority" && <p role="status">No independently admitted authority is available. Use issuer document search for attributable disclosures.</p>}
    {overview?.state === "stale_or_revoked" && <p role="status">The knowledge release is unavailable or no longer verifies.</p>}
    {overview?.state === "reviewed_release" && <form className="document-inline" onSubmit={search}>
      <label>Reviewed applicability<select value={context} onChange={event => {clear(); setContext(event.target.value);}}>
        <option value="">Applicability unknown</option>
        {overview.contexts.map(item => <option value={item.id} key={item.id}>
          {item.reporting_basis} · {item.framework} · {item.period_start} to {item.period_end} · as of {item.cutoff}
        </option>)}
      </select></label>
      <label>Authority search terms<input value={query} maxLength={240} required onChange={event => {
        clear(); setQuery(event.target.value);
      }}/></label>
      <button className="button primary" disabled={busy || !query.trim()}>Search authority</button>
    </form>}
    {busy && <p className="status-note" role="status">Verifying authority and applicability…</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    {result && <div role="status"><p>{result.state === "matches" ? "Verified source candidates. Relevance still requires review." : label(result.state)}</p>
      <ul>{result.decisions?.map(decision => <li key={decision.instrument}>{decision.instrument} · {label(decision.state)} · {decision.reason}</li>)}</ul>
    </div>}
    {result?.passages?.map(hit => <article key={hit.passage_id} className="document-card" style={{overflowWrap: "anywhere"}}>
      <h4>{hit.instrument} · {hit.edition} · {hit.citation.clause}</h4>
      <blockquote className="source-excerpt">{hit.citation.excerpt}</blockquote>
      {hit.related_passages.map(item => <blockquote key={item.clause} className="source-excerpt">{item.clause} · {item.excerpt}</blockquote>)}
      <button className="button" disabled={busy} onClick={() => {
        setCitation(undefined);
        void run<Passage>("/citation", { context_id: context, corpus_id: result.corpus_id, passage_id: hit.passage_id }, setCitation);
      }}>Verify exact authority citation</button>
      {citation?.passage_id === hit.passage_id && <p>
        Physical PDF page {citation.citation.page} · Source offsets [{citation.citation.start}, {citation.citation.end}) · SHA-256 {citation.source_sha256}
        {" · "}<a href={citation.official_url} target="_blank" rel="noopener noreferrer">Official authority source</a>
      </p>}
    </article>)}
  </details>;
}
