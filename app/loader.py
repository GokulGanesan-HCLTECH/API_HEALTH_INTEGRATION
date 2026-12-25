"""Load request logs (.jsonl/.json/.csv) into memory. Adjust ALIASES to match the real schema."""
import csv, json, math
from datetime import datetime, timezone
from pathlib import Path

ALIASES = {
    "timestamp": ("timestamp", "ts", "time"),
    "integration": ("integration", "integration_id", "service"),
    "status": ("status_code", "status", "http_status"),
    "latency_ms": ("latency_ms", "duration_ms", "response_time_ms"),
    "latency_s": ("latency_s", "duration_s"),
    "endpoint": ("endpoint", "path", "route"),
    "error": ("error_type", "error"),
}
INTEGRATIONS = {"payroll": 1, "e-signature": 2, "directory-sync": 2, "ats": 3, "notifications": 3}  # id: tier
NAMES = {"esignature": "e-signature", "e-sign": "e-signature", "directory": "directory-sync"}

def _pick(row, key):
    return next((row[a] for a in ALIASES[key] if row.get(a) not in (None, "")), None)

def _norm(name):
    n = str(name).strip().lower().replace("_", "-").replace(" ", "-")
    return NAMES.get(n, n)

def _time(v):
    try:
        t = datetime.fromtimestamp(float(v), timezone.utc)  # epoch seconds
    except (TypeError, ValueError):
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)  # naive = UTC

def _number(v, scale=1):
    try:
        n = float(v) * scale
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) and n >= 0 else None

def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        if path.suffix == ".csv":
            yield from csv.DictReader(f)
        elif path.suffix == ".json":
            yield from json.load(f)
        else:
            for line in f:
                if line.strip():
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        yield {}  # counted as skipped

def load(data_dir):
    records, quality = [], {"skipped_rows": 0, "missing_latency": 0}
    files = sorted(p for p in Path(data_dir).glob("*") if p.suffix in (".csv", ".json", ".jsonl"))
    if not files:
        raise RuntimeError(f"No log files found in {data_dir}")
    for path in files:
        for row in _rows(path):
            try:
                ts = _time(_pick(row, "timestamp"))
                name = _norm(_pick(row, "integration") or path.stem)
                raw = _pick(row, "status")
                status = int(float(raw)) if raw is not None else None
                error = str(_pick(row, "error") or "").lower()
                if name not in INTEGRATIONS or (status is None and not error):
                    raise ValueError("unknown integration or no outcome")
            except (TypeError, ValueError, OverflowError, OSError, AttributeError):
                quality["skipped_rows"] += 1
                continue
            latency = _number(_pick(row, "latency_ms"))
            if latency is None:
                latency = _number(_pick(row, "latency_s"), 1000)
            quality["missing_latency"] += latency is None
            records.append({"ts": ts, "integration": name, "status": status, "error": error,
                            "latency": latency, "endpoint": _pick(row, "endpoint") or "unknown"})
    if not records:
        raise RuntimeError("Log files contained no usable rows")
    return records, quality
