# Web2Sheet Backend — API contract

Local URL: `http://127.0.0.1:8787`. JSON responses unless otherwise stated.
Health, the console assets and OpenAPI schema are public locally; all
research and upload endpoints require `X-API-Key`. The key is generated
once in the backend state folder. Never hard-code it into a published app.
The local browser console provides a safe way to paste the key per session.

Use the actual job ID returned by POST /research, not a product name,
in report URLs. Poll /status/{job_id} approximately every 1–2 seconds.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /health | Service, database readiness and worker health |
| GET | /openapi.json | Machine-readable contract |
| POST | /uploads/{kind} | Store an explicit local input; kind = ads, research, trends, media |
| DELETE | /uploads/{upload_id} | Remove unused upload; refused while queued/running jobs use it |
| POST | /research | Enqueue one job; returns 202 and job ID |
| GET | /status/{job_id} | Job state, recent events, optional intermediate summary |
| POST | /cancel/{job_id} | Cancel queued/running job |
| GET | /reports | Paginated job history |
| GET | /reports/{job_id} | Report summary, local HTML path and section URLs |
| GET | /product/{job_id} | Selected scope, supplied synonyms, source links |
| GET | /ads/{job_id} | Paginated exact-scope captured ad records + ranking |
| GET | /competitors/{job_id} | Competitor evidence, observed brand counts, unverified search candidates |
| GET | /market/{job_id} | Market and discussion evidence, source statuses |
| GET | /trends/{job_id} | Actual imported series and relative-interest statistics |
| GET | /creative-analysis/{job_id} | Copy cohorts, paginated analysis, visual count |
| GET | /visuals/{job_id} | Stored user-linked visual reviews and test hypotheses |
| GET | /strategy/{job_id} | Original concepts, source links, draft hypotheses and optional AI result |
| GET | /sources?query=...&country=IN | Source search links and configuration availability |
| GET | /skills | Six capability mappings, not an installed plugin |

## Request example

```json
{
  "query": "sanitary pads",
  "country": "IN",
  "ai": false,
  "live": false
}
```

Other optional fields: `synonyms` (comma-separated), `brand`, `feature`,
`offer`, `verified`, `period`, `seconds`. Only include features or
offers after confirming their truth and setting `verified: true`.
For uploaded inputs use `ad_upload`, `research_upload`, `trends_upload`,
`media_upload` as returned UUID-like IDs. A media upload additionally
requires `media_authorized: true` and `ad_id` (saved Meta Library ID or
Google creative ID). Unknown fields and user-supplied disk paths are refused.

Upload raw bytes in POST /uploads/{kind}; send `X-Filename: input.json`
(or .csv/.png/.jpg/.webp/.mp4 etc.) and the API key. Size and type are
bounded. The server chooses the actual storage path. Do not use arbitrary
local paths in API JSON. For API clients, send binary content directly,
not multipart. See OpenAPI for the research model.

Response:
```json
{"job_id":"<id>","status_url":"/status/<id>","report_url":"/reports/<id>"}
```

Statuses: queued, running, completed, completed_with_warnings, failed,
cancelled, interrupted. `report_ready` indicates base output exists,
even while optional AI is in progress. Treat terminal warnings or
errors separately; a saved partial report does not mean all sources
succeeded. Job records and existing evidence are not deleted on cancel.
Use GET /reports/{id} for the filesystem report location; captured
external creative links are not fetched or embedded by the API.

Pagination: `limit` 1–100, `offset` >= 0 (GET /ads, /creative-analysis,
/reports). Preserve the provider+ID pair when displaying cards. All ad
fields including availability, media URL candidates and transparency
appear under `record`; ranking is separate. Raw captured text is
untrusted; render with text escaping. Do not interpret missing numeric
fields as zeros.

HTTP errors include 401 (missing/wrong key), 404 (unknown IDs), 409
(wrong upload category, DB not ready or result not ready), 413 (size
limit), 422 (invalid fields), 429 (queue full). Retry report retrieval
only if job progress indicates it is not yet ready. All collection
authorization constraints still apply to API usage. API does not expose or
accept source credentials; configure approved access locally in the
environment before launching. The worker is limited to one at a time.

## App integration

Use the same-origin local API where possible. Local React development
origins http://localhost:3000 and :5173 and corresponding 127.0.0.1 origins
are allowlisted; other origins are denied browser CORS. For a future
app deployment, do not publish this server directly. An API adapter,
explicit user authentication, per-user isolation and authorized
provider infrastructure are separate production work.

## Decisions

`GET /decisions/{job_id}` returns the local evidence-derived decision packet and a previously validated cached choice if available. Legacy reports can be reconstructed from that exact archived scope without fetching live data. No provider call is made.

`POST /decisions/{job_id}/evaluate` accepts `{"confirm_public":true}` and requires a completed report, global free-text permission and the encrypted OpenRouter key for a cloud review. A small sample or provider failure returns a local-only choice and a clear message. Existing authentication applies. No external action or ad publishing occurs.
