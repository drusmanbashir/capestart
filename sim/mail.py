"""Tagged actor mail with a receiving-side readback in both accounts."""
import base64
import re
import time
from email import policy
from email.parser import BytesParser
from pathlib import Path

from sim.world import FixtureError, require, require_safe, json_write

MAILBOX = {"UB": "drusmanbashir", "Finney": "gorlani123"}
ADDRESS = {actor: mailbox + "@gmail.com" for actor, mailbox in MAILBOX.items()}
PEER = {"UB": "Finney", "Finney": "UB"}
ATTACHMENT_FREE = re.compile(r"(?i)\b(?:https?://|www\.|mailto:)|[@]|\+\d[\d ().-]{8,}")
SAFE_TOPIC = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,85}")
TAGGED_SUBJECT = re.compile(r"(Re: )?\[wf-capestart-sim ([a-z0-9_-]+)\] (.+)")
SIM_HEADER = re.compile(r"SIM ([a-z0-9_-]+) ([a-z0-9_-]+) \d{4}-\d{2}-\d{2}T"
                        r"\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})")


def read_mime(raw):
    return BytesParser(policy=policy.default).parsebytes(raw)


def mail_headers(message):
    return {"payload": {"headers": [{"name": key, "value": str(value)}
                                    for key, value in message.items()]}}


def validate_envelope(raw, actor, account, subject, thread_id, binding, opening):
    require_safe(actor in ADDRESS and account == ADDRESS[actor], "wrong sending account")
    require_safe(thread_id == (None if opening else binding["threads"][actor]),
                 "reply thread is outside the verified binding")
    message = read_mime(raw)
    require_safe(not message.defects and not message.is_multipart()
                 and message.get_content_type() == "text/plain", "plain text actor mail only")
    tag = TAGGED_SUBJECT.fullmatch(subject)
    require_safe(tag and bool(tag[1]) != opening and SAFE_TOPIC.fullmatch(tag[3])
                 and tag[3].lower() != "next batch", "missing or invalid simulation subject tag")
    first, _, body = message.get_content().partition("\n")
    marker = SIM_HEADER.fullmatch(first.rstrip("\r"))
    require_safe(marker and marker[1] == tag[2] and not ATTACHMENT_FREE.search(body),
                 "missing SIM clock or unsafe message body")
    for field, value in {"From": ADDRESS[actor], "To": ADDRESS[PEER[actor]],
                         "Subject": subject}.items():
        require_safe(message.get_all(field) == [value], f"unexpected {field} in actor envelope")
    for field in message.keys():
        key = field.lower()
        require_safe(key not in {"cc", "bcc", "reply-to", "sender", "list-post", "content-disposition"}
                     and not key.startswith(("resent-", "x-forward")), f"forbidden header: {field}")
    references = message.get_all("References") or []
    replies = message.get_all("In-Reply-To") or []
    if opening:
        require_safe(not references and not replies, "opening mail has reply headers")
    else:
        require_safe(len(replies) == len(references) == 1
                     and replies == [binding["last"]]
                     and references[0].split() == binding["references"],
                     "reply headers do not match the verified conversation")
    return message


def checked_send(transport, raw, actor, account, subject, thread_id, binding, opening):
    validate_envelope(raw, actor, account, subject, thread_id, binding, opening)
    return transport.send(actor, raw, thread_id)


def deduplicate(rows):
    return list({row["original_message_id"]: row for row in reversed(rows)}.values())[::-1]


