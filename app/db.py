import json
import os
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from .config import DB_PATH
from .console_events import Category, emit as _emit_event
from .sqlite_runtime import prepare_sqlite_runtime

prepare_sqlite_runtime()
import sqlite3


def _utcnow_iso():
    return datetime.now(timezone.utc).isoformat()


def _sanitize_limit(limit, default=30, minimum=1, maximum=500):
    try:
        value = int(limit)
    except (TypeError, ValueError):
        value = int(default)
    value = max(minimum, value)
    value = min(maximum, value)
    return value


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()

        c.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            amount REAL NOT NULL,
            category TEXT,
            ts TEXT NOT NULL
        )
        """)

        c.execute("""
        CREATE TABLE IF NOT EXISTS budgets (
            category TEXT PRIMARY KEY,
            monthly_limit REAL NOT NULL
        )
        """)

        c.execute("""
        CREATE TABLE IF NOT EXISTS plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            kind TEXT NOT NULL,
            amount REAL NOT NULL,
            category TEXT,
            cadence TEXT NOT NULL,
            start_ts TEXT NOT NULL,
            end_ts TEXT,
            active INTEGER NOT NULL DEFAULT 1
        )
        """)

        c.execute("""
        CREATE TABLE IF NOT EXISTS goals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            target_amount REAL NOT NULL,
            current_amount REAL NOT NULL DEFAULT 0,
            target_date TEXT,
            created_ts TEXT NOT NULL
        )
        """)

        c.execute("""
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            source TEXT,
            raw_text TEXT,
            transcript TEXT,
            intent TEXT,
            slots TEXT,
            reply TEXT,
            success INTEGER,
            latency_ms REAL
        )
        """)

        c.execute("""
        CREATE INDEX IF NOT EXISTS idx_transactions_ts ON transactions(ts)
        """)
        c.execute("""
        CREATE INDEX IF NOT EXISTS idx_transactions_kind ON transactions(kind)
        """)
        c.execute("""
        CREATE INDEX IF NOT EXISTS idx_transactions_category ON transactions(category)
        """)
        c.execute("""
        CREATE INDEX IF NOT EXISTS idx_logs_ts ON logs(ts)
        """)
        c.execute("""
        CREATE INDEX IF NOT EXISTS idx_plans_active ON plans(active)
        """)
        c.execute("""
        CREATE INDEX IF NOT EXISTS idx_goals_name ON goals(name)
        """)
        conn.commit()


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.execute("PRAGMA busy_timeout = 8000")
    try:
        yield conn
    finally:
        conn.close()


def add_transaction(kind, amount, category, ts=None):
    ts = ts or _utcnow_iso()
    with get_conn() as conn:
        c = conn.cursor()
        c.execute(
            "INSERT INTO transactions(kind, amount, category, ts) VALUES (?, ?, ?, ?)",
            (kind, float(amount), category, ts),
        )
        conn.commit()
        new_id = c.lastrowid
    kind_label = "Receita" if kind == "income" else "Despesa"
    _emit_event(
        Category.BANCO,
        f"{kind_label} registrada: R${float(amount):.2f} em {category or 'geral'}",
        level="ok",
        payload={"id": new_id, "tipo": kind, "valor": float(amount), "categoria": category},
    )
    return new_id


def delete_transaction(tx_id: int):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        conn.commit()
        removed = c.rowcount
    if removed:
        _emit_event(
            Category.BANCO,
            f"Transação #{tx_id} removida",
            level="warning",
            payload={"id": tx_id},
        )
    return removed


def _month_range_utc():
    now = datetime.now(timezone.utc)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if now.month == 12:
        end = now.replace(year=now.year + 1, month=1, day=1,
                          hour=0, minute=0, second=0, microsecond=0)
    else:
        end = now.replace(month=now.month + 1, day=1,
                          hour=0, minute=0, second=0, microsecond=0)
    return start.isoformat(), end.isoformat()


def get_balance():
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT
                COALESCE(SUM(CASE WHEN kind='income' THEN amount ELSE 0 END),0)
                - COALESCE(SUM(CASE WHEN kind='expense' THEN amount ELSE 0 END),0)
            FROM transactions
        """)
        (balance,) = c.fetchone()
        return float(balance or 0.0)


