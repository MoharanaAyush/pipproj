import json
import os
from datetime import datetime
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_validator
from typing import List, Optional

# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(title="Small Enterprise Risk Analyzer", version="2.0.0")

# ── CORS (must be right here, before any routes) ──────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Database path ─────────────────────────────────────────────────────────────

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")

# ── Models ────────────────────────────────────────────────────────────────────

class FinancialEntry(BaseModel):
    month: str
    revenue: float
    expenses: float
    debt: float
    cash_on_hand: float

    @field_validator("revenue", "expenses", "debt", "cash_on_hand")
    @classmethod
    def must_be_non_negative(cls, v, info):
        if v < 0:
            raise ValueError(f"{info.field_name} must be non-negative")
        return round(v, 2)

    @field_validator("month")
    @classmethod
    def validate_month_format(cls, v):
        try:
            datetime.strptime(v, "%Y-%m")
        except ValueError:
            raise ValueError("month must be in YYYY-MM format (e.g. 2025-03)")
        return v

# ── Risk Engine ───────────────────────────────────────────────────────────────

def calculate_risk_metrics(data: FinancialEntry) -> dict:
    profit    = data.revenue - data.expenses
    burn_rate = -profit

    runway          = round(data.cash_on_hand / burn_rate, 1) if burn_rate > 0 else None
    debt_to_revenue = round(data.debt / data.revenue, 2)      if data.revenue > 0 else None
    profit_margin   = round((profit / data.revenue) * 100, 1) if data.revenue > 0 else None

    alerts = []
    score  = 0

    if runway is not None:
        if runway < 3:
            score += 3
            alerts.append(f"Cash runway critically low at {runway} months.")
        elif runway < 6:
            score += 1
            alerts.append(f"Cash runway is {runway} months — approaching warning territory.")

    if debt_to_revenue is not None:
        if debt_to_revenue > 3:
            score += 2
            alerts.append(f"Debt is {debt_to_revenue}x monthly revenue — dangerously high.")
        elif debt_to_revenue > 2:
            score += 1
            alerts.append(f"Debt is {debt_to_revenue}x monthly revenue — elevated risk.")

    if profit_margin is not None and profit_margin < -20:
        score += 1
        alerts.append(f"Profit margin is {profit_margin}% — significant losses.")

    status = "Critical" if score >= 3 else "Warning" if score >= 1 else "Stable"

    return {
        "profit":           round(profit, 2),
        "burn_rate":        round(burn_rate, 2),
        "runway_months":    runway,
        "debt_to_revenue":  debt_to_revenue,
        "profit_margin_pct":profit_margin,
        "status":           status,
        "risk_score":       score,
        "alerts":           alerts,
    }

# ── Persistence ───────────────────────────────────────────────────────────────

def load_db() -> List[dict]:
    if not os.path.exists(DB_PATH):
        return []
    with open(DB_PATH, "r") as f:
        return json.load(f)

def save_db(data: List[dict]) -> None:
    with open(DB_PATH, "w") as f:
        json.dump(data, f, indent=2)

def next_id(db: List[dict]) -> int:
    return max((r["id"] for r in db), default=0) + 1

# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/")
async def root():
    return {"message": "ERA API is running!", "version": "2.0.0"}


@app.post("/submit", status_code=201)
async def submit_data(entry: FinancialEntry):
    db = load_db()
    if any(r["month"] == entry.month for r in db):
        raise HTTPException(status_code=409, detail=f"A record for {entry.month} already exists.")
    analysis = calculate_risk_metrics(entry)
    record = {
        "id":         next_id(db),
        "created_at": datetime.utcnow().isoformat() + "Z",
        **entry.model_dump(),
        "analysis":   analysis,
    }
    db.append(record)
    save_db(db)
    return {"message": "Record saved", "record": record}


@app.get("/history")
async def get_history(limit: Optional[int] = None):
    db = load_db()
    records = sorted(db, key=lambda r: r["month"], reverse=True)
    return records[:limit] if limit else records


@app.get("/record/{record_id}")
async def get_record(record_id: int):
    db = load_db()
    record = next((r for r in db if r["id"] == record_id), None)
    if not record:
        raise HTTPException(status_code=404, detail=f"Record {record_id} not found.")
    return record


@app.put("/record/{record_id}")
async def update_record(record_id: int, entry: FinancialEntry):
    db = load_db()
    idx = next((i for i, r in enumerate(db) if r["id"] == record_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail=f"Record {record_id} not found.")
    analysis = calculate_risk_metrics(entry)
    db[idx] = {
        **db[idx],
        **entry.model_dump(),
        "analysis":   analysis,
        "updated_at": datetime.utcnow().isoformat() + "Z",
    }
    save_db(db)
    return {"message": "Record updated", "record": db[idx]}


@app.delete("/record/{record_id}")
async def delete_record(record_id: int):
    db = load_db()
    new_db = [r for r in db if r["id"] != record_id]
    if len(new_db) == len(db):
        raise HTTPException(status_code=404, detail=f"Record {record_id} not found.")
    save_db(new_db)
    return {"message": f"Record {record_id} deleted."}


@app.get("/alerts")
async def get_alerts():
    db = load_db()
    if not db:
        return {"month": None, "status": "No Data", "alerts": ["No financial data submitted yet."]}
    latest = sorted(db, key=lambda r: r["month"])[-1]
    return {
        "month":   latest["month"],
        "status":  latest["analysis"]["status"],
        "alerts":  latest["analysis"]["alerts"] or ["No immediate risks detected."],
    }


@app.get("/summary")
async def get_summary():
    db = load_db()
    if not db:
        return {"status": "No Data", "record_count": 0, "total_records": 0,
                "critical_months": 0, "warning_months": 0,
                "last_6_avg_revenue": 0, "last_6_avg_expenses": 0,
                "last_6_avg_profit": 0, "latest_analysis": None}
    records  = sorted(db, key=lambda r: r["month"])
    latest   = records[-1]
    last_6   = records[-6:]
    avg_rev  = round(sum(r["revenue"]  for r in last_6) / len(last_6), 2)
    avg_exp  = round(sum(r["expenses"] for r in last_6) / len(last_6), 2)
    return {
        "current_status":      latest["analysis"]["status"],
        "latest_month":        latest["month"],
        "total_records":       len(records),
        "critical_months":     sum(1 for r in records if r["analysis"]["status"] == "Critical"),
        "warning_months":      sum(1 for r in records if r["analysis"]["status"] == "Warning"),
        "last_6_avg_revenue":  avg_rev,
        "last_6_avg_expenses": avg_exp,
        "last_6_avg_profit":   round(avg_rev - avg_exp, 2),
        "latest_analysis":     latest["analysis"],
    }


@app.get("/status")
async def get_quick_status():
    db = load_db()
    if not db:
        return {"status": "No Data", "month": None}
    latest = sorted(db, key=lambda r: r["month"])[-1]
    return {"status": latest["analysis"]["status"], "month": latest["month"]}


@app.delete("/reset")
async def reset_database():
    save_db([])
    return {"message": "Database cleared."}