class LocalDelivery:
    def __init__(self, world):
        self.world = world

    def send(self, actor, raw, thread_id):
        mid = str(read_mime(raw)["Message-ID"]).split("@")[0].lstrip("<")
        token = mid.split(".")[-1] if thread_id is None else thread_id.split(":")[-1]
        for account in ADDRESS:
            path = self.world.path(f"world/mail/{account}/{account}:{token}/{mid}.eml")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        return {"id": mid, "threadId": f"{actor}:{token}"}

    def sent_raw(self, actor, message_id, raw):
        return raw

    def threads(self, actor, tag, opening_message_id):
        mid = opening_message_id.split("@")[0].lstrip("<")
        path = self.world.path(f"world/mail/{actor}")
        return [item.parent.name for item in path.glob(f"*/{mid}.eml")
                if tag in read_mime(item.read_bytes())["Subject"]]

    def messages(self, actor, thread):
        path = self.world.path(f"world/mail/{actor}/{thread}")
        return [(p.stem, p.read_bytes()) for p in sorted(path.glob("*.eml"))]


class GmailDelivery:
    """Use the PA query and MIME helpers with a pinned-thread transport."""
    def __init__(self):
        from google.auth.exceptions import GoogleAuthError
        from googleapiclient.errors import HttpError
        from httplib2 import HttpLib2Error

        self.transport_errors = (HttpError, GoogleAuthError, HttpLib2Error)
        self.services = {}
        self.raw_cache = {}

    def execute(self, request):
        try:
            return request.execute()
        except self.transport_errors as error:
            raise FixtureError(f"Gmail transport failed: {type(error).__name__}") from error

    def service(self, actor):
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        if actor not in self.services:
            token = Path("/s/agent_rw/secrets/google") / MAILBOX[actor] / "gmail_rw.json"
            # Credentials can refresh in memory; this adapter never saves them.
            creds = Credentials.from_authorized_user_file(str(token))
            service = build("gmail", "v1", credentials=creds, cache_discovery=False)
            actual = self.execute(service.users().getProfile(userId="me"))["emailAddress"]
            require_safe(actual == ADDRESS[actor], "token authenticated as the wrong account")
            self.services[actor] = service
        return self.services[actor].users()

    def send(self, actor, raw, thread_id):
        body = {"raw": base64.urlsafe_b64encode(raw).decode("ascii")}
        if thread_id is not None:
            body["threadId"] = thread_id
        return self.execute(self.service(actor).messages().send(userId="me", body=body))

    def sent_raw(self, actor, message_id, raw):
        """Gmail replaces the Message-ID on send; bind to the sender's stored copy."""
        stored = self.execute(self.service(actor).messages().get(userId="me", id=message_id, format="raw"))
        return base64.urlsafe_b64decode(stored["raw"])

    def threads(self, actor, tag, opening_message_id):
        from agent.pa.gmail.gmail_agent.read_emails import build_gmail_query

        query = build_gmail_query(after=None, before=None, subject_keyword=tag, sender_keyword="")
        query += " -is:draft"
        if opening_message_id is not None:
            query += f" rfc822msgid:{opening_message_id[1:-1]}"
        threads = set()
        page = None
        while True:
            listing = self.execute(self.service(actor).messages().list(userId="me", q=query, pageToken=page))
            threads.update(entry["threadId"] for entry in listing.get("messages", []))
            page = listing.get("nextPageToken")
            if page is None:
                return sorted(threads)

    def messages(self, actor, thread):
        require_safe(bool(re.fullmatch(r"[a-f0-9]+", thread)), "malformed Gmail thread ID")
        from agent.pa.gmail.gmail_agent.read_emails import _plain_text

        messages_api = self.service(actor)
        result = self.execute(messages_api.threads().get(userId="me", id=thread, format="full"))
        messages = []
        require_safe(result["id"] == thread, "Gmail returned a different thread")
        for item in result["messages"]:
            if "DRAFT" in item.get("labelIds", []):
                continue
            require_safe(item["threadId"] == thread, "Gmail returned unbound message")
            key = (actor, thread, item["id"])
            if key not in self.raw_cache:
                raw = self.execute(messages_api.messages().get(userId="me", id=item["id"], format="raw"))
                if "DRAFT" in raw.get("labelIds", []):
                    continue
                require_safe(raw["id"] == item["id"] and raw["threadId"] == thread,
                             "raw Gmail message is outside the verified thread")
                self.raw_cache[key] = base64.urlsafe_b64decode(raw["raw"])
            wire = self.raw_cache[key]
            require_safe(_plain_text(item["payload"]).splitlines() == read_mime(wire).get_content().splitlines(),
                         "Gmail body differs from the parsed message")
            messages.append((item["id"], wire))
        return messages