def get_month_totals():
    start, end = _month_range_utc()
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT kind, COALESCE(SUM(amount),0)
            FROM transactions
            WHERE ts >= ? AND ts < ?
            GROUP BY kind
        """, (start, end))
        totals = {"income": 0.0, "expense": 0.0}
        for kind, total in c.fetchall():
            totals[kind] = float(total or 0.0)
        return totals


def get_total_by_category_month():
    start, end = _month_range_utc()
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT category, COALESCE(SUM(amount),0)
            FROM transactions
            WHERE kind='expense' AND ts >= ? AND ts < ?
            GROUP BY category
            ORDER BY SUM(amount) DESC
        """, (start, end))
        return [(cat or "uncategorized", float(total))
                for cat, total in c.fetchall()]


def _previous_month_range_utc():
    now = datetime.now(timezone.utc)
    first_this_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_prev = first_this_month - timedelta(seconds=1)
    start_prev = last_prev.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start_prev.isoformat(), first_this_month.isoformat()


def get_category_breakdown_month():
    """Return rich per-category stats for the current month plus prev-month totals.

    Each entry: {
        category, total, count, avg, max_amount, last_ts, prev_total
    }
    """
    start, end = _month_range_utc()
    prev_start, prev_end = _previous_month_range_utc()
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT
                COALESCE(category, 'uncategorized') AS cat,
                COALESCE(SUM(amount), 0) AS total,
                COUNT(*) AS cnt,
                COALESCE(AVG(amount), 0) AS avg_v,
                COALESCE(MAX(amount), 0) AS max_v,
                MAX(ts) AS last_ts
            FROM transactions
            WHERE kind='expense' AND ts >= ? AND ts < ?
            GROUP BY cat
            ORDER BY total DESC
        """, (start, end))
        rows = c.fetchall()

        c.execute("""
            SELECT
                COALESCE(category, 'uncategorized') AS cat,
                COALESCE(SUM(amount), 0) AS total
            FROM transactions
            WHERE kind='expense' AND ts >= ? AND ts < ?
            GROUP BY cat
        """, (prev_start, prev_end))
        prev_totals = {cat: float(total or 0.0) for cat, total in c.fetchall()}

    breakdown = []
    for cat, total, cnt, avg_v, max_v, last_ts in rows:
        breakdown.append({
            "category": cat,
            "total": float(total or 0.0),
            "count": int(cnt or 0),
            "avg": float(avg_v or 0.0),
            "max_amount": float(max_v or 0.0),
            "last_ts": last_ts,
            "prev_total": float(prev_totals.get(cat, 0.0)),
        })
    return breakdown


def get_recent_transactions(limit=10):
    limit = _sanitize_limit(limit, default=10)
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT id, ts, kind, amount, category
            FROM transactions
            ORDER BY ts DESC, id DESC
            LIMIT ?
        """, (limit,))
        rows = c.fetchall()
        return [
            {
                "id": r[0],
                "ts": r[1],
                "kind": r[2],
                "amount": float(r[3]),
                "category": r[4] or ""
            }
            for r in rows
        ]


def get_recent_expenses(limit=10):
    limit = _sanitize_limit(limit, default=10)
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT id, ts, kind, amount, category
            FROM transactions
            WHERE kind = 'expense'
            ORDER BY ts DESC, id DESC
            LIMIT ?
        """, (limit,))
        rows = c.fetchall()
        return [
            {
                "id": r[0],
                "ts": r[1],
                "kind": r[2],
                "amount": float(r[3]),
                "category": r[4] or "",
            }
            for r in rows
        ]


def get_recent_expenses_by_category(category, limit=10, month_only=False):
    limit = _sanitize_limit(limit, default=10)
    params = [category]
    query = """
        SELECT id, ts, kind, amount, category
        FROM transactions
        WHERE kind = 'expense' AND category = ?
    """
    if month_only:
        start, end = _month_range_utc()
        query += " AND ts >= ? AND ts < ?"
        params.extend([start, end])
    query += " ORDER BY ts DESC, id DESC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        c = conn.cursor()
        c.execute(query, tuple(params))
        rows = c.fetchall()
        return [
            {
                "id": r[0],
                "ts": r[1],
                "kind": r[2],
                "amount": float(r[3]),
                "category": r[4] or "",
            }
            for r in rows
        ]


def get_transaction_by_id(tx_id: int):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT id, ts, kind, amount, category
            FROM transactions
            WHERE id = ?
        """, (tx_id,))
        row = c.fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "ts": row[1],
            "kind": row[2],
            "amount": float(row[3]),
            "category": row[4] or "",
        }


