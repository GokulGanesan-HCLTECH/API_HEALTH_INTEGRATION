"""Health aggregation: pure Python, no web framework."""
import math
from collections import Counter
from datetime import timedelta
from .loader import INTEGRATIONS

WINDOWS = {"1h": timedelta(hours=1), "24h": timedelta(hours=24), "7d": timedelta(days=7)}
MIN_REQUESTS = 20
SEVERITY = {"CRITICAL": 3, "DEGRADED": 2, "LOW_TRAFFIC": 1, "HEALTHY": 0}

def classify(r):
    """One bucket per request, so nothing is counted twice."""
    s = r["status"]
    if "timeout" in r["error"] or s in (408, 504): return "timeout"
    if s == 429: return "rate_limit"
    if s is None: return "5xx"  # transport error with no response
    if s >= 500: return "5xx"
    if s >= 400: return "4xx"   # client/config warning, never affects status
    return "ok"

def percentile(values, p):
    """Nearest-rank percentile; None if no latency data."""
    if not values: return None
    v = sorted(values)
    return v[max(0, math.ceil(p / 100 * len(v)) - 1)]

def metrics(rows):
    c = Counter(classify(r) for r in rows)
    lat = [r["latency"] for r in rows if r["latency"] is not None]
    n = len(rows)
    rate = lambda k: round(100 * k / n, 2) if n else None
    return {"requests": n,
            "errors": {k: c[k] for k in ("5xx", "timeout", "rate_limit", "4xx")},
            "failure_rate_pct": rate(c["5xx"] + c["timeout"]),
            "rate_limit_pct": rate(c["rate_limit"]),
            "client_warning_pct": rate(c["4xx"]),
            **{f"p{p}_ms": percentile(lat, p) for p in (50, 95, 99)}}

def evaluate(rows, baseline_p95):
    m = metrics(rows)
    n = m["requests"]
    # Traffic floor: too little data to judge either axis
    if n < MIN_REQUESTS:
        return {**m, "availability": "LOW_TRAFFIC", "performance": "LOW_TRAFFIC", "status": "LOW_TRAFFIC"}
    # Availability: >5% CRITICAL, 2-5% inclusive DEGRADED, <2% HEALTHY.
    # Unrounded ratio; 429s are reported separately and excluded, per the threshold rule.
    pct = 100 * sum(classify(r) in ("5xx", "timeout") for r in rows) / n
    avail = "CRITICAL" if pct > 5 else "DEGRADED" if pct >= 2 else "HEALTHY"
    # Performance: p95 above 3000 ms OR above twice the 7-day baseline
    p95 = m["p95_ms"]
    slow = p95 is not None and (p95 > 3000 or (baseline_p95 is not None and p95 > 2 * baseline_p95))
    perf = "DEGRADED" if slow else "HEALTHY"
    return {**m, "availability": avail, "performance": perf,
            "status": max(avail, perf, key=SEVERITY.get)}

class HealthEngine:
    def __init__(self, records, quality=None):
        self.quality = quality or {}
        self.as_of = max(r["ts"] for r in records)  # "now" = latest seed timestamp
        self.results = {i: self._build(i, [r for r in records if r["integration"] == i]) for i in INTEGRATIONS}

    def _build(self, iid, rows):
        sliced = {k: [r for r in rows if r["ts"] > self.as_of - d] for k, d in WINDOWS.items()}
        base = metrics(sliced["7d"])
        base_p95 = base["p95_ms"] if base["requests"] >= MIN_REQUESTS else None
        windows = {k: evaluate(v, base_p95) for k, v in sliced.items()}
        # Current status = worst of 1h and 24h among windows with enough traffic
        judged = [windows[k]["status"] for k in ("1h", "24h") if windows[k]["status"] != "LOW_TRAFFIC"]
        status = max(judged, key=SEVERITY.get) if judged else "LOW_TRAFFIC"
        failing = Counter(r["endpoint"] for r in sliced["24h"] if classify(r) in ("5xx", "timeout", "rate_limit"))
        codes = {}
        for r in sliced["24h"]:
            kind = classify(r)
            if kind != "ok":
                codes.setdefault(kind, Counter())[str(r["status"] or "no_response")] += 1
        return {"id": iid, "tier": INTEGRATIONS[iid], "status": status, "windows": windows,
                "error_codes_24h": codes,
                "top_failing_endpoints_24h": [{"endpoint": e, "failures": n} for e, n in failing.most_common(3)],
                "summary": self._summary(iid, windows),
                "last_seen": max(r["ts"] for r in rows).isoformat() if rows else None}

    def _summary(self, iid, w):
        base, parts = w["7d"], []
        for k in ("1h", "24h"):
            cur = w[k]
            if cur["requests"] < MIN_REQUESTS:
                parts.append(f"Last {k}: only {cur['requests']} requests, too few to judge.")
                continue
            text = (f"Last {k}: failure rate {cur['failure_rate_pct']}% "
                    f"(7-day {base['failure_rate_pct']}%)")
            if cur["p95_ms"] is not None and base["p95_ms"] is not None:
                text += f", p95 {cur['p95_ms']:.0f} ms (7-day {base['p95_ms']:.0f} ms)"
            parts.append(text + ".")
        return f"{iid}: " + " ".join(parts)

    def overview(self):
        # Worst status first; within a status, the more important tier first
        ordered = sorted(self.results.values(), key=lambda r: (-SEVERITY[r["status"]], r["tier"], r["id"]))
        top = ordered[0]
        return {"as_of": self.as_of.isoformat(), "overall_status": top["status"],
                "driven_by": {"id": top["id"], "tier": top["tier"]},
                "integrations": [{**{k: r[k] for k in ("id", "tier", "status", "summary", "last_seen")},
                                  **{f"w{k}": r["windows"][k] for k in ("1h", "24h", "7d")}} for r in ordered],
                "data_quality": self.quality}

    def details(self, iid):
        r = self.results.get(iid)
        return r and {"as_of": self.as_of.isoformat(), **r}
