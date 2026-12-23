"""SQLite persistence and short-TTL cache for Fin Studio MCP."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class FinStorage:
    """Persistent SQLite store for portfolios, cashflows, plans, notes, and API cache."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cache_entries (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    expires_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS watchlist (
                    symbol TEXT PRIMARY KEY,
                    notes TEXT NOT NULL DEFAULT '',
                    target_buy REAL,
                    target_sell REAL,
                    added_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS holdings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_name TEXT NOT NULL DEFAULT 'Main',
                    symbol TEXT NOT NULL,
                    asset_class TEXT NOT NULL DEFAULT 'equity',
                    shares REAL NOT NULL,
                    avg_cost REAL NOT NULL DEFAULT 0.0,
                    target_weight REAL,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    updated_at TEXT NOT NULL,
                    UNIQUE(account_name, symbol)
                );

                CREATE TABLE IF NOT EXISTS cashflow_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('income', 'expense', 'debt', 'contribution')),
                    monthly_amount REAL NOT NULL,
                    annual_growth_rate REAL NOT NULL DEFAULT 0.0,
                    interest_rate REAL NOT NULL DEFAULT 0.0,
                    notes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    UNIQUE(name, kind)
                );

                CREATE TABLE IF NOT EXISTS financial_plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    goal_type TEXT NOT NULL DEFAULT 'wealth',
                    current_savings REAL NOT NULL DEFAULT 0.0,
                    monthly_contribution REAL NOT NULL DEFAULT 0.0,
                    target_amount REAL NOT NULL,
                    horizon_years INTEGER NOT NULL,
                    expected_return REAL NOT NULL DEFAULT 0.08,
                    volatility REAL NOT NULL DEFAULT 0.15,
                    inflation_rate REAL NOT NULL DEFAULT 0.025,
                    target_success_prob REAL NOT NULL DEFAULT 0.75,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS research_notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    title TEXT NOT NULL,
                    thesis TEXT NOT NULL,
                    stance TEXT NOT NULL DEFAULT 'watch',
                    valuation_low REAL,
                    valuation_high REAL,
                    created_at TEXT NOT NULL
                );
                """
            )

    # --- Cache ---

    def cache_get(self, cache_key: str) -> Any | None:
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, expires_at FROM cache_entries WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
            if row is None:
                return None
            if float(row["expires_at"]) <= now:
                conn.execute("DELETE FROM cache_entries WHERE cache_key = ?", (cache_key,))
                return None
            return json.loads(row["payload_json"])

    def cache_set(self, cache_key: str, payload: Any, ttl_seconds: int) -> None:
        expires_at = time.time() + max(1, ttl_seconds)
        serialized = json.dumps(payload)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO cache_entries (cache_key, payload_json, expires_at)
                VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    expires_at = excluded.expires_at
                """,
                (cache_key, serialized, expires_at),
            )

    # --- Watchlist ---

    def upsert_watchlist(
        self,
        symbol: str,
        notes: str = "",
        target_buy: float | None = None,
        target_sell: float | None = None,
    ) -> dict[str, Any]:
        clean = symbol.strip().upper()
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO watchlist (symbol, notes, target_buy, target_sell, added_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    notes = excluded.notes,
                    target_buy = excluded.target_buy,
                    target_sell = excluded.target_sell
                """,
                (clean, notes, target_buy, target_sell, now),
            )
            row = conn.execute("SELECT * FROM watchlist WHERE symbol = ?", (clean,)).fetchone()
        return dict(row) if row else {}

    def remove_watchlist(self, symbol: str) -> bool:
        clean = symbol.strip().upper()
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM watchlist WHERE symbol = ?", (clean,))
            return cur.rowcount > 0

    def list_watchlist(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM watchlist ORDER BY symbol ASC").fetchall()
        return [dict(r) for r in rows]

    # --- Holdings ---

    def upsert_holding(
        self,
        symbol: str,
        shares: float,
        avg_cost: float = 0.0,
        asset_class: str = "equity",
        account_name: str = "Main",
        target_weight: float | None = None,
        currency: str = "USD",
    ) -> dict[str, Any]:
        clean_sym = symbol.strip().upper()
        clean_acct = account_name.strip() or "Main"
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO holdings (
                    account_name, symbol, asset_class, shares, avg_cost,
                    target_weight, currency, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(account_name, symbol) DO UPDATE SET
                    asset_class = excluded.asset_class,
                    shares = excluded.shares,
                    avg_cost = excluded.avg_cost,
                    target_weight = excluded.target_weight,
                    currency = excluded.currency,
                    updated_at = excluded.updated_at
                """,
                (clean_acct, clean_sym, asset_class.strip().lower(), shares, avg_cost, target_weight, currency.upper(), now),
            )
            row = conn.execute(
                "SELECT * FROM holdings WHERE account_name = ? AND symbol = ?",
                (clean_acct, clean_sym),
            ).fetchone()
        return dict(row) if row else {}

    def delete_holding(self, symbol: str, account_name: str | None = None) -> int:
        clean_sym = symbol.strip().upper()
        with self._connect() as conn:
            if account_name:
                cur = conn.execute(
                    "DELETE FROM holdings WHERE symbol = ? AND account_name = ?",
                    (clean_sym, account_name.strip()),
                )
            else:
                cur = conn.execute("DELETE FROM holdings WHERE symbol = ?", (clean_sym,))
            return cur.rowcount

    def list_holdings(self, account_name: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if account_name:
                rows = conn.execute(
                    "SELECT * FROM holdings WHERE account_name = ? ORDER BY symbol ASC",
                    (account_name.strip(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM holdings ORDER BY account_name ASC, symbol ASC").fetchall()
        return [dict(r) for r in rows]

    # --- Cashflow items ---

    def upsert_cashflow(
        self,
        name: str,
        kind: str,
        monthly_amount: float,
        annual_growth_rate: float = 0.0,
        interest_rate: float = 0.0,
        notes: str = "",
    ) -> dict[str, Any]:
        clean_name = name.strip()
        clean_kind = kind.strip().lower()
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO cashflow_items (
                    name, kind, monthly_amount, annual_growth_rate,
                    interest_rate, notes, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name, kind) DO UPDATE SET
                    monthly_amount = excluded.monthly_amount,
                    annual_growth_rate = excluded.annual_growth_rate,
                    interest_rate = excluded.interest_rate,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (clean_name, clean_kind, monthly_amount, annual_growth_rate, interest_rate, notes, now),
            )
            row = conn.execute(
                "SELECT * FROM cashflow_items WHERE name = ? AND kind = ?",
                (clean_name, clean_kind),
            ).fetchone()
        return dict(row) if row else {}

    def delete_cashflow(self, item_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM cashflow_items WHERE id = ?", (item_id,))
            return cur.rowcount > 0

    def list_cashflows(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM cashflow_items ORDER BY kind ASC, name ASC").fetchall()
        return [dict(r) for r in rows]

    # --- Financial Plans ---

    def upsert_plan(
        self,
        name: str,
        target_amount: float,
        horizon_years: int,
        current_savings: float = 0.0,
        monthly_contribution: float = 0.0,
        goal_type: str = "wealth",
        expected_return: float = 0.08,
        volatility: float = 0.15,
        inflation_rate: float = 0.025,
        target_success_prob: float = 0.75,
        notes: str = "",
    ) -> dict[str, Any]:
        clean_name = name.strip()
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO financial_plans (
                    name, goal_type, current_savings, monthly_contribution,
                    target_amount, horizon_years, expected_return, volatility,
                    inflation_rate, target_success_prob, notes, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    goal_type = excluded.goal_type,
                    current_savings = excluded.current_savings,
                    monthly_contribution = excluded.monthly_contribution,
                    target_amount = excluded.target_amount,
                    horizon_years = excluded.horizon_years,
                    expected_return = excluded.expected_return,
                    volatility = excluded.volatility,
                    inflation_rate = excluded.inflation_rate,
                    target_success_prob = excluded.target_success_prob,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (
                    clean_name,
                    goal_type.strip().lower(),
                    current_savings,
                    monthly_contribution,
                    target_amount,
                    horizon_years,
                    expected_return,
                    volatility,
                    inflation_rate,
                    target_success_prob,
                    notes,
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM financial_plans WHERE name = ?", (clean_name,)).fetchone()
        return dict(row) if row else {}

    def get_plan(self, name: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM financial_plans WHERE name = ?", (name.strip(),)).fetchone()
        return dict(row) if row else None

    def delete_plan(self, name: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM financial_plans WHERE name = ?", (name.strip(),))
            return cur.rowcount > 0

    def list_plans(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM financial_plans ORDER BY updated_at DESC").fetchall()
        return [dict(r) for r in rows]

    # --- Research Notes ---

    def add_research_note(
        self,
        symbol: str,
        title: str,
        thesis: str,
        stance: str = "watch",
        valuation_low: float | None = None,
        valuation_high: float | None = None,
    ) -> dict[str, Any]:
        clean_sym = symbol.strip().upper()
        now = utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO research_notes (symbol, title, thesis, stance, valuation_low, valuation_high, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (clean_sym, title.strip(), thesis.strip(), stance.strip().lower(), valuation_low, valuation_high, now),
            )
            row = conn.execute("SELECT * FROM research_notes WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row) if row else {}

    def list_research_notes(self, symbol: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if symbol:
                rows = conn.execute(
                    "SELECT * FROM research_notes WHERE symbol = ? ORDER BY created_at DESC, id DESC",
                    (symbol.strip().upper(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM research_notes ORDER BY created_at DESC, id DESC").fetchall()
        return [dict(r) for r in rows]

    def workspace_summary(self) -> dict[str, Any]:
        return {
            "watchlist": self.list_watchlist(),
            "holdings": self.list_holdings(),
            "cashflows": self.list_cashflows(),
            "plans": self.list_plans(),
            "research_notes": self.list_research_notes()[:25],
        }