def set_budget(category, monthly_limit):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT INTO budgets(category, monthly_limit)
            VALUES (?, ?)
            ON CONFLICT(category) DO UPDATE SET monthly_limit=excluded.monthly_limit
        """, (category, float(monthly_limit)))
        conn.commit()
    _emit_event(
        Category.BANCO,
        f"Orçamento definido: R${float(monthly_limit):.2f}/mês em {category}",
        level="ok",
        payload={"categoria": category, "limite_mensal": float(monthly_limit)},
    )


def get_budgets():
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("SELECT category, monthly_limit FROM budgets")
        return {row[0]: float(row[1]) for row in c.fetchall()}


def add_plan(kind, amount, category, cadence, name=None, start_ts=None, end_ts=None, active=True):
    start_ts = start_ts or _utcnow_iso()
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT INTO plans(name, kind, amount, category, cadence, start_ts, end_ts, active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            name, kind, float(amount), category, cadence,
            start_ts, end_ts, int(bool(active))
        ))
        conn.commit()
        plan_id = c.lastrowid
    label = "Receita planejada" if kind == "income" else "Despesa planejada"
    _emit_event(
        Category.BANCO,
        f"{label} criada ({cadence}): R${float(amount):.2f} em {category or 'geral'}",
        level="ok",
        payload={
            "id": plan_id,
            "tipo": kind,
            "valor": float(amount),
            "categoria": category,
            "cadencia": cadence,
            "nome": name,
        },
    )
    return plan_id


def get_plans(active_only=True):
    with get_conn() as conn:
        c = conn.cursor()
        query = """
            SELECT id, name, kind, amount, category, cadence, start_ts, end_ts, active
            FROM plans
        """
        params = ()
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY id DESC"
        c.execute(query, params)
        rows = c.fetchall()
        return [
            {
                "id": row[0],
                "name": row[1] or "",
                "kind": row[2],
                "amount": float(row[3]),
                "category": row[4] or "",
                "cadence": row[5],
                "start_ts": row[6],
                "end_ts": row[7],
                "active": bool(row[8]),
            }
            for row in rows
        ]


def set_plan_active(plan_id: int, active: bool):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("UPDATE plans SET active = ? WHERE id = ?", (int(bool(active)), plan_id))
        conn.commit()
        return c.rowcount


def add_goal(name, target_amount, target_date=None, current_amount=0.0):
    normalized_name = re.sub(r"\s+", " ", str(name or "")).strip() or "Meta financeira"
    created_ts = _utcnow_iso()
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT INTO goals(name, target_amount, current_amount, target_date, created_ts)
            VALUES (?, ?, ?, ?, ?)
        """, (normalized_name, float(target_amount), float(current_amount), target_date, created_ts))
        conn.commit()
        new_id = c.lastrowid
    _emit_event(
        Category.BANCO,
        f"Meta criada: \"{normalized_name}\" — alvo R${float(target_amount):.2f}",
        level="ok",
        payload={
            "id": new_id,
            "alvo": float(target_amount),
            "data_alvo": target_date,
        },
    )
    return new_id


def get_goals():
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT id, name, target_amount, current_amount, target_date, created_ts
            FROM goals
            ORDER BY created_ts DESC
        """)
        rows = c.fetchall()
        return [
            {
                "id": row[0],
                "name": row[1],
                "target_amount": float(row[2]),
                "current_amount": float(row[3]),
                "target_date": row[4],
                "created_ts": row[5],
            }
            for row in rows
        ]


def get_goal_by_id(goal_id: int):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT id, name, target_amount, current_amount, target_date, created_ts
            FROM goals
            WHERE id = ?
        """, (goal_id,))
        row = c.fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "name": row[1],
            "target_amount": float(row[2]),
            "current_amount": float(row[3]),
            "target_date": row[4],
            "created_ts": row[5],
        }


