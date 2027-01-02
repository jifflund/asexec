"""Device enrollment for a single private workspace. Only digests cross into storage."""

import base64
import hashlib
import json
import os
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from anyio import to_thread
from mcp.server.fastmcp import Context
from starlette.responses import HTMLResponse, JSONResponse

from asexec import keys
from examples.google_docs_demo.policy import RuleError, require

from .__main__ import join_page
from .access import fingerprint
from .board import identity, timestamp

PUBLIC = {"/join", "/enroll/info", "/enroll", "/signin/challenge", "/signin"}
INVALID = "This invitation is invalid, expired or already used. Ask for a new one."


def now():
    return int(time.time())


def address(value):
    require(
        isinstance(value, str)
        and len(value) <= 254
        and re.fullmatch(r"[a-zA-Z0-9_+.-]+@[a-zA-Z0-9.-]+", value),
        "Enter one email address.",
    )
    return value.lower()


def deliver(email, link):
    message = EmailMessage()
    message["To"] = email
    message["From"] = address(os.environ["ASEXEC_SMTP_FROM"])
    message["Subject"] = "Invitation to join AsExec"
    message.set_content(
        f"Open this private link on your team network to join AsExec.\n\n{link}\n\n"
        "The link is for you only and expires in 24 hours. Do not forward it. "
        "Ignore this message if you did not expect an invitation."
    )
    with smtplib.SMTP(
        os.environ["ASEXEC_SMTP_HOST"], int(os.getenv("ASEXEC_SMTP_PORT", "587")), timeout=10
    ) as smtp:
        if os.getenv("ASEXEC_SMTP_TLS") != "off":
            smtp.starttls(context=ssl.create_default_context())
        if user := os.getenv("ASEXEC_SMTP_USER"):
            require(
                smtp.has_extn("auth") and isinstance(smtp.sock, ssl.SSLSocket),
                "Use authenticated SMTP over TLS.",
            )
            smtp.login(user, Path(os.environ["ASEXEC_SMTP_PASSWORD_FILE"]).read_text().strip())
        smtp.send_message(message)


