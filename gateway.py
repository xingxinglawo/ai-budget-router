"""Budget reservation and settlement for an offline model-routing demo."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

MODELS = {
    "quality": {"input": 2, "output": 4, "capabilities": {"chat", "reason"}},
    "economy": {"input": 1, "output": 2, "capabilities": {"chat"}},
}
TEAM_BUDGETS = {"support": 180, "design": 230}


class RequestConflict(ValueError):
    pass


def cost(model, input_tokens, output_tokens):
    rates = MODELS[model]
    return rates["input"] * input_tokens + rates["output"] * output_tokens


def simulate(model, demand):
    scenario = demand["scenario"]
    if scenario == "all_unavailable" or (scenario == "primary_unavailable" and model == "quality"):
        return None
    return max(1, demand["max_output_tokens"] // 2)


class Gateway:
    def __init__(self, path):
        self.path = Path(path)
        with closing(self.connect()) as conn, conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS request (
                    team TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL,
                    reserved INTEGER NOT NULL CHECK (reserved >= 0),
                    charged INTEGER NOT NULL CHECK (charged >= 0), result TEXT NOT NULL,
                    PRIMARY KEY (team,id)
                )
                """)

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=6, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def totals(self, conn, team):
        row = conn.execute("SELECT COALESCE(SUM(reserved),0), COALESCE(SUM(charged),0) FROM request WHERE team=?",
                           (team,)).fetchone()
        reserved, charged = row
        return {"limit": TEAM_BUDGETS[team], "reserved": reserved, "charged": charged,
                "remaining": TEAM_BUDGETS[team] - reserved - charged}

    def ledger(self, team):
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN")
            totals = self.totals(conn, team)
            rows = [json.loads(row[0]) for row in conn.execute(
                "SELECT result FROM request WHERE team=? ORDER BY rowid", (team,))]
        return {"team": team, **totals, "requests": rows}

    def admit(self, team, key, demand):
        payload = json.dumps(demand, sort_keys=True, separators=(",", ":"))
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            previous = conn.execute("SELECT payload,result FROM request WHERE team=? AND id=?", (team, key)).fetchone()
            if previous:
                if previous["payload"] != payload:
                    raise RequestConflict("Request ID already has different parameters")
                return json.loads(previous["result"]), False

            remaining = self.totals(conn, team)["remaining"]
            estimates = {model: cost(model, demand["input_tokens"], demand["max_output_tokens"])
                         for model, rules in MODELS.items() if demand["capability"] in rules["capabilities"]}
            eligible = [name for name, estimate in estimates.items() if estimate <= remaining]
            held = max((estimates[name] for name in eligible), default=0)
            row = {"id": key, "status": "reserved" if eligible else "denied_budget",
                   "estimated_by_model": estimates, "eligible": eligible, "held_at_admission": held,
                   "charged": 0, "model": None, "attempts": []}
            conn.execute("INSERT INTO request VALUES (?,?,?,?,?,?)", (team, key, payload, held, 0, json.dumps(row)))
            return row, bool(eligible)

    def settle(self, team, key, attempts):
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT payload,reserved,result FROM request WHERE team=? AND id=?",
                               (team, key)).fetchone()
            if row is None:
                raise RequestConflict("Reservation not found")
            settled = json.loads(row["result"])
            if settled["status"] != "reserved":
                return settled
            demand = json.loads(row["payload"])
            # This simulator charges only successful attempts. Failed attempts supply no output count.
            if not attempts or [item["model"] for item in attempts] != settled["eligible"][:len(attempts)]:
                raise RequestConflict("Attempts do not match the admitted route")
            winning = [i for i, item in enumerate(attempts) if item["output_tokens"] is not None]
            if winning and winning != [len(attempts) - 1]:
                raise RequestConflict("Only a single terminal model may return output")
            if not winning and len(attempts) != len(settled["eligible"]):
                raise RequestConflict("All eligible fallbacks must finish before closing a failed request")
            selected = attempts[-1] if winning else None
            paid = 0
            if selected:
                count = selected["output_tokens"]
                if type(count) is not int or not 0 <= count <= demand["max_output_tokens"]:
                    raise RequestConflict("Provider usage exceeds the output allowance")
                paid = cost(selected["model"], demand["input_tokens"], count)
                if paid > row["reserved"]:
                    raise RequestConflict("Cost exceeds the reservation")
            settled.update(status="completed" if selected else "provider_unavailable",
                           model=selected["model"] if selected else None,
                           output_tokens=selected["output_tokens"] if selected else None,
                           charged=paid, attempts=attempts)
            conn.execute("UPDATE request SET reserved=0, charged=?, result=? WHERE team=? AND id=?",
                         (paid, json.dumps(settled), team, key))
            return settled

    def submit(self, team, key, demand):
        row, fresh = self.admit(team, key, demand)
        if not fresh:
            return row
        attempts = []
        for model in row["eligible"]:
            actual = simulate(model, demand)
            attempts.append({"model": model, "output_tokens": actual})
            if actual is not None:
                break
        return self.settle(team, key, attempts)
