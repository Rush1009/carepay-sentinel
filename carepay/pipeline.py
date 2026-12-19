"""Replay-safe claims-to-cash pipeline using synthetic data only."""
from __future__ import annotations

import hashlib
import json
import random
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "carepay.db"
BRONZE_PATH = ROOT / "data" / "bronze" / "events.jsonl"


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init_db(db: sqlite3.Connection) -> None:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS claim_events(
      event_id TEXT PRIMARY KEY, claim_ref TEXT NOT NULL, provider_ref TEXT NOT NULL,
      payer_ref TEXT NOT NULL, service_date TEXT NOT NULL, billed_cents INTEGER NOT NULL,
      allowed_cents INTEGER NOT NULL, paid_cents INTEGER NOT NULL, status TEXT NOT NULL,
      source TEXT NOT NULL, ingested_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS settlement_events(
      event_id TEXT PRIMARY KEY, settlement_ref TEXT NOT NULL, claim_ref TEXT NOT NULL,
      bank_ref TEXT NOT NULL, amount_cents INTEGER NOT NULL, settled_at TEXT NOT NULL,
      direction TEXT NOT NULL, ingested_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS quarantine(
      event_id TEXT PRIMARY KEY, event_type TEXT NOT NULL, reason TEXT NOT NULL,
      payload TEXT NOT NULL, quarantined_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS reconciliation(
      claim_ref TEXT PRIMARY KEY, payer_paid_cents INTEGER NOT NULL,
      bank_settled_cents INTEGER NOT NULL, delta_cents INTEGER NOT NULL,
      settlement_count INTEGER NOT NULL, result TEXT NOT NULL, refreshed_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS run_ledger(
      run_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT NOT NULL,
      input_count INTEGER NOT NULL, accepted_count INTEGER NOT NULL,
      quarantined_count INTEGER NOT NULL, duplicate_count INTEGER NOT NULL,
      reconciled_count INTEGER NOT NULL, status TEXT NOT NULL);
    """)
    db.commit()


def _ref(namespace: str, value: str) -> str:
    """Stable demo token; production must use a managed keyed tokenization service."""
    return namespace + "_" + hashlib.sha256(("carepay-demo-salt:" + value).encode()).hexdigest()[:12]


def generate_events(seed: int = 41, days: int = 21, claims: int = 180) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    now = datetime.now(timezone.utc)
    events: list[dict[str, Any]] = []
    statuses = ["PAID", "PARTIAL", "DENIED"]
    for i in range(claims):
        claim = f"CLM-{i + 10001:06d}"
        billed = rng.randint(7_500, 185_000)
        status = rng.choices(statuses, weights=[78, 16, 6], k=1)[0]
        allowed = int(billed * rng.uniform(.55, .96))
        paid = allowed if status == "PAID" else (rng.randint(0, allowed) if status == "PARTIAL" else 0)
        service_day = (now.date() - timedelta(days=rng.randint(0, days - 1))).isoformat()
        claim_event = {"event_id": f"claim-{i:05d}", "event_type": "claim",
          "claim_ref": claim, "provider_ref": _ref("prv", f"provider-{rng.randint(1, 16)}"),
          "payer_ref": _ref("pay", f"payer-{rng.randint(1, 8)}"), "service_date": service_day,
          "billed_cents": billed, "allowed_cents": allowed, "paid_cents": paid,
          "status": status, "source": "synthetic_claims"}
        events.append(claim_event)
        if paid and rng.random() > .035:
            settled = paid if rng.random() > .065 else max(0, paid - rng.randint(500, 5_000))
            events.append({"event_id": f"settle-{i:05d}", "event_type": "settlement",
              "settlement_ref": f"STL-{i + 80001:06d}", "claim_ref": claim,
              "bank_ref": _ref("bnk", f"account-{rng.randint(1, 4)}"),
              "amount_cents": settled, "settled_at": (now - timedelta(days=rng.randint(0, days - 1))).isoformat(),
              "direction": "CREDIT"})
    # Deliberate training examples: one malformed, one orphan transfer and one duplicate.
    events.append({"event_id": "bad-0001", "event_type": "claim", "claim_ref": "CLM-BAD",
      "provider_ref": "prv_demo", "payer_ref": "pay_demo", "service_date": "not-a-date",
      "billed_cents": -900, "allowed_cents": -900, "paid_cents": -900,
      "status": "PAID", "source": "synthetic_claims"})
    events.append({"event_id": "orphan-0001", "event_type": "settlement",
      "settlement_ref": "STL-ORPHAN", "claim_ref": "CLM-ORPHAN", "bank_ref": "bnk_demo",
      "amount_cents": 42000, "settled_at": now.isoformat(), "direction": "CREDIT"})
    events.append(dict(events[0]))
    return events


def _validate(e: dict[str, Any]) -> str | None:
    if not e.get("event_id"):
        return "missing event_id"
    if e.get("event_type") == "claim":
        for key in ("claim_ref", "provider_ref", "payer_ref", "service_date", "status"):
            if not e.get(key): return f"missing {key}"
        if e.get("status") not in {"PAID", "PARTIAL", "DENIED"}: return "invalid claim status"
        try: date.fromisoformat(e["service_date"])
        except (ValueError, TypeError): return "invalid service_date"
        billed, allowed, paid = (e.get(k) for k in ("billed_cents", "allowed_cents", "paid_cents"))
        if not all(isinstance(v, int) for v in (billed, allowed, paid)): return "amounts must be integer cents"
        if billed <= 0 or allowed < 0 or paid < 0 or paid > allowed or allowed > billed: return "claim amount bounds violated"
        return None
    if e.get("event_type") == "settlement":
        if not all(e.get(k) for k in ("settlement_ref", "claim_ref", "bank_ref", "settled_at")): return "missing settlement field"
        if not isinstance(e.get("amount_cents"), int) or e["amount_cents"] <= 0: return "settlement amount must be positive integer cents"
        if e.get("direction") != "CREDIT": return "unexpected bank transaction direction"
        return None
    return "unknown event_type"


def run_pipeline(events: list[dict[str, Any]] | None = None, db_path: Path = DB_PATH,
                 bronze_path: Path = BRONZE_PATH) -> dict[str, int | str]:
    events = generate_events() if events is None else events
    started = datetime.now(timezone.utc).isoformat()
    run_id = secrets.token_hex(8)
    bronze_path.parent.mkdir(parents=True, exist_ok=True)
    with bronze_path.open("a", encoding="utf-8") as f:
        for event in events: f.write(json.dumps(event, sort_keys=True) + "\n")
    db = connect(db_path)
    try:
        init_db(db)
        accepted = quarantined = duplicates = 0
        for e in events:
            reason = _validate(e)
            if reason:
                db.execute("INSERT OR IGNORE INTO quarantine VALUES(?,?,?,?,?)",
                  (str(e.get("event_id", "unknown")), e.get("event_type", "unknown"), reason,
                   json.dumps(e, sort_keys=True), datetime.now(timezone.utc).isoformat()))
                quarantined += 1
                continue
            if e["event_type"] == "claim":
                cur = db.execute("""INSERT OR IGNORE INTO claim_events VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                  (e["event_id"], e["claim_ref"], e["provider_ref"], e["payer_ref"], e["service_date"],
                   e["billed_cents"], e["allowed_cents"], e["paid_cents"], e["status"], e["source"], started))
            else:
                cur = db.execute("""INSERT OR IGNORE INTO settlement_events VALUES(?,?,?,?,?,?,?,?)""",
                  (e["event_id"], e["settlement_ref"], e["claim_ref"], e["bank_ref"], e["amount_cents"],
                   e["settled_at"], e["direction"], started))
            accepted += cur.rowcount
            duplicates += 1 - cur.rowcount
        # Gold layer: compare payer-adjudicated payment with all bank credits for each claim.
        db.execute("""INSERT INTO reconciliation
          SELECT c.claim_ref, c.paid_cents, COALESCE(SUM(s.amount_cents),0),
          c.paid_cents-COALESCE(SUM(s.amount_cents),0), COUNT(s.event_id),
          CASE WHEN COUNT(s.event_id)=0 AND c.paid_cents>0 THEN 'MISSING_SETTLEMENT'
               WHEN c.paid_cents-COALESCE(SUM(s.amount_cents),0)=0 THEN 'MATCHED'
               WHEN c.paid_cents>COALESCE(SUM(s.amount_cents),0) THEN 'UNDER_SETTLED'
               ELSE 'OVER_SETTLED' END, ?
          FROM claim_events c LEFT JOIN settlement_events s ON c.claim_ref=s.claim_ref
          GROUP BY c.claim_ref
          ON CONFLICT(claim_ref) DO UPDATE SET payer_paid_cents=excluded.payer_paid_cents,
          bank_settled_cents=excluded.bank_settled_cents, delta_cents=excluded.delta_cents,
          settlement_count=excluded.settlement_count, result=excluded.result, refreshed_at=excluded.refreshed_at""",
          (datetime.now(timezone.utc).isoformat(),))
        reconciled = db.execute("SELECT COUNT(*) FROM reconciliation").fetchone()[0]
        db.execute("INSERT INTO run_ledger VALUES(?,?,?,?,?,?,?,?,?)",
          (run_id, started, datetime.now(timezone.utc).isoformat(), len(events), accepted,
           quarantined, duplicates, reconciled, "SUCCESS"))
        db.commit()
        return {"run_id": run_id, "input": len(events), "accepted": accepted,
          "quarantined": quarantined, "duplicates": duplicates, "reconciled": reconciled}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    print(json.dumps(run_pipeline(), indent=2))