class Enrollment:
    def __init__(self, gateway):
        self.gateway = gateway
        self.access = gateway.access
        self.html = join_page()
        script = self.html.split(b"<script>", 1)[1].split(b"</script>", 1)[0]
        digest = base64.b64encode(hashlib.sha256(script).digest()).decode()
        self.headers = dict(gateway.headers)
        self.headers["Content-Security-Policy"] = re.sub(
            r"sha256-[^']+", "sha256-" + digest, self.headers["Content-Security-Policy"]
        )
        with self.access.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS invitation(
                  id TEXT PRIMARY KEY, digest TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                  title TEXT NOT NULL, email TEXT NOT NULL, expires BIGINT NOT NULL,
                  status TEXT NOT NULL, owner INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS device(
                  account TEXT PRIMARY KEY, keyid TEXT UNIQUE NOT NULL,
                  public_key TEXT NOT NULL, owner INTEGER NOT NULL, email TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS challenge(
                  digest TEXT PRIMARY KEY, keyid TEXT NOT NULL, expires BIGINT NOT NULL);
            """)

    def bootstrap(self):
        with self.access.atomic() as db:
            require(
                not db.execute("SELECT 1 FROM member").fetchone(),
                "The workspace already has an owner.",
            )
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM invitation WHERE owner=1")
            db.execute(
                "INSERT INTO invitation VALUES('owner',?,'','','',?,'pending',1)",
                (fingerprint(token), now() + 900),
            )
            return token

    def _device(self, person):
        """A grant must belong to an active enrolled device, even for the same name."""
        if not person or person.via:
            return None
        current = now()
        with self.access.db() as db:
            return db.execute(
                "SELECT d.account,d.owner FROM member m JOIN device d "
                "ON d.account=COALESCE(m.device_account,m.account) "
                "JOIN member holder ON holder.account=d.account "
                "WHERE m.account=? AND m.name=? AND m.revoked IS NULL AND m.expires>? "
                "AND holder.revoked IS NULL AND holder.expires>? AND holder.name=m.name "
                "AND holder.agent IS NULL",
                (person.account, person.name, current, current),
            ).fetchone()

    def valid(self, person):
        return self._device(person) is not None

    def owner(self, person):
        device = self._device(person)
        return bool(device and device[1])

    def admin(self, person):
        require(self.owner(person), "Only the workspace owner can do that.")

    def invitation_event(self, person, channel, kind, message):
        # The workspace export never includes mailbox addresses, operation IDs or links.
        event = dict(at=timestamp(), actor=person.name, channel=channel, kind=kind, message=message)
        self.access.record("invitation " + json.dumps(event), person.account)

    def audit(self):
        with self.access.db() as db:
            rows = db.execute(
                "SELECT action FROM journal WHERE action LIKE 'invitation {%' ORDER BY seq"
            )
            return [json.loads(row[0].removeprefix("invitation ")) for row in rows]

    def invite(self, person, name, title, email, operationId, channel="team browser"):
        self.admin(person)
        require(self.gateway.secure, "Enable the private HTTPS team deployment first.")
        name, title = identity(dict(name=name, title=title), dict(keys=[], demoPeople=[]))
        email = address(email)
        require(
            re.fullmatch(r"[A-Za-z0-9_-]{1,100}", operationId) and operationId != "owner",
            "Use a unique operation ID.",
        )
        with self.access.atomic() as db:
            prior = db.execute(
                "SELECT name,title,email,status FROM invitation WHERE id=?", (operationId,)
            ).fetchone()
            if prior:
                require(prior[:3] == (name, title, email), "Operation ID already used.")
                return {"sent": True, "status": prior[3]}
            for other, mailbox in db.execute(
                "SELECT name,email FROM invitation WHERE status='accepted' OR "
                "(status='pending' AND expires>?)",
                (now(),),
            ):
                require(
                    name.casefold() != other.casefold() and email != mailbox,
                    "This name or email has already been invited or registered.",
                )
            token = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO invitation VALUES(?,?,?,?,?,?,'pending',0)",
                (operationId, fingerprint(token), name, title, email, now() + 86400),
            )
            try:
                deliver(email, self.gateway.origin + "/join#" + token)
            except (OSError, KeyError, ValueError):
                raise RuleError("Mail delivery failed. Check SMTP and retry.") from None
            self.invitation_event(person, channel, "invite", f"Invited {name}")
        return {"sent": True, "status": "pending"}

    def invitations(self, person):
        self.admin(person)
        with self.access.db() as db:
            return {
                "invitations": [
                    dict(id=i, name=n, title=t, email=e, expires=x)
                    for i, n, t, e, x in db.execute(
                        "SELECT id,name,title,email,expires FROM invitation "
                        "WHERE owner=0 AND status='pending' AND expires>?",
                        (now(),),
                    )
                ]
            }

    def cancel(self, person, id, channel="team browser"):
        self.admin(person)
        with self.access.atomic() as db:
            require(
                db.execute(
                    "UPDATE invitation SET status='cancelled' WHERE id=? "
                    "AND status='pending' AND owner=0",
                    (id,),
                ).rowcount,
                INVALID,
            )
            name = db.execute("SELECT name FROM invitation WHERE id=?", (id,)).fetchone()[0]
            self.invitation_event(
                person, channel, "cancelInvitation", f"Cancelled invitation for {name}"
            )
        return {"ok": True}

    def manage(self, person, data, channel):
        self.admin(person)
        with self.access.atomic() as db:
            if data["kind"] == "editPerson":
                require(
                    db.execute(
                        "SELECT 1 FROM device d JOIN member m ON d.account=m.account "
                        "WHERE d.keyid=? AND m.name=? AND m.revoked IS NULL",
                        (data["keyid"], data["name"]),
                    ).fetchone(),
                    "Only the job title may change.",
                )
                return self.gateway.board.execute(
                    data,
                    person.account,
                    channel=channel,
                    admin=True,
                    holds=lambda kid: kid == data["keyid"],
                )
            require(data["kind"] == "deletePerson", "Add members by invitation only.")
            row = db.execute(
                "SELECT m.name FROM member m JOIN device d ON d.account=m.account "
                "WHERE keyid=? AND owner=0 AND m.revoked IS NULL",
                (data["keyid"],),
            ).fetchone()
            require(row, "Choose a current member other than the owner.")
            self.gateway.board.execute(data, person.account, channel=channel, admin=True)
            self.access.record(f"{channel} removed {row[0]}", person.account)
            db.execute(
                "DELETE FROM session WHERE account IN (SELECT account FROM member WHERE name=?)",
                row,
            )
            db.execute(
                "UPDATE member SET revoked=? WHERE name=? AND revoked IS NULL", (now(), *row)
            )
            db.execute(
                "UPDATE invitation SET status='removed' WHERE name=? AND status='accepted'", row
            )

    @staticmethod
    def session(db, account):
        cookie = secrets.token_urlsafe(32)
        db.execute("DELETE FROM session WHERE expires<=?", (now(),))
        db.execute(
            "INSERT INTO session VALUES(?,?,?)", (fingerprint(cookie), account, now() + 28800)
        )
        return cookie

    def enroll(self, data, info):
        require(isinstance(data.get("token"), str) and len(data["token"]) == 43, INVALID)
        digest = fingerprint(data["token"])
        with self.access.atomic() as db:
            row = db.execute(
                "SELECT name,title,owner,email FROM invitation WHERE digest=? "
                "AND status='pending' AND expires>?",
                (digest, now()),
            ).fetchone()
            require(row, INVALID)
            name, title, owner, email = row
            if info:
                return dict(name=name, title=title, owner=bool(owner))
            if owner:
                name, title = identity(data, dict(keys=[], demoPeople=[]))
            require((name, title) == (data["name"], data["title"]), "Check the invited identity.")
            file = data["file"]
            account = secrets.token_hex(16)
            # No bearer token exists for a browser account. Sign in by proving key possession.
            db.execute(
                "INSERT INTO member(account,name,credential,expires) VALUES(?,?,?,?)",
                (account, name, fingerprint(secrets.token_urlsafe(32)), 253402300799),
            )
            self.gateway.board.execute(
                dict(
                    kind="upload",
                    revision=0,
                    name=name,
                    title=title,
                    file=file,
                    operator=name,
                    operationId=secrets.token_hex(16),
                ),
                account,
                channel="team browser",
                holds=lambda kid: kid == file["keyid"],
            )
            db.execute(
                "INSERT INTO device VALUES(?,?,?,?,?)",
                (account, file["keyid"], file["public_key"], owner, email),
            )
            db.execute(
                "UPDATE invitation SET status='accepted', name=?, title=? WHERE digest=?",
                (name, title, digest),
            )
            self.access.record("team browser enrolled " + name, account)
            return self.session(db, account)

    def signin(self, data, start):
        keyid = data["keyid"]
        require(isinstance(keyid, str) and len(keyid) <= 128, "Check the saved key.")
        with self.access.atomic() as db:
            if start:
                nonce = secrets.token_urlsafe(32)
                db.execute("DELETE FROM challenge WHERE expires<=?", (now(),))
                db.execute(
                    "INSERT INTO challenge VALUES(?,?,?)", (fingerprint(nonce), keyid, now() + 90)
                )
                return {"challenge": nonce}
            nonce = data["challenge"]
            row = db.execute(
                "SELECT m.account,d.public_key FROM device d JOIN member m "
                "ON d.account=m.account WHERE d.keyid=? AND m.revoked IS NULL "
                "AND m.expires>?",
                (keyid, now()),
            ).fetchone()
            message = f"AsExec login\n{self.gateway.origin}\n{nonce}".encode()
            require(
                row
                and keys.verify(bytes.fromhex(row[1]), message, bytes.fromhex(data["signature"]))
                and db.execute(
                    "DELETE FROM challenge WHERE keyid=? AND digest=? AND expires>?",
                    (keyid, fingerprint(nonce), now()),
                ).rowcount,
                "Sign-in failed.",
            )
            self.access.record("device login", row[0])
            return self.session(db, row[0])

    def agent(self, person, digest):
        require(re.fullmatch("[a-f0-9]{64}", digest), "Send only the token fingerprint.")
        with self.access.atomic() as db:
            device = self._device(person)
            require(device and device[0] == person.account, "Sign in again.")
            require(
                not db.execute("SELECT 1 FROM member WHERE credential=?", (digest,)).fetchone(),
                "Generate a fresh token.",
            )
            db.execute(
                "UPDATE member SET revoked=? WHERE device_account=? AND revoked IS NULL",
                (now(), person.account),
            )
            db.execute(
                "INSERT INTO member(account,name,credential,expires,agent,device_account) "
                "VALUES(?,?,?,?,1,?)",
                (secrets.token_hex(16), person.name, digest, now() + 30 * 86400, person.account),
            )
            self.access.record("registered agent token", person.account)
        return {"ok": True}

    def handle(self, path, person, data):
        if path == "/invite":
            return self.invite(
                person, data["name"], data["title"], data["email"], data["operationId"]
            )
        if path == "/invitations":
            return self.invitations(person)
        if path == "/cancel":
            return self.cancel(person, data["id"])
        if path == "/agent":
            return self.agent(person, data["fingerprint"])
        if path.startswith("/signin"):
            return self.signin(data, path == "/signin/challenge")
        return self.enroll(data, path == "/enroll/info")

    def page(self):
        return HTMLResponse(self.html, headers=self.headers)

    def register(self, mcp):
        @mcp.tool()
        async def invite_person(
            name: str, title: str, email: str, operationId: str, ctx: Context
        ) -> dict[str, Any]:
            """Owner only. Email a one-use team invitation. Retry with the same operationId."""
            return await to_thread.run_sync(
                self.invite,
                ctx.request_context.request.state.person,
                name,
                title,
                email,
                operationId,
                "MCP",
            )

        @mcp.tool()
        async def list_invitations(ctx: Context) -> dict[str, Any]:
            """Owner only. List pending invitations, without links."""
            return await to_thread.run_sync(
                self.invitations, ctx.request_context.request.state.person
            )

        @mcp.tool()
        async def cancel_invitation(id: str, ctx: Context) -> dict[str, Any]:
            """Owner only. Invalidate one pending invitation."""
            return await to_thread.run_sync(
                self.cancel, ctx.request_context.request.state.person, id, "MCP"
            )

        @mcp.custom_route("/join", methods=["GET"])
        async def join(request):
            return self.page()

        async def handle(request):
            try:
                data = {}
                if request.method == "POST":
                    require(
                        request.headers.get("content-type", "").split(";")[0] == "application/json",
                        "Use JSON.",
                    )
                    data = await request.json()
                    require(isinstance(data, dict), "Use a JSON object.")
                result = await to_thread.run_sync(
                    self.handle, request.url.path, request.state.person, data
                )
                if isinstance(result, str):
                    response = JSONResponse({"ok": True}, headers=self.headers)
                    response.set_cookie(
                        self.gateway.cookie,
                        result,
                        max_age=28800,
                        httponly=True,
                        secure=self.gateway.secure,
                        samesite="strict",
                    )
                    return response
                return JSONResponse(result, headers=self.headers)
            except RuleError as exc:
                return JSONResponse({"error": str(exc)}, 400, headers=self.headers)
            except (KeyError, TypeError, ValueError, AttributeError):
                return JSONResponse({"error": "Check the request."}, 400, headers=self.headers)

        for path in (PUBLIC - {"/join"}) | {"/agent", "/invite", "/cancel", "/invitations"}:
            mcp.custom_route(path, methods=["GET" if path == "/invitations" else "POST"])(handle)
