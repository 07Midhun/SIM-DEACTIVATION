import logging
import sys
import threading
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from flask import Flask, jsonify, render_template

from config import (
    AUTO_REFRESH_ENABLED,
    FETCH_MODE,
    FETCH_MODE_LABEL,
    FLASK_HOST,
    FLASK_PORT,
    MAILBOX_LABEL,
    MONITORED_MAILBOX,
    REFRESH_INTERVAL_SECONDS,
)
from email_service import MailStats, empty_operator_counts, fetch_mail_stats
from storage import get_latest_stats, init_db, is_usable_saved_stats, save_stats

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

_cache_lock = threading.Lock()
_cached_stats: MailStats | None = None
_sync_in_progress = False
_imap_login_error: str | None = None


def credentials_configured() -> bool:
    from config import IMAP_PASSWORD

    return bool(MONITORED_MAILBOX and IMAP_PASSWORD)


def _with_syncing_flag(stats: MailStats) -> MailStats:
    return MailStats(
        total_emails=stats.total_emails,
        sim_deactivation_emails=stats.sim_deactivation_emails,
        other_emails=stats.other_emails,
        last_synced_at=stats.last_synced_at,
        fetch_mode=stats.fetch_mode,
        operator_counts=stats.operator_counts,
        unclassified_count=stats.unclassified_count,
        error=stats.error,
        syncing=True,
    )


def preload_stats_from_db() -> None:
    global _cached_stats

    stored = get_latest_stats()
    if stored is None:
        logger.info("No saved counts in database yet.")
        return

    with _cache_lock:
        _cached_stats = stored
    logger.info(
        "Loaded saved counts: requests=%s inbox=%s",
        stored.sim_deactivation_emails,
        stored.total_emails,
    )


def get_stats() -> MailStats:
    with _cache_lock:
        stats = _cached_stats
        syncing = _sync_in_progress
        login_error = _imap_login_error

    if stats is not None:
        result = _with_syncing_flag(stats) if syncing else stats
        if login_error and not result.error and not syncing:
            return MailStats(
                total_emails=result.total_emails,
                sim_deactivation_emails=result.sim_deactivation_emails,
                other_emails=result.other_emails,
                last_synced_at=result.last_synced_at,
                fetch_mode=result.fetch_mode,
                operator_counts=result.operator_counts,
                unclassified_count=result.unclassified_count,
                error=login_error,
            )
        return result

    if credentials_configured():
        return MailStats(
            total_emails=0,
            sim_deactivation_emails=0,
            other_emails=0,
            last_synced_at=datetime.now(),
            fetch_mode=FETCH_MODE,
            operator_counts=empty_operator_counts(),
            error=login_error,
            syncing=syncing,
        )

    return MailStats(
        total_emails=0,
        sim_deactivation_emails=0,
        other_emails=0,
        last_synced_at=datetime.now(),
        fetch_mode=FETCH_MODE,
        operator_counts=empty_operator_counts(),
        error="Mailbox not configured. Set MONITORED_MAILBOX and IMAP_PASSWORD in .env",
    )


def _run_refresh_job() -> MailStats:
    global _cached_stats, _sync_in_progress

    try:
        stats = fetch_mail_stats()
        if not stats.error:
            save_stats(stats)
            with _cache_lock:
                _cached_stats = stats
                _imap_login_error = None
        else:
            with _cache_lock:
                if _cached_stats is not None and is_usable_saved_stats(_cached_stats):
                    stats = MailStats(
                        total_emails=_cached_stats.total_emails,
                        sim_deactivation_emails=_cached_stats.sim_deactivation_emails,
                        other_emails=_cached_stats.other_emails,
                        last_synced_at=_cached_stats.last_synced_at,
                        fetch_mode=_cached_stats.fetch_mode,
                        operator_counts=_cached_stats.operator_counts,
                        unclassified_count=_cached_stats.unclassified_count,
                        error=(
                            f"{stats.error} "
                            "(Showing last saved counts — fix .env and refresh again.)"
                        ),
                    )
                else:
                    _cached_stats = stats

        logger.info(
            "Mail sync complete: inbox=%s requests=%s operators=%s",
            stats.total_emails,
            stats.sim_deactivation_emails,
            stats.operator_counts,
        )
        return stats
    finally:
        with _cache_lock:
            _sync_in_progress = False


