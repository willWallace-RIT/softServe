# Federated Design Backend Prototype (v2)

A zero-dependency Python backend prototype for a federated web design architecture where **writing**, **CSS design**, and **pictures** each expose **5 threads** (`w_t1`–`w_t5`, `c_t1`–`c_t5`, `p_t1`–`p_t5`) backed by personalized JSON worker profiles, **with no external LLM API calls**.

## Features
- **5 Threads per Domain (`writing`, `css`, `pictures`)**: Defined in `data/federated_workers.json` with creator handles, archetypes, trait vectors, style datasets, and deterministic `origin_server` URLs (`https://{domain}-{thread_id}.fednode.local`).
- **No External LLM API Calls**: Uses a local deterministic synthesis step (`synthesize_local_llm_content`) so it runs cleanly offline.
- **Per-Request Visitor Personality & Anti-Echo-Chamber Drift**: Generates a random visitor personality metric per request, scores candidate threads by trait affinity, and applies a controlled drift trigger to prevent static echo chambers.
- **Banner Ad Donation Split Analysis & Server Attribution**: Splits a simulated banner ad donation pool across the exact federated `origin_server` nodes that served the request, reserving a configurable orchestrator fee and emitting a `server_callback_payload` for payout acknowledgment.

## Banner Ad Donation Split Formula
For each request with gross banner ad value `G` (cents) and orchestrator fee `f` (default `5%`):
- `orchestrator_fee_cents = round(G * f)`
- `distributable_pool_cents = G - orchestrator_fee_cents`
- For each active worker/origin server `i`:
  - `effective_weight_i = base_payout_weight_i * (0.5 + affinity_score_i)`
  - `normalized_share_i = effective_weight_i / sum(effective_weights)`
  - `donation_cents_i = round(distributable_pool_cents * normalized_share_i)` (with exact remainder assigned to the final server so cents always sum to 100%).

## Usage
```bash
# Dry run (prints assembled site payload, banner ad donation split analysis, and telemetry)
python server.py

# Start HTTP server (default port 8080)
python server.py --serve
```

### Endpoints
- `GET /api/site` — Generates a visitor profile, selects threads, synthesizes site/banner payloads, runs donation split analysis, and records telemetry.
- `GET /api/workers` — Lists all 15 federated worker threads grouped by domain with `origin_server` URLs.
- `GET /api/telemetry` — Reads recorded telemetry events.
- `GET /api/telemetry/payout-summary` — Aggregates total donations owed per federated `origin_server`.
- `POST /api/telemetry` — Ingests additional telemetry event payloads.
- `POST /api/telemetry/payout-ack` — Accepts payout-split callback acknowledgments from downstream ad/donation handlers.