class ActorMail:
    def __init__(self, world, mode, conversation_id):
        from agent.pa.gmail.gmail_agent.send_email import _build_body_part
        from email_draft import fill, reply_headers

        self.body_part = _build_body_part
        self.reply_headers = reply_headers
        self.fill = fill
        self.world = world
        self.transport = LocalDelivery(world) if mode == "local" else GmailDelivery()
        self.run_id = conversation_id
        self.tag = f"[wf-capestart-sim {conversation_id}]"
        self.bindings = {}
        self.emitted = {}
        self.copy_events = []

    def subject(self, topic):
        require_safe(bool(SAFE_TOPIC.fullmatch(topic)) and topic.lower() != "next batch",
                     "invalid simulation topic")
        return f"{self.tag} {topic}"

    def build(self, event, topic, text):
        actor = event["actor"]
        require_safe(actor in ADDRESS and not ATTACHMENT_FREE.search(text), "unsafe actor payload")
        subject = self.subject(topic)
        binding = self.bindings.get(topic)
        opening = binding is None
        content = f"SIM {self.run_id} {event['id']} {event['at']}\n{text.rstrip()}"
        message = self.body_part(content, "plain")
        message["From"] = ADDRESS[actor]
        message["To"] = ADDRESS[PEER[actor]]
        message["Message-ID"] = f"<{self.run_id}.{event['id']}@wf-capestart-sim.invalid>"
        if opening:
            message["Subject"] = subject
        else:
            reply, parent, refs = self.reply_headers({"messages": [binding["last_headers"]]})
            message["Subject"] = reply
            message["In-Reply-To"] = parent
            message["References"] = refs
        raw = message.as_bytes(policy=policy.SMTP)
        thread = None if opening else binding["threads"][actor]
        expected_subject = subject if opening else "Re: " + subject
        validate_envelope(raw, actor, ADDRESS[actor], expected_subject, thread, binding, opening)
        return raw, expected_subject, thread, binding

    def view(self, account, thread, topic):
        rows = {}
        for delivery_id, raw in self.transport.messages(account, thread):
            message = read_mime(raw)
            mid = str(message["Message-ID"])
            require_safe(mid in self.emitted and mid not in rows, "unknown or ambiguous message in thread")
            expected = self.emitted[mid]
            actor = expected["actor"]
            require_safe(expected["topic"] == topic, "message arrived in another conversation")
            observed = validate_envelope(raw, actor, ADDRESS[actor], expected["subject"],
                                         expected["thread"], expected["prior"], expected["opening"])
            body = read_mime(expected["raw"]).get_content().splitlines()
            actual = observed.get_content().splitlines()
            # Gmail re-wraps long plain-text lines on delivery; compare words, keep the sent lines.
            require_safe(actual[:1] == body[:1] and " ".join(actual).split() == " ".join(body).split()
                         and str(observed["Message-ID"]) == mid, "SIM receipt mismatch")
            actual = body
            rows[mid] = {"id": delivery_id, "original_message_id": mid, "event": expected["event"],
                         "actor": actor, "topic": topic, "thread": thread, "at": expected["at"],
                         "body": "\n".join(actual[1:])}
        return rows

    def draft(self, event, topic, text, opening):
        require((topic not in self.bindings) == opening, f"sample draft has the wrong thread mode: {topic}")
        body = self.fill("{text}", {"text": text})
        raw, _, _, binding = self.build(event, topic, body)
        return {"source_message_id": None if opening else binding["last"],
                "thread": None if opening else binding["threads"]["UB"],
                "envelope": raw.decode("ascii")}

    def send(self, event, topic, text):
        actor = event["actor"]
        if "speaker" in event["args"]:
            speaker = event["args"]["speaker"]
            require_safe(bool(re.fullmatch(r"[A-Za-z ]{1,40}", speaker)), "invalid actor speaker label")
            text = f"Speaking for CapeStart: {speaker}\n{text}"
        raw, subject, thread, prior = self.build(event, topic, text)
        if prior is not None:
            for account, bound_id in prior["threads"].items():
                verified = self.view(account, bound_id, topic)
                require_safe(set(verified) == set(prior["references"]), "thread changed before send")
        sent = checked_send(self.transport, raw, actor, ADDRESS[actor], subject, thread, prior, prior is None)
        raw = self.transport.sent_raw(actor, sent["id"], raw)
        mid = str(read_mime(raw)["Message-ID"])
        self.emitted[mid] = {"raw": raw, "actor": actor, "topic": topic, "subject": subject,
                             "thread": thread, "prior": prior, "opening": prior is None,
                             "event": event["id"], "at": event["at"]}
        received = {}
        threads = {}
        for account in ADDRESS:
            # Gmail search has no receipt notification here; wait only for transport, never scenario time.
            for attempt in range(15):
                matches = ([prior["threads"][account]] if prior is not None else
                           [sent["threadId"]] if account == actor else
                           self.transport.threads(account, self.tag, mid))
                require_safe(len(matches) <= 1, "ambiguous tagged thread")
                if matches:
                    rows = self.view(account, matches[0], topic)
                    if mid in rows:
                        received[account] = rows[mid]["id"]
                        threads[account] = matches[0]
                        break
                if isinstance(self.transport, LocalDelivery):
                    break
                time.sleep(2)
            require(account in received, f"missing transport receipt for {event['id']} in {account}")
        require_safe(sent["threadId"] == threads[actor] and sent["id"] == received[actor],
                     "send did not return the bound message and thread")
        if prior is not None:
            require_safe(prior["threads"] == threads, "reply moved outside bound thread")
        references = [mid] if prior is None else [*prior["references"], mid]
        self.bindings[topic] = {"opening": references[0], "threads": threads, "last": mid,
                                "references": references, "last_headers": mail_headers(read_mime(raw))}
        json_write(self.world.path("control/threads.json"), self.bindings)
        return {"event": event["id"], "topic": topic, "rfc_message_id": mid,
                "threads": threads, "received": received}

    def copy_from_both_accounts(self, event_id):
        for topic, binding in self.bindings.items():
            views = [self.view(actor, binding["threads"][actor], topic) for actor in ADDRESS]
            copies = [row for view in views for row in view.values() if row["event"] == event_id]
            if copies:
                require(len(copies) == 2 and len(deduplicate(copies)) == 1, "original copy verification failed")
                self.copy_events.extend(copies)
                return {"copied_event": event_id, "copies": 2, "distinct_originals": 1}
        raise FixtureError(f"source mail event missing: {event_id}")

    def inbox(self, restart=False):
        if not self.world.mail_available:
            return {"block": "mail read failed"}
        if restart and isinstance(self.transport, GmailDelivery):
            found = self.transport.threads("UB", self.tag, None)
            known = {binding["threads"]["UB"] for binding in self.bindings.values()}
            require_safe(set(found) == known, "tagged all-mail search disagrees with thread bindings")
        rows = []
        for topic, binding in self.bindings.items():
            view = self.view("UB", binding["threads"]["UB"], topic)
            require(set(view) == set(binding["references"]), "receiving-side mailbox lost staged mail")
            rows.extend(view.values())
        return sorted(deduplicate([*rows, *self.copy_events]), key=lambda row: (row["at"], row["event"]))
