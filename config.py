import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

IMAP_SERVER = os.getenv("IMAP_SERVER", "imap.gmail.com")
IMAP_PORT = int(os.getenv("IMAP_PORT", "993"))

MONITORED_MAILBOX = os.getenv(
    "MONITORED_MAILBOX",
    os.getenv("EMAIL_ADDRESS", ""),
)

IMAP_LOGIN = os.getenv("IMAP_LOGIN", MONITORED_MAILBOX)
_raw_password = os.getenv("IMAP_PASSWORD", os.getenv("EMAIL_PASSWORD", ""))
IMAP_PASSWORD = _raw_password.replace(" ", "")

MAILBOX = os.getenv("MAILBOX", "[Gmail]/Sent Mail")
MAILBOX_LABEL = os.getenv("MAILBOX_LABEL", MAILBOX)
FETCH_MODE = os.getenv("FETCH_MODE", "all").lower()

FETCH_MODE_LABELS = {
    "all": f"All emails in {MAILBOX_LABEL}",
    "today": f"Today's emails in {MAILBOX_LABEL}",
    "7days": f"Last 7 days in {MAILBOX_LABEL}",
    "30days": f"Last 30 days in {MAILBOX_LABEL}",
}
FETCH_MODE_LABEL = FETCH_MODE_LABELS.get(FETCH_MODE, FETCH_MODE)

SUBJECT_KEYWORD = os.getenv("SUBJECT_KEYWORD", "sim deactivation")

OPERATORS = ["BSNL", "Vodafone"]
OPERATOR_EMAILS = {
    "BSNL": os.getenv("BSNL_CENTER_MAIL", "sdecrmsouth1@gmail.com").strip().lower(),
    "Vodafone": os.getenv(
        "VODAFONE_CENTER_MAIL", "Santthosh.JD@vodafoneidea.com"
    ).strip().lower(),
}

REFRESH_INTERVAL_SECONDS = int(os.getenv("REFRESH_INTERVAL_SECONDS", "3600"))
AUTO_REFRESH_ENABLED = os.getenv("AUTO_REFRESH_ENABLED", "false").lower() in (
    "1",
    "true",
    "yes",
)
SCAN_ON_STARTUP = os.getenv("SCAN_ON_STARTUP", "false").lower() in ("1", "true", "yes")
DATABASE_PATH = BASE_DIR / os.getenv("DATABASE_PATH", "data/mail_counts.db")
FLASK_HOST = os.getenv("FLASK_HOST", "127.0.0.1")
FLASK_PORT = int(os.getenv("FLASK_PORT", "5050"))
FLASK_DEBUG = os.getenv("FLASK_DEBUG", "false").lower() in ("1", "true", "yes")
