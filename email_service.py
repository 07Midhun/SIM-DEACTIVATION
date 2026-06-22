import email
import imaplib
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from email.header import decode_header
from typing import Optional

from config import (
    FETCH_MODE,
    FETCH_MODE_LABELS as CONFIG_FETCH_MODE_LABELS,
    IMAP_LOGIN,
    IMAP_PASSWORD,
    IMAP_PORT,
    IMAP_SERVER,
    MAILBOX,
    MAILBOX_LABEL,
    MONITORED_MAILBOX,
    OPERATOR_EMAILS,
    OPERATORS,
    SUBJECT_KEYWORD,
)

logger = logging.getLogger(__name__)

FETCH_MODE_LABELS = {
    "all": "All emails in folder",
    "today": "Today's emails in folder",
    "7days": "Last 7 days in folder",
    "30days": "Last 30 days in folder",
}

@dataclass
class MailStats:
    total_emails: int
    sim_deactivation_emails: int
    other_emails: int
    last_synced_at: datetime
    fetch_mode: str
    operator_counts: dict[str, int] = field(default_factory=dict)
    unclassified_count: int = 0
    error: Optional[str] = None
    syncing: bool = False

    @property
    def fetch_mode_label(self) -> str:
        return CONFIG_FETCH_MODE_LABELS.get(self.fetch_mode, self.fetch_mode)

    @property
    def operator_rows(self) -> list[dict[str, int | str]]:
        rows = [{"name": name, "count": self.operator_counts.get(name, 0)} for name in OPERATORS]
        if self.unclassified_count:
            rows.append({"name": "Unclassified", "count": self.unclassified_count})
        return rows

    @property
    def as_dict(self) -> dict:
        return {
            "total_emails": self.total_emails,
            "sim_deactivation_emails": self.sim_deactivation_emails,
            "other_emails": self.other_emails,
            "operator_counts": self.operator_counts,
            "operator_rows": self.operator_rows,
            "unclassified_count": self.unclassified_count,
            "last_synced_at": self.last_synced_at.isoformat(),
            "fetch_mode": self.fetch_mode,
            "fetch_mode_label": self.fetch_mode_label,
            "error": self.error,
            "syncing": self.syncing,
        }


def empty_operator_counts() -> dict[str, int]:
    return {name: 0 for name in OPERATORS}


def decode_header_value(raw_value: Optional[str]) -> str:
    if not raw_value:
        return ""

    parts = []
    for fragment, encoding in decode_header(raw_value):
        if isinstance(fragment, bytes):
            parts.append(fragment.decode(encoding or "utf-8", errors="replace"))
        else:
            parts.append(fragment)
    return "".join(parts)


def matches_sim_deactivation(subject: str, keyword: str = SUBJECT_KEYWORD) -> bool:
    return keyword.lower() in subject.lower()


def since_date_for_mode(fetch_mode: str) -> date | None:
    if fetch_mode == "today":
        return date.today()
    if fetch_mode == "7days":
        return date.today() - timedelta(days=7)
    if fetch_mode == "30days":
        return date.today() - timedelta(days=30)
    return None


def build_date_criteria(fetch_mode: str) -> str:
    since = since_date_for_mode(fetch_mode)
    if since is None:
        return "ALL"
    return f'(SINCE "{since:%d-%b-%Y}")'


def search_message_ids(mail: imaplib.IMAP4_SSL, criteria: str) -> list[bytes]:
    status, message_ids = mail.search(None, criteria)
    if status != "OK":
        raise RuntimeError(f"IMAP search failed: {status}")
    return message_ids[0].split() if message_ids[0] else []


def select_mailbox(mail: imaplib.IMAP4_SSL, mailbox: str) -> None:
    quoted = f'"{mailbox}"' if any(char in mailbox for char in " []") else mailbox
    status, _ = mail.select(quoted, readonly=True)
    if status != "OK":
        raise RuntimeError(f"Failed to open mailbox '{mailbox}': {status}")


def build_operator_to_search(center_email: str, fetch_mode: str) -> str:
    since = since_date_for_mode(fetch_mode)
    if since is None:
        return f'TO "{center_email}"'
    return f'(SINCE "{since:%d-%b-%Y}" TO "{center_email}")'


