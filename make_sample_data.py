"""Writes synthetic sample logs to data/. Delete them before using real logs."""
import json, random
from datetime import datetime, timedelta, timezone
random.seed(7)
end = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
# name: (requests per day, failure share in last hour, latency multiplier in last hour)
specs = {"payroll": (960, .12, 1), "e-signature": (720, .005, 4), "directory-sync": (720, .03, 1),
         "ats": (10, 0, 1), "notifications": (1200, .005, 1)}
for name, (per_day, fail, slow) in specs.items():
    with open(f"data/{name}.jsonl", "w") as f:
        for i in range(per_day * 7):
            age = timedelta(days=i / per_day)
            recent = age < timedelta(hours=1)
            x, p = random.random(), fail if recent else .005
            status = random.choice([500, 503, 504]) if x < p else 429 if x < p + .005 else 422 if x < p + .03 else 200
            f.write(json.dumps({"timestamp": (end - age).isoformat(), "integration": name, "status_code": status,
                "latency_ms": round(random.uniform(100, 700) * (slow if recent else 1)),
                "endpoint": f"/{name}/" + random.choice(["sync", "create", "status", "webhook"])}) + "\n")
