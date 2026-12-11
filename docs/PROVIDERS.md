# Medicine data providers

## Principle
Pharmetix never invents medicine data and never ships a made-up API endpoint. The demo catalogue is **synthetic** (fictional brands, flagged `SYNTHETIC DEMO` in the UI). Real data enters only through (a) your own entries/imports, (b) a provider **you** configure from its own documentation, or (c) a data file you are licensed to use. Everything external lands in a staging table and needs a human to verify it (and enter/confirm the MRP) before it can be sold.

## Research findings (what could and could not be confirmed)
| Source | Indian brand coverage | What was verifiable | Built in |
|---|---|---|---|
| **RxNorm / RxNav (US NLM)** | None: US drug names and strengths only, no Indian brands, manufacturers or prices | Public REST endpoint `https://rxnav.nlm.nih.gov/REST/drugs.json?name=`, no key. NLM attribution is required | Dedicated adapter + preset. Useful for ingredient/strength vocabulary, not for Indian brands |
| **DrugSetu** (Indian medicine API) | Claims Indian brand coverage | The search URL and `X-API-Key` header appear on its public page. **Response schema, pricing and commercial terms are not public** (docs behind login) | Preset with only those documented facts. You must finish the response mapping (`query_param`, `results_path`, `field_map`) from the vendor docs after getting an account and a written licence |
| **Other Indian databases / datasets** (commercial spreadsheets such as Data Requisite, community datasets on GitHub) | Varies | Pricing/licence terms not published or restrictive; community datasets may be non-commercial or unverified | **File import with column mapping** into the verification queue. Check the licence first |
| Other vendors surveyed | Mostly marketing pages, no public schema, pricing or terms | Nothing confirmable | Generic REST adapter: any vendor with a documented JSON search endpoint can be added by configuration |

No pricing figures are quoted here because none could be confirmed. Treat the table as a starting point and re-check each vendor before signing up. Image use needs its own licence: external `image_url`s are never displayed or stored unless a reviewer sets `image_license_ok`.

## Architecture
`providers/` adapters (`generic_rest`, `rxnorm`, `filemap`) -> `providers/resilience.py` -> `services/provider_service.py` -> `routers/providers.py`.
* **Configuration per tenant** (Enterprise plan `api` feature): kind, https base URL, encrypted API key (Fernet; never returned by the API or logged), settings JSON, timeout, cache TTL, enabled, sync terms.
* **SSRF guard**: https only; localhost/private/link-local addresses refused; redirects not followed.
* **Resilience**: response cache table with TTL; stale-if-error (flagged `stale` in results); retry with exponential backoff + jitter; honours `Retry-After`; auth errors are not retried; circuit breaker opens after 3 consecutive failed calls for 5 minutes; request log stores provider/outcome/latency only (no keys, no bodies).
* **Unified search** (`GET /search/medicines`): your catalogue first, then every enabled provider. A failing provider returns a warning but never breaks the search. External rows are annotated `new / duplicate / possible_match`.
* **Matching**: duplicate by barcode, already-imported external id, or same composition key + brand + manufacturer; possible match by name similarity >= 0.88. Composition equality uses the deterministic composition key.
* **Verification workflow**: `POST /providers/candidates/{id}/review` with `accept` (creates a catalogue medicine, requires parseable composition and MRP), `link` (attach to an existing medicine) or `reject`. Duplicates need `force`. Reviewer and note are audited.
* **Sync**: `python -m app.sync [--loop HOURS]` (compose service `sync`) stages new candidates for each enabled provider's `sync_terms`. Idempotent; one failing term does not stop the rest.
* **AI Smart Alternatives**: `POST /alternatives/external` takes an external result, computes its composition key and returns exact-composition medicines you actually stock, with batch, expiry, MRP, selling price, cheapest first. Equivalence is rule-based only.

## Tested vs not tested
Tested with mocked transports (20 tests in `tests/test_providers.py`): config validation, SSRF, key never exposed, plan gate, search + matching, caching, retries, Retry-After, circuit breaker, stale cache, sync, verification, file import, RxNorm parsing, disabled providers never called.
**Not tested:** any live provider (the build sandbox has no outbound access to them). The RxNorm adapter's parsing follows the documented response shape but has not been run against the live service. Your first real call should be made with the **Test** button in Medicine Data -> Providers.
