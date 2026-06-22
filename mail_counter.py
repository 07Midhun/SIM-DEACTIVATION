"""CLI wrapper around the shared mail counting service used by the web dashboard."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import IMAP_LOGIN, IMAP_PASSWORD, MAILBOX_LABEL, MONITORED_MAILBOX
from email_service import fetch_mail_stats


def main() -> None:
    if not MONITORED_MAILBOX or not IMAP_PASSWORD:
        print("Missing configuration in .env:")
        print("  - MONITORED_MAILBOX")
        print("  - IMAP_PASSWORD")
        sys.exit(1)

    print("Connecting to mailbox...", flush=True)
    stats = fetch_mail_stats()

    if stats.error:
        print(f"IMAP error: {stats.error}")
        if "AUTHENTICATIONFAILED" in stats.error.upper():
            print("\nGenerate a new App Password at:")
            print("  https://myaccount.google.com/apppasswords")
        sys.exit(1)

    print("Connected successfully", flush=True)
    print(f"Mailbox: {IMAP_LOGIN}", flush=True)
    print(f"IMAP Folder: {MAILBOX_LABEL}", flush=True)
    print(f"Sent Emails Scanned: {stats.total_emails}", flush=True)
    print("\n------------------------")
    print("Requests by Operator")
    print("------------------------")
    for row in stats.operator_rows:
        print(f"{row['name']:<12} {row['count']}")
    print("------------------------")
    print(f"Total Requests: {stats.sim_deactivation_emails}")
    print("------------------------")


if __name__ == "__main__":
    main()