def get_goal_by_name(name: str):
    if not name:
        return None
    normalized_name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not normalized_name:
        return None
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT id, name, target_amount, current_amount, target_date, created_ts
            FROM goals
            WHERE lower(trim(name)) = lower(trim(?))
            ORDER BY created_ts DESC
            LIMIT 1
        """, (normalized_name,))
        row = c.fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "name": row[1],
            "target_amount": float(row[2]),
            "current_amount": float(row[3]),
            "target_date": row[4],
            "created_ts": row[5],
        }


def delete_goal(goal_id: int):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("DELETE FROM goals WHERE id = ?", (int(goal_id),))
        conn.commit()
        removed = c.rowcount
    if removed:
        _emit_event(
            Category.BANCO,
            f"Meta #{goal_id} removida",
            level="warning",
            payload={"id": int(goal_id)},
        )
    return removed


def add_goal_contribution(goal_id: int, amount: float):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            UPDATE goals
            SET current_amount = current_amount + ?
            WHERE id = ?
        """, (float(amount), goal_id))
        conn.commit()
        updated = c.rowcount
    _emit_event(
        Category.BANCO,
        f"Aporte de R${float(amount):.2f} na meta #{goal_id}",
        level="ok",
        payload={"meta_id": int(goal_id), "valor": float(amount)},
    )
    return updated


def all_rows():
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT ts, kind, amount, category
            FROM transactions
            ORDER BY ts ASC
        """)
        return c.fetchall()


def add_log(source, raw_text, transcript, intent, slots, reply, success, latency_ms):
    ts = _utcnow_iso()
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT INTO logs(ts, source, raw_text, transcript, intent, slots, reply, success, latency_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            ts, source, raw_text, transcript, intent,
            slots, reply, int(bool(success)),
            float(latency_ms) if latency_ms is not None else None
        ))
        conn.commit()


def get_recent_logs(limit=30):
    limit = _sanitize_limit(limit, default=30)
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT id, ts, source, raw_text, transcript, intent, slots, reply, success, latency_ms
            FROM logs
            ORDER BY id DESC
            LIMIT ?
        """, (limit,))
        rows = c.fetchall()
        out = []
        for r in rows:
            try:
                slots_data = json.loads(r[6]) if r[6] else {}
            except json.JSONDecodeError:
                slots_data = {}
            out.append({
                "id": r[0],
                "ts": r[1],
                "source": r[2],
                "raw_text": r[3],
                "transcript": r[4],
                "intent": r[5],
                "slots": slots_data,
                "reply": r[7],
                "success": bool(r[8]),
                "latency_ms": r[9],
            })
        return out


def get_log_by_id(log_id: int):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT id, ts, source, raw_text, transcript, intent, slots, reply, success, latency_ms
            FROM logs
            WHERE id = ?
        """, (log_id,))
        row = c.fetchone()
        if not row:
            return None
        try:
            slots_data = json.loads(row[6]) if row[6] else {}
        except json.JSONDecodeError:
            slots_data = {}
        return {
            "id": row[0],
            "ts": row[1],
            "source": row[2],
            "raw_text": row[3],
            "transcript": row[4],
            "intent": row[5],
            "slots": slots_data,
            "reply": row[7],
            "success": bool(row[8]),
            "latency_ms": row[9],
        }


def export_transactions():
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT id, ts, kind, amount, category
            FROM transactions
            ORDER BY ts ASC
        """)
        rows = c.fetchall()
        return [
            {
                "id": row[0],
                "ts": row[1],
                "kind": row[2],
                "amount": float(row[3]),
                "category": row[4] or "",
            }
            for row in rows
        ]


def export_logs():
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT id, ts, source, raw_text, transcript, intent, slots, reply, success, latency_ms
            FROM logs
            ORDER BY id ASC
        """)
        rows = c.fetchall()
        export_rows = []
        for row in rows:
            export_rows.append({
                "id": row[0],
                "ts": row[1],
                "source": row[2],
                "raw_text": row[3],
                "transcript": row[4],
                "intent": row[5],
                "slots": row[6],
                "reply": row[7],
                "success": bool(row[8]),
                "latency_ms": row[9],
            })
        return export_rows


def purge_logs_older_than(days: int):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("DELETE FROM logs WHERE ts < ?", (cutoff,))
        deleted = c.rowcount
        conn.commit()
        return deleted