def refresh_stats_async() -> bool:
    global _sync_in_progress

    with _cache_lock:
        if _sync_in_progress:
            return False
        _sync_in_progress = True

    threading.Thread(target=_run_refresh_job, daemon=True).start()
    return True


def background_refresh_loop() -> None:
    threading.Event().wait(REFRESH_INTERVAL_SECONDS)
    while True:
        try:
            refresh_stats_async()
        except Exception:
            logger.exception("Background refresh failed")
        threading.Event().wait(REFRESH_INTERVAL_SECONDS)


@app.route("/")
def dashboard():
    stats = get_stats()
    return render_template(
        "dashboard.html",
        stats=stats,
        refresh_interval=REFRESH_INTERVAL_SECONDS,
        auto_refresh_enabled=AUTO_REFRESH_ENABLED,
        monitored_mailbox=MONITORED_MAILBOX or "Not configured",
        mailbox_label=MAILBOX_LABEL,
        fetch_mode=FETCH_MODE,
        fetch_mode_label=FETCH_MODE_LABEL,
    )


@app.route("/ping")
def ping():
    return "ok"


@app.route("/health")
def health():
    stats = get_stats()
    return jsonify({"status": "ok", "syncing": stats.syncing})


@app.route("/api/stats")
def api_stats():
    return jsonify(get_stats().as_dict)


@app.route("/api/refresh", methods=["POST"])
def api_refresh():
    started = refresh_stats_async()
    stats = get_stats()
    payload = stats.as_dict
    if started or stats.syncing:
        payload["syncing"] = True
        payload["message"] = "Mailbox scan started. Counts will update in 2-3 minutes."
    return jsonify(payload)


def format_sync_time(value: datetime) -> str:
    return value.strftime("%d %b %Y, %I:%M %p")


app.jinja_env.filters["format_sync_time"] = format_sync_time


def create_app() -> Flask:
    init_db()
    verify_imap_login()
    preload_stats_from_db()
    return app


def verify_imap_login() -> None:
    global _imap_login_error

    from config import IMAP_LOGIN, IMAP_PASSWORD, IMAP_PORT, IMAP_SERVER
    import imaplib

    if not credentials_configured():
        _imap_login_error = None
        return

    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(IMAP_LOGIN, IMAP_PASSWORD)
        mail.logout()
        _imap_login_error = None
        logger.info("Gmail login OK for %s", IMAP_LOGIN)
    except imaplib.IMAP4.error as exc:
        detail = exc.args[0].decode() if isinstance(exc.args[0], bytes) else str(exc)
        _imap_login_error = (
            f"IMAP error: {detail}. Update IMAP_PASSWORD in .env with a new Gmail App Password."
        )
        logger.error("%s", _imap_login_error)


def start_background_sync() -> None:
    if not credentials_configured():
        logger.warning("Mailbox credentials missing in .env")
        return

    verify_imap_login()

    logger.info("Dashboard ready. Open http://127.0.0.1:%s", FLASK_PORT)
    logger.info("Click Refresh Now on the page to scan Sent Mail.")

    if AUTO_REFRESH_ENABLED:
        threading.Thread(target=background_refresh_loop, daemon=True).start()


if __name__ == "__main__":
    from config import FLASK_DEBUG

    init_db()
    verify_imap_login()
    preload_stats_from_db()
    start_background_sync()

    logger.info("Starting web server on http://%s:%s", FLASK_HOST, FLASK_PORT)

    if FLASK_DEBUG:
        app.run(
            host=FLASK_HOST,
            port=FLASK_PORT,
            debug=True,
            threaded=True,
            use_reloader=False,
        )
    else:
        from waitress import serve

        serve(app, host=FLASK_HOST, port=FLASK_PORT, threads=6)
