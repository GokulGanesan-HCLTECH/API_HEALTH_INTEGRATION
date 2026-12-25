import unittest
from datetime import datetime, timezone
from app.engine import evaluate, classify

def rows(n, bad=0, status=500, latency=100):
    return [{"ts": datetime.now(timezone.utc), "status": status if i < bad else 200, "error": "",
             "latency": latency} for i in range(n)]

class Thresholds(unittest.TestCase):
    def test_boundaries(self):
        for n, bad, want in [(19, 19, "LOW_TRAFFIC"), (20, 2, "CRITICAL"), (100, 5, "DEGRADED"),
                             (100, 2, "DEGRADED"), (100, 1, "HEALTHY")]:
            self.assertEqual(evaluate(rows(n, bad), 100)["status"], want, (n, bad))
    def test_4xx_and_429_do_not_change_status(self):
        for code in (400, 429):
            self.assertEqual(evaluate(rows(20, 20, code), 100)["status"], "HEALTHY")
    def test_latency(self):
        self.assertEqual(evaluate(rows(20, latency=201), 100)["performance"], "DEGRADED")
        self.assertEqual(evaluate(rows(20, latency=3000), 2000)["performance"], "HEALTHY")
    def test_504_is_timeout(self):
        self.assertEqual(classify(rows(1, 1, 504)[0]), "timeout")

if __name__ == "__main__":
    unittest.main()
