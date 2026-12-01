"""Replay the budget demo in a temporary database and print JSON evidence."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from gateway import Gateway

SCENARIOS = [
    ("first", 10, 20, "normal"),
    ("budget-route", 20, 30, "normal"),
    ("fallback", 10, 8, "primary_unavailable"),
    ("over-budget", 100, 100, "normal"),
]


def request(input_tokens, max_output_tokens, scenario="normal", capability="chat"):
    return {"input_tokens": input_tokens, "max_output_tokens": max_output_tokens,
            "scenario": scenario, "capability": capability}


def run():
    with TemporaryDirectory() as temp:
        service = Gateway(Path(temp) / "demo.sqlite")
        steps = []
        for key, input_count, max_output, scenario in SCENARIOS:
            result = service.submit("support", key, request(input_count, max_output, scenario))
            counts = service.ledger("support")
            steps.append({"request": result, "balance": {k: counts[k] for k in ("charged","remaining","reserved")}})
        before = service.ledger("support")["charged"]
        service.submit("support", "first", request(10, 20))
        return {"steps": steps, "replayed": {"before": before, "after": service.ledger("support")["charged"]}}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
