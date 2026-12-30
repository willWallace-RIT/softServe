from __future__ import annotations

import json
import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
WORKERS_JSON_PATH = BASE_DIR / "data" / "federated_workers.json"
TELEMETRY_LOG_PATH = BASE_DIR / "telemetry_log.jsonl"


@dataclass(frozen=True)
class FederatedWorker:
    worker_id: str
    owner_handle: str
    domain: str  # "writing" | "css" | "pictures"
    thread_id: str  # 5 threads per domain: t1..t5
    archetype: str
    traits: dict[str, float]  # density, warmth, structure, experimentalism, contrast
    style_dataset: dict[str, Any]
    base_payout_weight: float
    origin_server: str = ""


def load_federated_workers(json_path: Path = WORKERS_JSON_PATH) -> list[FederatedWorker]:
    raw_items = json.loads(json_path.read_text(encoding="utf-8"))
    workers = []
    for item in raw_items:
        domain = item["domain"]
        thread_id = item["thread_id"]
        origin = item.get("origin_server") or f"https://{domain}-{thread_id}.fednode.local"
        workers.append(
            FederatedWorker(
                worker_id=item["worker_id"],
                owner_handle=item["owner_handle"],
                domain=domain,
                thread_id=thread_id,
                archetype=item["archetype"],
                traits=item["traits"],
                style_dataset=item["style_dataset"],
                base_payout_weight=float(item["base_payout_weight"]),
                origin_server=origin,
            )
        )
    return workers


FEDERATED_WORKERS: list[FederatedWorker] = load_federated_workers()
TRAIT_KEYS = ("density", "warmth", "structure", "experimentalism", "contrast")


def generate_visitor_personality(rng: random.Random) -> dict[str, Any]:
    """Generates a fresh personality metric vector for each site request."""
    traits = {k: round(rng.uniform(0.05, 0.95), 3) for k in TRAIT_KEYS}

    if traits["experimentalism"] >= 0.72 and traits["structure"] <= 0.45:
        visitor_archetype = "Exploratory Maverick"
    elif traits["structure"] >= 0.72 and traits["density"] >= 0.65:
        visitor_archetype = "Structured Analyst"
    elif traits["warmth"] >= 0.72 and traits["experimentalism"] < 0.70:
        visitor_archetype = "Warm Conversationalist"
    elif traits["density"] <= 0.35 and traits["contrast"] <= 0.45:
        visitor_archetype = "Quiet Contemplative"
    else:
        visitor_archetype = "Balanced Synthesizer"

    return {
        "visitor_id": f"vis_{uuid.uuid4().hex[:10]}",
        "archetype": visitor_archetype,
        "traits": traits,
    }


def _affinity_score(visitor_traits: dict[str, float], worker_traits: dict[str, float]) -> float:
    """Computes affinity in [0.0, 1.0] from normalized Euclidean distance."""
    max_dist = (len(TRAIT_KEYS)) ** 0.5
    sq_diff_sum = sum((visitor_traits[k] - worker_traits[k]) ** 2 for k in TRAIT_KEYS)
    dist = sq_diff_sum ** 0.5
    return round(max(0.0, 1.0 - (dist / max_dist)), 4)


def select_federated_threads(
    visitor: dict[str, Any],
    rng: random.Random,
    drift_probability: float = 0.28,
) -> dict[str, Any]:
    """
    Pairs visitor personality with matching worker threads across all 3 domains
    (5 threads per domain available), applying a controlled anti-echo-chamber drift trigger.
    """
    visitor_traits = visitor["traits"]
    selections: dict[str, dict[str, Any]] = {}
    all_domain_rankings: dict[str, list[dict[str, Any]]] = {}

    for domain in ("writing", "css", "pictures"):
        candidates = [w for w in FEDERATED_WORKERS if w.domain == domain]
        scored = []
        for w in candidates:
            affinity = _affinity_score(visitor_traits, w.traits)
            scored.append((affinity, w))
        scored.sort(key=lambda item: item[0], reverse=True)

        all_domain_rankings[domain] = [
            {
                "worker_id": w.worker_id,
                "thread_id": w.thread_id,
                "owner_handle": w.owner_handle,
                "origin_server": w.origin_server,
                "archetype": w.archetype,
                "affinity": aff,
            }
            for aff, w in scored
        ]

        top_affinity, top_worker = scored[0]
        drift_triggered = rng.random() < drift_probability and len(scored) > 1

        if drift_triggered:
            drift_pool = scored[1:]
            chosen_affinity, chosen_worker = rng.choice(drift_pool)
            selection_mode = "anti_echo_chamber_drift"
        else:
            chosen_affinity, chosen_worker = top_affinity, top_worker
            selection_mode = "archetype_match"

        selections[domain] = {
            "worker": chosen_worker,
            "affinity": chosen_affinity,
            "selection_mode": selection_mode,
            "drift_triggered": drift_triggered,
        }

    return {
        "selections": selections,
        "rankings": all_domain_rankings,
        "pool_size_per_domain": 5,
    }


