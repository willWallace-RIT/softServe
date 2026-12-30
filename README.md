# Federated Design Backend Prototype

A zero-dependency Python backend prototype for a federated web design architecture where **writing**, **CSS design**, and **pictures** each expose **5 threads** (`w_t1`–`w_t5`, `c_t1`–`c_t5`, `p_t1`–`p_t5`) backed by personalized JSON worker profiles.

## Features
- **5 Threads per Domain (`writing`, `css`, `pictures`)**: Defined in `data/federated_workers.json` with creator handles, archetypes, trait vectors, and style datasets.
- **No External LLM API Calls**: Uses a local deterministic synthesis step (`synthesize_local_llm_content`) so it loads and runs cleanly offline.
- **Per-Request Visitor Personality & Anti-Echo-Chamber Drift**: Generates a random visitor personality metric per request, scores candidate threads by trait affinity, and applies a controlled drift trigger to prevent static echo chambers.
- **Mock Banner Ad & Granular Telemetry**: Computes payout splits across the active threads and logs telemetry events to `telemetry_log.jsonl`.

## Usage
```bash
python server.py --serve
```

### Endpoints
- `GET /api/site` — Generates a visitor profile, selects threads, synthesizes site/banner payloads, and records telemetry.
- `GET /api/workers` — Lists all 15 federated worker threads grouped by domain.
- `GET /api/telemetry` — Reads recorded telemetry events.
- `POST /api/telemetry` — Ingests additional telemetry event payloads.
