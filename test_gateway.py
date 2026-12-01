from concurrent.futures import ThreadPoolExecutor
from os import environ
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import app
from demo import request, run
from gateway import Gateway, RequestConflict


class RoutingTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.sqlite"
        self.service = Gateway(self.path)

    def test_demo_fallback_and_replay(self):
        report = run()
        self.assertEqual([step["request"]["model"] for step in report["steps"]],
                         ["quality", "economy", "economy", None])
        self.assertEqual([step["balance"]["charged"] for step in report["steps"]], [60,110,128,128])
        self.assertEqual(report["replayed"], {"before":128,"after":128})

    def test_empty_provider_returns_reserved_budget(self):
        result = self.service.submit("support","a",request(10,40,"all_unavailable"))
        self.assertEqual(result["status"],"provider_unavailable")
        self.assertEqual(self.service.ledger("support")["remaining"],180)

    def test_overlapping_reservations_cannot_overspend(self):
        demand=request(10, 30, capability="reason")
        with ThreadPoolExecutor(max_workers=2) as pool:
            admitted=list(pool.map(lambda key: self.service.admit("support",key,demand)[0], ("one","two")))
        self.assertEqual(sorted(row["status"] for row in admitted),["denied_budget","reserved"])
        self.assertEqual(self.service.ledger("support")["reserved"],140)
        with self.assertRaises(RequestConflict):
            good=next(row["id"] for row in admitted if row["status"]=="reserved")
            self.service.settle("support",good,[{"model":"quality","output_tokens":31}])

    def test_http_response_statuses_and_team_separation(self):
        with patch.dict(environ,{"GATEWAY_DB": str(self.path)}), TestClient(app) as client:
            payload = {"team":"support","request_id":"shared", **request(10,20)}
            self.assertEqual(client.post("/requests",json=payload).status_code,200)
            self.assertEqual(client.post("/requests",json={**payload,"input_tokens":15}).status_code,409)
            self.assertEqual(client.post("/requests",json={**payload,"team":"design"}).status_code,200)
            self.assertEqual(client.post("/requests",json={**payload,"request_id":"over","input_tokens":200}).status_code,429)
            self.assertEqual(client.get("/teams/design/ledger").json()["charged"],60)


if __name__ == "__main__":
    unittest.main(verbosity=2)