def synthesize_local_llm_content(
    visitor: dict[str, Any],
    thread_selection: dict[str, Any],
) -> dict[str, Any]:
    """
    Local server-side synthesis stub (no external LLM API calls).
    Adapts personalized worker JSON datasets to the visitor's personality vector.
    """
    w_sel = thread_selection["selections"]["writing"]
    c_sel = thread_selection["selections"]["css"]
    p_sel = thread_selection["selections"]["pictures"]

    w_data = w_sel["worker"].style_dataset
    c_data = c_sel["worker"].style_dataset
    p_data = p_sel["worker"].style_dataset

    density = visitor["traits"]["density"]
    blocks = w_data["body_blocks"] if density >= 0.45 else w_data["body_blocks"][:1]

    compiled_css_rules = [
        f":root {{ {', '.join(f'{k}: {v}' for k, v in c_data['css_vars'].items())}; }}",
        "body { background: var(--bg); color: var(--ink); font-family: var(--font-sans); margin: 0; }",
        ".federated-card { background: var(--surface); border: var(--border-style); border-radius: var(--radius); padding: var(--grid-gap); }",
    ]

    return {
        "writing": {
            "source_thread": w_sel["worker"].thread_id,
            "origin_server": w_sel["worker"].origin_server,
            "owner_handle": w_sel["worker"].owner_handle,
            "archetype": w_sel["worker"].archetype,
            "headline": w_data["headline"],
            "lead": w_data["lead"],
            "body_blocks": blocks,
            "cta": w_data["cta"],
        },
        "css": {
            "source_thread": c_sel["worker"].thread_id,
            "origin_server": c_sel["worker"].origin_server,
            "owner_handle": c_sel["worker"].owner_handle,
            "archetype": c_sel["worker"].archetype,
            "layout_mode": c_data["layout_mode"],
            "css_vars": c_data["css_vars"],
            "compiled_stylesheet": "\n".join(compiled_css_rules),
        },
        "pictures": {
            "source_thread": p_sel["worker"].thread_id,
            "origin_server": p_sel["worker"].origin_server,
            "owner_handle": p_sel["worker"].owner_handle,
            "archetype": p_sel["worker"].archetype,
            "slot": p_data["slot"],
            "alt": p_data["alt"],
            "svg_spec": p_data["svg_spec"],
        },
    }


def analyze_banner_ad_and_donation_split(
    request_id: str,
    visitor: dict[str, Any],
    thread_selection: dict[str, Any],
    total_payout_cents: int = 100,
    orchestrator_fee_pct: float = 0.05,
) -> dict[str, Any]:
    """
    Performs attribution and split analysis for a simulated banner ad & donation pool
    across the specific federated origin servers that fulfilled this site request.
    Uses each worker's base_payout_weight combined with their pairing affinity score.
    """
    orchestrator_fee_cents = int(round(total_payout_cents * orchestrator_fee_pct))
    distributable_pool_cents = max(0, total_payout_cents - orchestrator_fee_cents)

    active_items = []
    raw_weights: list[float] = []
    for domain in ("writing", "css", "pictures"):
        sel = thread_selection["selections"][domain]
        worker: FederatedWorker = sel["worker"]
        affinity: float = sel["affinity"]
        effective_weight = round(worker.base_payout_weight * (0.5 + affinity), 4)
        raw_weights.append(effective_weight)
        active_items.append((domain, worker, affinity, sel["selection_mode"], effective_weight))

    weight_sum = sum(raw_weights) or 1.0
    server_allocations = []
    allocated_so_far = 0

    for idx, (domain, worker, affinity, mode, eff_weight) in enumerate(active_items):
        share_ratio = eff_weight / weight_sum
        if idx < len(active_items) - 1:
            cents = int(round(distributable_pool_cents * share_ratio))
            allocated_so_far += cents
        else:
            cents = max(0, distributable_pool_cents - allocated_so_far)

        server_allocations.append(
            {
                "origin_server": worker.origin_server,
                "domain": domain,
                "worker_id": worker.worker_id,
                "thread_id": worker.thread_id,
                "owner_handle": worker.owner_handle,
                "archetype": worker.archetype,
                "selection_mode": mode,
                "affinity_score": affinity,
                "base_payout_weight": worker.base_payout_weight,
                "effective_weight": eff_weight,
                "normalized_share": round(share_ratio, 4),
                "donation_cents": cents,
                "donation_usd": round(cents / 100.0, 4),
            }
        )

    return {
        "analysis_version": "1.0",
        "mode": "banner_ad_donation_split",
        "request_id": request_id,
        "visitor_id": visitor["visitor_id"],
        "gross_banner_ad_cents": total_payout_cents,
        "orchestrator_fee_pct": orchestrator_fee_pct,
        "orchestrator_fee_cents": orchestrator_fee_cents,
        "distributable_pool_cents": distributable_pool_cents,
        "servers_used_count": len(server_allocations),
        "funding_distribution_formula": (
            "donation_i = remainder_safe(distributable_pool * "
            "(base_weight_i * (0.5 + affinity_i)) / sum(effective_weights))"
        ),
        "server_allocations": server_allocations,
        "server_callback_payload": {
            "callback_endpoint": "/api/telemetry/payout-ack",
            "request_id": request_id,
            "visitor_id": visitor["visitor_id"],
            "servers_used": [
                {
                    "origin_server": a["origin_server"],
                    "worker_id": a["worker_id"],
                    "thread_id": a["thread_id"],
                    "share": a["normalized_share"],
                    "amount_cents": a["donation_cents"],
                }
                for a in server_allocations
            ],
        },
    }


