"""Credentials for one team gateway. A name is assigned at enrollment, never by a tool."""

import hashlib
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import jwt

from examples.google_docs_demo import records

from . import storage
from .board import plain


class AgentCode(ValueError):
    """An agent's code opens MCP only, so nobody can click as a person with it."""


def fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class Principal:
    account: str
    name: str
    via: str | None = None  # Who signed in, when this browser acts as someone else.


def https(url, *, local=False):
    parsed = urlsplit(url)
    if not (
        parsed.hostname
        and "@" not in parsed.netloc
        and not any(c.isspace() for c in url)
        and not parsed.username
        and not parsed.password
        and not parsed.query
        and not parsed.fragment
        and (
            parsed.scheme == "https"
            or (local and parsed.scheme == "http" and parsed.hostname == "127.0.0.1")
        )
    ):
        raise ValueError("Use an HTTPS URL without credentials, query or fragment.")
    return parsed


class Access:
    def __init__(self, root, origin=None, issuer=None, public_key=None):
        self.path = Path(root) / "access.sqlite"
        self.register = Path(root) / "register.sqlite"
        config = Path(root) / "storage.json"
        self._postgres = None
        if config.exists() and records.load_json(config)["provider"] == "postgres":
            from .pg import database_url

            self._postgres = database_url()
        self.issuer = issuer
        self.resource = origin + "/mcp" if origin else None
        if bool(issuer) != bool(public_key):
            raise ValueError("Configure both OAuth issuer and verification key.")
        if issuer:
            https(issuer)
            from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
            from cryptography.hazmat.primitives.serialization import load_pem_public_key

            self.key = load_pem_public_key(Path(public_key).read_bytes())
            if not isinstance(self.key, RSAPublicKey) or self.key.key_size < 2048:
                raise ValueError("Use an RSA verification key of at least 2048 bits.")
        with self.db() as db:
            if self._postgres:
                from .pg import require_active

                require_active(db)
            seq = "BIGINT GENERATED ALWAYS AS IDENTITY" if self._postgres else "INTEGER"
            db.executescript(f"""
              CREATE TABLE IF NOT EXISTS member(
                account TEXT PRIMARY KEY, name TEXT NOT NULL, credential TEXT UNIQUE,
                issuer TEXT, subject TEXT, client TEXT, expires BIGINT NOT NULL, revoked BIGINT,
                agent INTEGER, device_account TEXT REFERENCES member(account),
                CHECK ((credential IS NULL) != (subject IS NULL)));
              CREATE UNIQUE INDEX IF NOT EXISTS oauth_account ON member(issuer,subject,client)
                WHERE revoked IS NULL;
              CREATE TABLE IF NOT EXISTS session(
                credential TEXT PRIMARY KEY, account TEXT NOT NULL, expires BIGINT NOT NULL);
              CREATE TABLE IF NOT EXISTS switched(
                credential TEXT PRIMARY KEY, home TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS journal(
                seq {seq} PRIMARY KEY, at BIGINT NOT NULL, account TEXT, action TEXT NOT NULL);
            """)
            columns = {c[0] for c in db.execute("SELECT * FROM member LIMIT 0").description}
            if "agent" not in columns:
                db.execute("ALTER TABLE member ADD COLUMN agent INTEGER")
            if "device_account" not in columns:
                db.execute(
                    "ALTER TABLE member ADD COLUMN device_account TEXT REFERENCES member(account)"
                )

    @contextmanager
    def db(self):
        if self._postgres:
            from .pg import connect

            with connect(self._postgres) as db:
                yield db
            return
        active = storage.active_connection(self.register)
        if active is not None:
            yield active
            return
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @contextmanager
    def atomic(self):
        """Serialize first claim and invite redemption. All writes commit together."""
        with self.db() as db:
            if self._postgres:
                db.execute("LOCK TABLE member IN SHARE ROW EXCLUSIVE MODE")
            else:
                if not self.register.is_file():
                    raise ValueError("Enrollment needs a local SQL register.")
                db.execute("ATTACH DATABASE ? AS register", (str(self.register),))
                db.execute("BEGIN IMMEDIATE")
            with storage.enrollment(self._postgres or self.register, db):
                yield db

    def grant(self, name, *, days=30, issuer=None, subject=None, client=None, agent=False):
        name = plain(name)
        if "," in name or not 1 <= days <= 365:
            raise ValueError("Use a single name and a lifetime of 1 to 365 days.")
        if not (all((issuer, subject, client)) or (issuer, subject, client) == (None, None, None)):
            raise ValueError("Supply issuer, subject and client ID together.")
        if issuer:
            https(issuer)
        account = secrets.token_hex(16)
        token = None if issuer else "ax_" + secrets.token_urlsafe(32)
        now = int(time.time())
        with self.db() as db:
            db.execute(
                "UPDATE member SET revoked=? WHERE expires<=? AND revoked IS NULL", (now, now)
            )
            db.execute(
                "INSERT INTO member(account,name,credential,issuer,subject,client,expires,agent)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (
                    account,
                    name,
                    fingerprint(token) if token else None,
                    issuer,
                    subject,
                    client,
                    now + days * 86400,
                    1 if agent else None,
                ),
            )
            db.execute("INSERT INTO journal(at,account,action) VALUES(?,?,'grant')", (now, account))
        return account, token

    def revoke(self, account):
        now = int(time.time())
        with self.db() as db:
            if not db.execute(
                "UPDATE member SET revoked=? WHERE account=? AND revoked IS NULL", (now, account)
            ).rowcount:
                raise ValueError("No such active credential.")
            db.execute(
                "DELETE FROM session WHERE account=? OR credential IN "
                "(SELECT credential FROM switched WHERE home=?)",
                (account, account),
            )
            db.execute(
                "INSERT INTO journal(at,account,action) VALUES(?,?,'revoke')", (now, account)
            )

    def rename(self, old, new):
        """A corrected name keeps its sign-in."""
        with self.db() as db:
            db.execute("UPDATE member SET name=? WHERE name=?", (new, old))

    def person(self, account, via=None):
        """Who an account belongs to, while it may still be used."""
        with self.db() as db:
            row = db.execute(
                "SELECT account,name FROM member WHERE account=? AND revoked IS NULL AND expires>?",
                (account, int(time.time())),
            ).fetchone()
        return Principal(*row, via) if row else None

    def named(self, token):
        """Whose code this is, also after it expired."""
        with self.db() as db:
            row = db.execute(
                "SELECT name FROM member WHERE credential=?", (fingerprint(token),)
            ).fetchone()
        return row[0] if row else None

    def verify(self, token, *, cookie=False):
        if not token or len(token) > 8192:
            return None
        now = int(time.time())
        sql = "SELECT account,name FROM member WHERE revoked IS NULL AND expires>? AND "
        if cookie:
            sql += "account=(SELECT account FROM session WHERE credential=? AND expires>?)"
            args = (fingerprint(token), now)
        elif token.startswith("ax_"):
            sql += "credential=?"
            args = (fingerprint(token),)
        elif self.issuer and token.count(".") == 2:
            try:
                decoded = jwt.decode_complete(
                    token,
                    self.key,
                    algorithms=["RS256"],
                    issuer=self.issuer,
                    audience=self.resource,
                    options={
                        "require": ["exp", "iat", "iss", "sub", "client_id", "aud", "jti"],
                        "strict_aud": True,
                    },
                )
                claims = decoded["payload"]
                if not all(
                    isinstance(claims.get(k), str) and claims[k]
                    for k in ("sub", "client_id", "jti")
                ):
                    return None
                if decoded["header"].get("typ") != "at+jwt" or not isinstance(
                    claims["client_id"], str
                ):
                    return None
            except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
                return None
            sql += "issuer=? AND subject=? AND client=?"
            args = (self.issuer, claims["sub"], claims["client_id"])
        else:
            return None
        with self.db() as db:
            row = db.execute(sql, (now, *args)).fetchone()
        home = self.home(token) if row and cookie else None
        return (
            Principal(*row, home.name if home and home.account != row[0] else None) if row else None
        )

    def login(self, token):
        person = self.verify(token) if token.startswith("ax_") else None
        if not person:
            return None
        now = int(time.time())
        session = secrets.token_urlsafe(32)
        with self.db() as db:
            if db.execute("SELECT agent FROM member WHERE account=?", (person.account,)).fetchone()[
                0
            ]:
                raise AgentCode("This code is for an agent. Use your own sign-in code.")
            db.execute("DELETE FROM session WHERE expires<=?", (now,))
            db.execute(
                "INSERT INTO session VALUES (?,?,?)",
                (fingerprint(session), person.account, now + 28800),
            )
            db.execute(
                "INSERT INTO journal(at,account,action) VALUES(?,?,'login')", (now, person.account)
            )
        return session

    def home(self, session):
        """The person who entered a code for this browser, whoever it acts as now."""
        sql = (
            "SELECT account,name FROM member WHERE revoked IS NULL AND expires>? AND account="
            "(SELECT COALESCE(home,session.account) FROM session LEFT JOIN switched "
            "USING(credential) WHERE credential=? AND session.expires>?)"
        )
        now = int(time.time())
        with self.db() as db:
            row = db.execute(sql, (now, fingerprint(session), now)).fetchone()
        return Principal(*row) if row else None

    def switch(self, session, name, allowed):
        """Act as one of the allowed people, or return to your own account."""
        home = self.home(session)
        if not home or (name != home.name and name not in allowed):
            raise ValueError("Choose someone from the list.")
        now = int(time.time())
        account = home.account
        if name != home.name:
            with self.db() as db:
                row = db.execute(
                    "SELECT account FROM member WHERE name=? AND revoked IS NULL AND expires>?",
                    (name, now + 28800),
                ).fetchone()
            # The new code is discarded, so this account is reachable only by switching.
            account = row[0] if row else self.grant(name)[0]
        with self.db() as db:
            key = fingerprint(session)
            db.execute(
                "INSERT INTO switched VALUES(?,?) ON CONFLICT(credential) DO NOTHING",
                (key, home.account),
            )
            db.execute("UPDATE session SET account=? WHERE credential=?", (account, key))
            db.execute(
                "INSERT INTO journal(at,account,action) VALUES(?,?,?)",
                (now, home.account, "switched to " + name),
            )

    def record(self, action, account=None):
        with self.db() as db:
            db.execute(
                "INSERT INTO journal(at,account,action) VALUES(?,?,?)",
                (int(time.time()), account, action),
            )

    def logout(self, session):
        with self.db() as db:
            db.execute(
                "INSERT INTO journal(at,account,action) SELECT ?,account,'logout' "
                "FROM session WHERE credential=?",
                (int(time.time()), fingerprint(session)),
            )
            for table in ("session", "switched"):
                db.execute(f"DELETE FROM {table} WHERE credential=?", (fingerprint(session),))

    def list(self, events=False):
        with self.db() as db:
            query = (
                "SELECT seq,at,journal.account,name,action "
                "FROM journal LEFT JOIN member USING(account) ORDER BY seq"
                if events
                else "SELECT account,name,expires,revoked FROM member ORDER BY "
                "(SELECT MIN(seq) FROM journal WHERE journal.account=member.account), account"
            )
            rows = db.execute(query)
            columns = [item[0] for item in rows.description]
            return [dict(zip(columns, row, strict=True)) for row in rows]


def issue(access, name, path, **options):
    if not path:
        return access.grant(name, **options)[0]
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as out:
        account, token = access.grant(name, **options)
        out.write(token + "\n")
    return account
