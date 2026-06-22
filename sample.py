import imaplib
import email 
mail = imaplib.IMAP4_SSL("imap.gmail.com")

mail.login(
    "vinoth.joel@schnellenergy.com",
    "igec spsq ujft rbbl"
)
mail.select("INBOX")

status, messages = mail.search(None, "ALL")

email_ids = messages[0].split()

for eid in email_ids[-10:]:
    status, msg_data = mail.fetch(eid, "(RFC822)")

    raw_email = msg_data[0][1]
    msg = email.message_from_bytes(raw_email)

    print(msg["Subject"])
count = 0

for eid in email_ids:
    status, msg_data = mail.fetch(eid, "(RFC822)")

    raw_email = msg_data[0][1]
    msg = email.message_from_bytes(raw_email)

    subject = str(msg["Subject"] or "").lower()

    if "sim deactivation" in subject:
        count += 1

print("SIM Deactivation Count:", count)
print("Total emails:", len(email_ids))
print("Connected Successfully")
