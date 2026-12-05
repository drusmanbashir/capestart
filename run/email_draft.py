"""Fill a CapeStart email template and optionally create a Gmail draft (never sends).

Templates: emails/<id>.json. Dry run prints subject and HTML.
--draft creates a draft reply in the newest thread whose subject matches the
template's thread_subject and that involves the To address.

  email_draft.py --template new_batch --var n=24
  email_draft.py --template chaser --var cases=CV_1,CV_2 --var days=10 --draft
"""
import argparse
import base64
import json
import re
from email.message import EmailMessage
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

EMAILS = Path(__file__).resolve().parent.parent / "emails"
TOKEN = "/s/agent_rw/secrets/google/drusmanbashir/gmail_rw.json"
PH = re.compile(r"\{(\w+)\}")


def fill(text, vars_):
    return PH.sub(lambda m: vars_[m.group(1)], text)


def find_thread(svc, to, subject):
    q = f'subject:"{subject}" (to:{to} OR from:{to})'
    res = svc.users().threads().list(userId="me", q=q, maxResults=1).execute()
    threads = res["threads"]
    return svc.users().threads().get(
        userId="me", id=threads[0]["id"], format="metadata",
        metadataHeaders=["Message-ID", "References", "Subject"]).execute()


def reply_headers(thread):
    last = thread["messages"][-1]
    h = {x["name"].lower(): x["value"] for x in last["payload"]["headers"]}
    subj = h["subject"]
    if not subj.lower().startswith("re:"):
        subj = "Re: " + subj
    refs = (h.get("references", "") + " " + h["message-id"]).strip()
    return subj, h["message-id"], refs


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", required=True, help="template id (emails/<id>.json)")
    ap.add_argument("--var", action="append", default=[], metavar="key=value")
    ap.add_argument("--draft", action="store_true", help="create the Gmail draft")
    ap.add_argument("--resolve-thread", action="store_true",
                    help="print the reply thread id only; read-only")
    a = ap.parse_args()

    t = json.loads((EMAILS / f"{a.template}.json").read_text())
    vars_ = dict(v.split("=", 1) for v in a.var)
    needed = set(PH.findall(t["subject"] + t["body_html"]))
    if needed - vars_.keys():
        raise SystemExit(f"unfilled placeholders: {sorted(needed - vars_.keys())}")
    if vars_.keys() - needed:
        raise SystemExit(f"unused vars: {sorted(vars_.keys() - needed)}")
    subject, body = fill(t["subject"], vars_), fill(t["body_html"], vars_)

    if not (a.draft or a.resolve_thread):
        print(f"To: {t['to']}\nSubject: {subject}\n\n{body}")
        return

    svc = build("gmail", "v1", credentials=Credentials.from_authorized_user_file(TOKEN),
                cache_discovery=False)
    thread = find_thread(svc, t["to"], t["thread_subject"])
    reply_subj, msg_id, refs = reply_headers(thread)
    if a.resolve_thread:
        print(thread["id"])
        return
    m = EmailMessage()
    m["To"] = t["to"]
    if t["cc"]:
        m["Cc"] = t["cc"]
    m["Subject"] = reply_subj
    m["In-Reply-To"] = msg_id
    m["References"] = refs
    m.set_content(re.sub(r"<[^>]+>", "", body.replace("<br>", "\n")))
    m.add_alternative(body, subtype="html")
    raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
    d = svc.users().drafts().create(
        userId="me", body={"message": {"raw": raw, "threadId": thread["id"]}}).execute()
    print(d["id"])


if __name__ == "__main__":
    main()