def build_banner_telemetry(
    request_id: str,
    visitor: dict[str, Any],
    split_analysis: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    timestamp = datetime.now(timezone.utc).isoformat()
    events = []
    for a in split_analysis["server_allocations"]:
        events.append(
            {
                "event_id": f"tel_{uuid.uuid4().hex[:12]}",
                "timestamp": timestamp,
                "request_id": request_id,
                "visitor_id": visitor["visitor_id"],
                "visitor_archetype": visitor["archetype"],
                "origin_server": a["origin_server"],
                "domain": a["domain"],
                "worker_id": a["worker_id"],
                "thread_id": a["thread_id"],
                "owner_handle": a["owner_handle"],
                "designer_archetype": a["archetype"],
                "selection_mode": a["selection_mode"],
                "affinity_score": a["affinity_score"],
                "payout_share_ratio": a["normalized_share"],
                "payout_cents": a["donation_cents"],
            }
        )

    with TELEMETRY_LOG_PATH.open("a", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps(ev) + "\n")

    banner = {
        "ad_slot_id": "banner_top_728x90_sim",
        "campaign": "Federated Commons Donation Split (Simulated)",
        "gross_payout_cents": split_analysis["gross_banner_ad_cents"],
        "orchestrator_fee_cents": split_analysis["orchestrator_fee_cents"],
        "distributable_pool_cents": split_analysis["distributable_pool_cents"],
        "granular_splits": split_analysis["server_allocations"],
        "telemetry_endpoint": "/api/telemetry",
        "payout_callback_endpoint": "/api/telemetry/payout-ack",
    }
    return banner, events


def aggregate_telemetry_by_server() -> dict[str, Any]:
    """Reads telemetry_log.jsonl and aggregates total donations owed per federated origin server."""
    if not TELEMETRY_LOG_PATH.exists():
        return {"total_events": 0, "total_payout_cents": 0, "servers": {}}

    servers: dict[str, dict[str, Any]] = {}
    total_cents = 0
    lines = [ln for ln in TELEMETRY_LOG_PATH.read_text(encoding="utf-8").strip().splitlines() if ln.strip()]
    for ln in lines:
        ev = json.loads(ln)
        if "origin_server" not in ev:
            continue
        origin = ev.get("origin_server", "unknown")
        cents = int(ev.get("payout_cents", 0))
        total_cents += cents
        if origin not in servers:
            servers[origin] = {
                "origin_server": origin,
                "domain": ev.get("domain"),
                "worker_id": ev.get("worker_id"),
                "owner_handle": ev.get("owner_handle"),
                "requests_served": 0,
                "total_payout_cents": 0,
            }
        entry = servers[origin]
        entry["requests_served"] += 1
        entry["total_payout_cents"] += cents

    return {
        "total_events": len(lines),
        "total_payout_cents": total_cents,
        "servers": servers,
    }


def handle_site_request(
    seed: int | None = None,
    payout_cents: int = 100,
    orchestrator_fee_pct: float = 0.05,
) -> dict[str, Any]:
    """Orchestrates a single backend mockup site render without external LLM calls."""
    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    request_id = f"req_{uuid.uuid4().hex[:12]}"

    visitor = generate_visitor_personality(rng)
    thread_selection = select_federated_threads(visitor, rng)
    site_payload = synthesize_local_llm_content(visitor, thread_selection)
    split_analysis = analyze_banner_ad_and_donation_split(
        request_id=request_id,
        visitor=visitor,
        thread_selection=thread_selection,
        total_payout_cents=payout_cents,
        orchestrator_fee_pct=orchestrator_fee_pct,
    )
    banner_ad, telemetry_events = build_banner_telemetry(
        request_id=request_id,
        visitor=visitor,
        split_analysis=split_analysis,
    )

    return {
        "request_id": request_id,
        "llm_mode": "local-deterministic-stub (no external API calls)",
        "visitor_personality": visitor,
        "federation_summary": {
            "threads_per_domain": 5,
            "active_domains": ["writing", "css", "pictures"],
            "selections": {
                d: {
                    "worker_id": v["worker"].worker_id,
                    "thread_id": v["worker"].thread_id,
                    "origin_server": v["worker"].origin_server,
                    "owner_handle": v["worker"].owner_handle,
                    "archetype": v["worker"].archetype,
                    "affinity": v["affinity"],
                    "selection_mode": v["selection_mode"],
                    "drift_triggered": v["drift_triggered"],
                }
                for d, v in thread_selection["selections"].items()
            },
            "rankings": thread_selection["rankings"],
        },
        "site_payload": site_payload,
        "banner_ad_split_analysis": split_analysis,
        "banner_ad": banner_ad,
        "telemetry_ingest": {
            "events_recorded": len(telemetry_events),
            "log_file": str(TELEMETRY_LOG_PATH),
            "events": telemetry_events,
        },
    }


class FederatedPrototypeHandler(BaseHTTPRequestHandler):
    def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/site":
            self._send_json(200, handle_site_request())
            return

        if parsed.path == "/api/workers":
            grouped: dict[str, list[dict[str, Any]]] = {"writing": [], "css": [], "pictures": []}
            for w in FEDERATED_WORKERS:
                grouped[w.domain].append(
                    {
                        "worker_id": w.worker_id,
                        "owner_handle": w.owner_handle,
                        "origin_server": w.origin_server,
                        "thread_id": w.thread_id,
                        "archetype": w.archetype,
                        "traits": w.traits,
                        "base_payout_weight": w.base_payout_weight,
                    }
                )
            self._send_json(200, {"threads_per_domain": 5, "workers": grouped})
            return

        if parsed.path == "/api/telemetry":
            if not TELEMETRY_LOG_PATH.exists():
                self._send_json(200, {"count": 0, "events": []})
                return
            lines = TELEMETRY_LOG_PATH.read_text(encoding="utf-8").strip().splitlines()
            events = [json.loads(line) for line in lines if line.strip()]
            self._send_json(200, {"count": len(events), "events": events})
            return

        if parsed.path == "/api/telemetry/payout-summary":
            self._send_json(200, aggregate_telemetry_by_server())
            return

        self._send_json(
            404,
            {
                "error": "Not found",
                "endpoints": [
                    "GET /api/site",
                    "GET /api/workers",
                    "GET /api/telemetry",
                    "GET /api/telemetry/payout-summary",
                    "POST /api/telemetry",
                    "POST /api/telemetry/payout-ack",
                ],
            },
        )

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        content_length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(content_length) if content_length > 0 else b"{}"
        try:
            data = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json(400, {"error": "Invalid JSON payload"})
            return

        if parsed.path == "/api/telemetry":
            events = data.get("events") if isinstance(data, dict) and isinstance(data.get("events"), list) else [data]
            with TELEMETRY_LOG_PATH.open("a", encoding="utf-8") as f:
                for ev in events:
                    f.write(json.dumps(ev) + "\n")
            self._send_json(201, {"status": "ingested", "events_recorded": len(events)})
            return

        if parsed.path == "/api/telemetry/payout-ack":
            ack_entry = {
                "ack_id": f"ack_{uuid.uuid4().hex[:10]}",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "received": data,
            }
            with TELEMETRY_LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(json.dumps(ack_entry) + "\n")
            self._send_json(202, {"status": "acknowledged", "ack": ack_entry})
            return

        self._send_json(404, {"error": "Not found"})


def run_server(host: str = "127.0.0.1", port: int = 8080) -> None:
    server = ThreadingHTTPServer((host, port), FederatedPrototypeHandler)
    print(f"Federated backend running at http://{host}:{port}")
    print(
        "Endpoints: GET /api/site | GET /api/workers | GET /api/telemetry | "
        "GET /api/telemetry/payout-summary | POST /api/telemetry | POST /api/telemetry/payout-ack"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down backend server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    import sys
    if "--serve" in sys.argv:
        run_server()
    else:
        sample = handle_site_request(seed=42, payout_cents=100)
        print(json.dumps(sample, indent=2))
