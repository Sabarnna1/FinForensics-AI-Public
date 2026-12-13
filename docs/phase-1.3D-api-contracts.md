# Phase 1.3D generated API contracts

## What changed

The dashboard previously declared API response interfaces in `app/api.ts` and workbook preview shapes in `app/workbook.tsx`. These declarations did not describe every field returned by analysis and could fall out of step with the API. FastAPI now publishes explicit contracts for all implemented JSON responses and download media types. `backend/models.py` defines financial inputs and handles runtime validation. `backend/contracts.py` defines shapes at the response boundary. `backend/main.py` associates those shapes with routes and error responses.

The schemas cover statements, analysis periods, Beneish and Altman components, Benford and coursework results, contextual interpretations, numerical reason codes, source-cell evidence, workbook mapping and staged confirmation, audit pages and errors. Standard statement and digit inputs accept monetary strings as well as JSON numbers and nulls. A blank or missing financial input stays unavailable. Required nullable response values are represented separately from fields omitted on a particular metric, such as coefficients on some ratios.

## Generation and drift checks

Run these commands from the repository root after installing the Python and npm dependencies.

```cmd
npm run api:export
npm run api:generate
npm run api:check
npm run typecheck
```

| Output or component | Purpose |
| --- | --- |
| `scripts/export_openapi.py` | Calls the live FastAPI application object's `openapi()` method and writes sorted, UTF-8 OpenAPI JSON. It does not run startup or open a database. |
| `docs/openapi.json` | Checked-in API schema snapshot. Also available from the running API at `/openapi.json`. |
| `scripts/api-contracts.mjs` | Exports the schema in memory and invokes pinned `openapi-typescript` 7.13.0. It uses the local `.venv` when available, otherwise Python on PATH. Set `FINFORENSICS_PYTHON` to override the interpreter. |
| `app/api.generated.ts` | Checked-in generated `paths`, `operations` and `components` types. `app/api.ts` provides aliases used by the UI. |
| `npm run api:check` | Regenerates both artifacts in memory and fails if either checked-in file differs. It accepts platform line-ending differences and leaves the files alone. |

Use `api:export` when inspecting just the schema and `api:generate` when updating both artifacts. Never hand-edit generated files. The frontend CI job installs the pinned Python dependencies and uses the npm lockfile, then runs `api:check`, TypeScript validation and the build. The checked-in artifacts also let a frontend-only checkout type-check without a running API or installed Python.

## Runtime boundaries

The document extraction API uses the saved case and reviewed issuer scope. Generation progress and bounded page metadata are separate from the one-page text response. Text responses use `Cache-Control: no-store` and require the original PDF to match its registered fingerprint. The saved v4 checkpoint verified the extraction route contract, both saved dashboards and registry views and all four financial history and report history scopes. [Extraction endpoints and review workflow](phase-2.1B-native-extraction.md#api-and-review-workflow)

Pydantic validates domain inputs and FastAPI validates JSON responses returned as ordinary objects. Existing cached routes still send pre-serialized JSON to preserve their fast path, while tests validate their actual response bodies through the documented models. The staged confirmation route still streams a size-limited JSON body before Pydantic validation. Its complete request schema is derived from `StagedConfirmation` and embedded in OpenAPI without changing that limit. The legacy multipart `mapping` fields carry JSON text and are interpreted by the existing validators.

Generated TypeScript types constrain compile-time declarations and checked payloads. They do not parse or validate an arbitrary HTTP response at runtime. The fetch helper still handles network errors and both string and structured validation details defensively. Financial calculations, cached lookup behavior and response null semantics remain in the backend.

Phase 2.1A adds scoped Pydantic document contracts under `/api/cases/{case_id}/documents`. OpenAPI describes the single-file multipart upload and binary attachment response. The runtime parser enforces completeness, byte limits and one uploaded file. JSON operations validate reviewed metadata and return sanitized errors. [Document endpoints and examples](phase-2.1A-document-registry.md#api-and-frontend)

Phase 2.1C adds bounded read, generate and review routes below an exact document extraction generation. Existing routes and component schemas are preserved. The application separates native spans, unassociated token previews and supported cell proposals, and rejects stale, mismatched or unreviewable evidence. [Structure API operations](phase-2.1C-document-structure.md#api-and-review)

Each `raw_previews` element contains only a source token span. A preview has no normalized amount, review, row, period or currency association. `amount` is a candidate on a supported cell and requires an explicit current-binding review. The competition scope defers promotion of genuine PDF table values to verified structured numeric evidence. [Evidence handoff](phase-2.1C-document-structure.md#competition-scope-decision-and-final-validation)

Phase 2.2A adds typed POST operations under `/api/cases/{case_id}/documents/{series_id}/lexical/{status,prepare,search,citation}`. Inspection requires a version. As-of requires a reviewed cutoff and resolves the operative version before opening chunks. Search returns ranked, exact narrative spans, corpus identity and coverage. Citation requests revalidate corpus and chunk identity before the browser opens the existing source routes. Unverified chronology, stale references and capacity failures never return passages. The document no-store and origin protections apply to these routes. [Lexical API and evidence boundary](phase-2.2A-chunking.md#lexical-index-and-requests)

Phase 2.2B adds optional typed POST operations under the same filing-series path at `/semantic/{status,prepare,search,citation}`. These expose local model readiness, atomic preparation and exact dense candidate ranking. A semantic candidate retains the lexical passage and citation shape, and its score is cosine similarity. A disabled, unavailable or stale semantic path never substitutes lexical results. [Semantic API and source verification](phase-2.2B-semantic-retrieval.md#api-and-ownership)

Phase 2.2C adds a read-only D2 catalog at `GET /api/cases/{case_id}/documents/knowledge` and POST operations at `/knowledge/search` and `/knowledge/citation` on that same case documents base. Signed context IDs select independently reviewed applicability. The endpoints do not accept legal facts, raw issuer content, release upload or review decisions. [D2 scope and release workflow](phase-2.2C-authoritative-knowledge.md)

Phase 2.3 adds `POST /investigations`, `GET /investigations/{report_id}` and `POST /investigations/{report_id}/observations/{observation_id}/review` under the same filing-series base. Requests bind exact inspection or operative scope and the selected reporting basis. Responses carry complete verified D3 excerpts, provenance, explicit withholding and session-bound review. Review requests accept a decision, rationale and exact packet and qualification references. Hosted requests receive a typed denial. [Investigation API and storage boundary](phase-2.3-documentary-investigation.md#api-frontend-and-storage)