def count_operator_requests(
    mail: imaplib.IMAP4_SSL,
    fetch_mode: str,
) -> tuple[dict[str, int], int]:
    operator_counts = empty_operator_counts()

    for operator in OPERATORS:
        center_mail = OPERATOR_EMAILS[operator]
        criteria = build_operator_to_search(center_mail, fetch_mode)
        candidate_ids = search_message_ids(mail, criteria)
        logger.info(
            "Operator %s: %s sent emails to %s",
            operator,
            len(candidate_ids),
            center_mail,
        )

        matched = 0
        for index, msg_id in enumerate(candidate_ids, start=1):
            if index == 1 or index % 50 == 0 or index == len(candidate_ids):
                logger.info(
                    "Checking %s subjects... %s/%s",
                    operator,
                    index,
                    len(candidate_ids),
                )

            status, msg_data = mail.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (SUBJECT)])")
            if status != "OK" or not msg_data or not msg_data[0]:
                continue

            raw = msg_data[0][1]
            if not raw:
                continue

            if isinstance(raw, bytes):
                message = email.message_from_bytes(raw)
            else:
                message = email.message_from_string(raw)

            subject = decode_header_value(message.get("Subject"))
            if matches_sim_deactivation(subject):
                matched += 1

        operator_counts[operator] = matched

    return operator_counts, 0


def fetch_mail_stats() -> MailStats:
    synced_at = datetime.now()

    if not MONITORED_MAILBOX or not IMAP_PASSWORD:
        return MailStats(
            total_emails=0,
            sim_deactivation_emails=0,
            other_emails=0,
            last_synced_at=synced_at,
            fetch_mode=FETCH_MODE,
            operator_counts=empty_operator_counts(),
            error=(
                "Mailbox not configured. Set MONITORED_MAILBOX and IMAP_PASSWORD in .env"
            ),
        )

    mail = None
    try:
        logger.info(
            "Connecting to %s, folder: %s (scan: %s)",
            IMAP_LOGIN,
            MAILBOX_LABEL,
            CONFIG_FETCH_MODE_LABELS.get(FETCH_MODE, FETCH_MODE),
        )
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(IMAP_LOGIN, IMAP_PASSWORD)
        select_mailbox(mail, MAILBOX)

        date_criteria = build_date_criteria(FETCH_MODE)
        ids = search_message_ids(mail, date_criteria)
        total = len(ids)
        logger.info("Emails in scan range: %s", total)

        operator_counts, unclassified = count_operator_requests(mail, FETCH_MODE)
        sim_count = sum(operator_counts.values()) + unclassified

        for name in OPERATORS:
            logger.info("Operator %s: %s", name, operator_counts[name])
        if unclassified:
            logger.info("Unclassified SIM deactivation mails: %s", unclassified)

        return MailStats(
            total_emails=total,
            sim_deactivation_emails=sim_count,
            other_emails=total - sim_count,
            last_synced_at=synced_at,
            fetch_mode=FETCH_MODE,
            operator_counts=operator_counts,
            unclassified_count=unclassified,
        )
    except imaplib.IMAP4.error as exc:
        logger.exception("IMAP error while fetching mail stats")
        error_text = exc.args[0].decode() if isinstance(exc.args[0], bytes) else str(exc)
        if "AUTHENTICATIONFAILED" in error_text.upper():
            error_text = (
                f"{error_text}. Check IMAP_PASSWORD in .env "
                "(use a Gmail App Password from https://myaccount.google.com/apppasswords)."
            )
        return MailStats(
            total_emails=0,
            sim_deactivation_emails=0,
            other_emails=0,
            last_synced_at=synced_at,
            fetch_mode=FETCH_MODE,
            operator_counts=empty_operator_counts(),
            error=f"IMAP error: {error_text}",
        )
    except Exception as exc:
        logger.exception("Unexpected error while fetching mail stats")
        return MailStats(
            total_emails=0,
            sim_deactivation_emails=0,
            other_emails=0,
            last_synced_at=synced_at,
            fetch_mode=FETCH_MODE,
            operator_counts=empty_operator_counts(),
            error=str(exc),
        )
    finally:
        if mail is not None:
            try:
                mail.logout()
            except Exception:
                pass
