"""Activate an isolated PostgreSQL restore for its independently verified owner only."""

import argparse
import json
import secrets
import tempfile
import time
from pathlib import Path

from asexec import keys
from examples.google_docs_demo import records
from examples.google_docs_demo.policy import RuleError, require

from . import board, pg, storage


def activate(expected):
    url = pg.database_url()
    now = int(time.time())
    with pg.connect(url) as db, storage.enrollment(url, db), tempfile.TemporaryDirectory() as tmp:
        db.execute("LOCK TABLE gateway_activation IN ACCESS EXCLUSIVE MODE")
        require(
            not db.execute("SELECT 1 FROM gateway_activation").fetchone(),
            "Only a quarantined restore can be activated.",
        )
        owners = db.execute(
            "SELECT m.account,m.name,d.keyid,d.public_key FROM member m "
            "JOIN device d USING(account)"
            " WHERE d.owner=1 AND m.revoked IS NULL AND m.expires>? AND m.agent IS NULL"
            " AND m.subject IS NULL",
            (now,),
        ).fetchall()
        require(len(owners) == 1, "Expected one active owner device.")
        account, name, keyid, public = owners[0]
        require(
            expected == keyid == keys.derive_keyid(bytes.fromhex(public)),
            "Owner fingerprint mismatch.",
        )
        # Visible only inside this transaction until all old access has been removed.
        db.execute("INSERT INTO gateway_activation VALUES(1)")
        root = Path(tmp)
        records.save(root / "storage.json", {"provider": "postgres"})
        register = board.Board(root)
        state = json.loads(register.raw())
        profiles = board.profiles(state)
        require(
            not state.get("demoPeople")
            and any(
                p["owner"] == account
                and p["name"] == name
                and p["keyid"] == keyid
                and p["public_key"] == public
                and p["status"] == "Approved"
                for p in profiles
            ),
            "Owner device and current approved profile must match.",
        )
        for person in profiles:
            if person["owner"] != account:
                register.execute(
                    dict(
                        kind="deletePerson",
                        keyid=person["keyid"],
                        revision=person["revision"],
                        status=person["status"],
                    ),
                    "Offline restore",
                    admin=True,
                )
        # Preserve audit records and IDs, but never trust a pre-restore login.
        db.execute(
            "UPDATE member SET revoked=? WHERE account<>? AND revoked IS NULL", (now, account)
        )
        db.execute(
            "UPDATE member SET credential=? WHERE account=?", (secrets.token_hex(32), account)
        )
        db.execute("UPDATE invitation SET status='cancelled' WHERE status='pending'")
        db.execute("UPDATE invitation SET status='removed' WHERE owner=0 AND status='accepted'")
        for table in ("session", "switched", "challenge"):
            db.execute(f"DELETE FROM {table}")
        db.execute("UPDATE import SET error='Interrupted by restore' WHERE error IS NULL")
        db.execute(
            "INSERT INTO journal(at,account,action) VALUES(?,?,'restore: owner device only')",
            (now, account),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-key-id", required=True)
    args = parser.parse_args()
    try:
        activate(args.owner_key_id)
    except RuleError as exc:
        parser.error(str(exc))
    print("Activated only the verified owner device. Sign in and invite current members again.")
