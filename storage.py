import json
import sqlite3
from datetime import datetime
from typing import Optional

from config import DATABASE_PATH, OPERATORS
from email_service import MailStats, empty_operator_counts


def init_db() -> None:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATABASE_PATH, timeout=5) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS mail_stats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                total_emails INTEGER NOT NULL,
                sim_deactivation_emails INTEGER NOT NULL,
                other_emails INTEGER NOT NULL,
                fetch_mode TEXT NOT NULL,
                synced_at TEXT NOT NULL,
                error TEXT,
                operator_counts TEXT,
                unclassified_count INTEGER DEFAULT 0
            )
            """
        )
        _ensure_columns(conn)
        conn.commit()


def _ensure_columns(conn: sqlite3.Connection) -> None:
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(mail_stats)").fetchall()
    }
    if "operator_counts" not in columns:
        conn.execute("ALTER TABLE mail_stats ADD COLUMN operator_counts TEXT")
    if "unclassified_count" not in columns:
        conn.execute(
            "ALTER TABLE mail_stats ADD COLUMN unclassified_count INTEGER DEFAULT 0"
        )


def _parse_operator_counts(raw_value: Optional[str]) -> dict[str, int]:
    counts = empty_operator_counts()
    if not raw_value:
        return counts

    try:
        loaded = json.loads(raw_value)
        for name in OPERATORS:
            counts[name] = int(loaded.get(name, 0))
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    return counts


def operator_request_total(stats: MailStats) -> int:
    return sum(stats.operator_counts.get(name, 0) for name in OPERATORS)


def is_usable_saved_stats(stats: MailStats) -> bool:
    """Ignore old inbox-only scans that have no operator breakdown."""
    if operator_request_total(stats) > 0:
        return True
    if stats.sim_deactivation_emails > 0 and operator_request_total(stats) == 0:
        return False
    return True


def _row_to_stats(row: tuple) -> MailStats:
    return MailStats(
        total_emails=row[0],
        sim_deactivation_emails=row[1],
        other_emails=row[2],
        fetch_mode=row[3],
        last_synced_at=datetime.fromisoformat(row[4]),
        error=row[5],
        operator_counts=_parse_operator_counts(row[6]),
        unclassified_count=row[7] or 0,
    )


def save_stats(stats: MailStats) -> None:
    if stats.error or stats.total_emails == 0:
        return

    with sqlite3.connect(DATABASE_PATH, timeout=5) as conn:
        conn.execute(
            """
            INSERT INTO mail_stats (
                total_emails,
                sim_deactivation_emails,
                other_emails,
                fetch_mode,
                synced_at,
                error,
                operator_counts,
                unclassified_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stats.total_emails,
                stats.sim_deactivation_emails,
                stats.other_emails,
                stats.fetch_mode,
                stats.last_synced_at.isoformat(),
                stats.error,
                json.dumps(stats.operator_counts),
                stats.unclassified_count,
            ),
        )
        conn.commit()


def get_latest_stats() -> Optional[MailStats]:
    query = """
        SELECT total_emails, sim_deactivation_emails, other_emails,
               fetch_mode, synced_at, error, operator_counts, unclassified_count
        FROM mail_stats
        WHERE total_emails > 0 AND error IS NULL
        ORDER BY id DESC
        LIMIT 10
    """
    with sqlite3.connect(DATABASE_PATH, timeout=5) as conn:
        rows = conn.execute(query).fetchall()

        if not rows:
            row = conn.execute(
                """
                SELECT total_emails, sim_deactivation_emails, other_emails,
                       fetch_mode, synced_at, error, operator_counts, unclassified_count
                FROM mail_stats
                ORDER BY id DESC
                LIMIT 1
                """
            ).fetchone()
            if row:
                stats = _row_to_stats(row)
                return stats if is_usable_saved_stats(stats) else None
            return None

    for row in rows:
        stats = _row_to_stats(row)
        if is_usable_saved_stats(stats):
            return stats

    return None
