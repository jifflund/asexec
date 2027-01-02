"""Gateway persistence checks. Set ASEXEC_TEST_DATABASE_URL to a disposable PostgreSQL DB."""

import json
import os
import secrets
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import pytest

pytest.importorskip("mcp")
import psycopg
from starlette.testclient import TestClient

from asexec import keys
from asexec.canonical import serialize_canonical
from examples.dashboard import onboard, pg_restore, storage, team
from examples.dashboard.access import Access, AgentCode, fingerprint
from examples.google_docs_demo.policy import RuleError

ORIGIN = "https://workspace.example"
EMPTY = serialize_canonical(dict(keys=[], runs=[], jobs={}, revision=0, demoPeople=[]))


@pytest.fixture(params=["sqlite", "postgres"])
def database(request, monkeypatch, tmp_path):
    """Use a new schema per test. Never reset tables in an existing schema."""
    monkeypatch.setenv("ASEXEC_ENROLLMENT", "1")
    monkeypatch.delenv("ASEXEC_DATABASE_URL", raising=False)
    monkeypatch.delenv("ASEXEC_DATABASE_URL_FILE", raising=False)
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    config = dict(provider=request.param)
    if request.param == "sqlite":
        storage.initialize(root, config, EMPTY)
        yield root
        return
    url = os.environ.get("ASEXEC_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set ASEXEC_TEST_DATABASE_URL to run PostgreSQL integration tests.")
    schema = "asexec_test_" + uuid.uuid4().hex
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            options = urlencode({"options": f"-csearch_path={schema}"})
            private = tmp_path / "database-url"
            private.write_text(url + ("&" if "?" in url else "?") + options + "\n")
            private.chmod(0o600)
            monkeypatch.setenv("ASEXEC_DATABASE_URL_FILE", str(private))
            storage.initialize(root, config, EMPTY)
            assert json.loads((root / "storage.json").read_bytes()) == config
            yield root
            assert not list(root.glob("*.sqlite*"))
            assert not (root / "storage.key").exists()
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def test_postgres_never_falls_back_to_local_state(tmp_path, monkeypatch):
    monkeypatch.delenv("ASEXEC_DATABASE_URL", raising=False)
    monkeypatch.delenv("ASEXEC_DATABASE_URL_FILE", raising=False)
    config = dict(provider="postgres")
    (tmp_path / "storage.json").write_bytes(serialize_canonical(config))
    with pytest.raises(ValueError, match="ASEXEC_DATABASE_URL"):
        storage.connect(tmp_path, config)
    with pytest.raises(ValueError, match="ASEXEC_DATABASE_URL"):
        Access(tmp_path)
    monkeypatch.setenv("ASEXEC_DATABASE_URL_FILE", str(tmp_path / "storage.json"))
    with pytest.raises(ValueError, match="PostgreSQL connection URL"):
        Access(tmp_path)
    monkeypatch.setenv("ASEXEC_DATABASE_URL", "postgresql://localhost/db")
    with pytest.raises(ValueError, match="exactly one"):
        Access(tmp_path)
    assert not list(tmp_path.glob("*.sqlite*"))


def test_atomic_enrollment_and_conflicting_writers(database):
    gateway = team.Gateway(database, ORIGIN)
    access = gateway.access
    store = gateway.board.storage
    with pytest.raises(ValueError, match="stop"):
        with access.atomic():
            _, token = access.grant("Tester")
            assert access.login(token)
            with gateway.board.transaction() as state:
                state["claimed"] = True
            raise ValueError("stop")
    assert store.read() == (1, EMPTY)
    assert not access.list() and not access.list(events=True)
    assert not access.verify(token)
    with access.db() as db:
        assert db.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 0

    def claim(i):
        with access.atomic():
            if access.list():
                return False
            access.grant(f"Tester {i}")
            with gateway.board.transaction() as state:
                state["claimed"] = True
            return True

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(claim, range(5))) == 1
    assert len(access.list()) == len(access.list(events=True)) == 1
    version, raw = store.read()
    assert version == 2 and json.loads(raw)["claimed"]

    def writer(i):
        try:
            store.write(version, serialize_canonical(dict(json.loads(raw), winner=i)))
            return True
        except storage.Conflict:
            return False

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(writer, range(5))) == 1
    assert store.read()[0] == 3
    with pytest.raises(storage.Conflict):
        store.write(None, EMPTY)


def test_persistent_import_queue(database):
    gateway = team.Gateway(database, ORIGIN)
    owner = gateway.access.grant("Tester")[0]
    job = dict(
        channel="MCP",
        owner=owner,
        via=None,
        began=time.time(),
        action=dict(kind="addPlan", title="TEST resume", operationId="abc", source="C1 Stop."),
    )
    gateway.jobs.note("abc", job=job)
    restarted = team.Gateway(database, ORIGIN)
    assert restarted.jobs.cut[0]["began"] == job["began"]
    assert restarted.jobs.cut[0]["owner"] == owner
    restarted.jobs.note("abc", error="Interrupted")
    failed = team.Gateway(database, ORIGIN)
    assert not failed.jobs.cut and "abc" in failed.jobs.jobs
    failed.jobs.note("abc", job=job)
    assert len(team.Gateway(database, ORIGIN).jobs.cut) == 1
    failed.jobs.note("abc")
    assert not team.Gateway(database, ORIGIN).jobs.jobs


def device():
    public = keys.generate()[1]
    return dict(alg="ed25519", version=1, keyid=keys.derive_keyid(public), public_key=public.hex())


def owner(gateway):
    enrollment = gateway.enrollment
    token = enrollment.bootstrap()
    file = device()
    data = dict(name="Tester", title="Lead", token=token, file=file)
    cookie = enrollment.enroll(data, False)
    person = gateway.access.verify(cookie, cookie=True)
    code = "ax_" + secrets.token_urlsafe(32)
    enrollment.agent(person, fingerprint(code))
    return person, cookie, code, file


def call(client, code, tool, **arguments):
    headers = {"Authorization": "Bearer " + code, "Accept": "application/json, text/event-stream"}
    rpc = dict(
        jsonrpc="2.0", id=1, method="tools/call", params=dict(name=tool, arguments=arguments)
    )
    result = client.post("/mcp", headers=headers, json=rpc).json()["result"]
    assert not result.get("isError"), result
    return result["structuredContent"]


def test_mcp_persists_across_gateway_replacement(database):
    gateway = team.Gateway(database, ORIGIN)
    access = gateway.access
    assert not access.list()
    person, cookie, code, _ = owner(gateway)
    account = person.account
    agent = access.verify(code).account
    with pytest.raises(AgentCode):
        access.login(code)
    with access.db() as db:
        assert db.execute("SELECT credential FROM member WHERE account=?", (agent,)).fetchone() == (
            fingerprint(code),
        )
        assert db.execute("SELECT credential FROM session").fetchone() == (fingerprint(cookie),)
    action = dict(
        kind="snapshot",
        title="TEST replica",
        operationId="create",
        source="C1 Use a replica.",
        promises=[dict(text="Use a replica.", phase="approval", names=["Tester"], clauses=["C1"])],
    )
    with TestClient(gateway.app(), base_url=ORIGIN) as client:
        assert client.post("/mcp", json={}).status_code == 401
        assert call(client, code, "create_experiment", action=action)["saved"]
    config = json.loads((database / "storage.json").read_bytes())
    if config["provider"] == "postgres":
        database = database.parent / "replacement"
        database.mkdir(mode=0o700)
        storage.initialize(database, config, EMPTY, attach=True)
    restarted = team.Gateway(database, ORIGIN)
    assert restarted.access.verify(cookie, cookie=True).account == account
    with TestClient(restarted.app(), base_url=ORIGIN) as client:
        client.cookies.set(restarted.cookie, cookie)
        runs = client.get("/board").json()["runs"]
        assert len(runs) == 1 and runs[0]["sourceText"] == action["source"]
        assert call(client, code, "list_experiments")["experiments"][0]["title"] == action["title"]
        restarted.access.revoke(agent)
        headers = {"Authorization": "Bearer " + code}
        response = client.post("/mcp", headers=headers, json={})
        assert response.status_code == 401
        restarted.access.revoke(account)
        assert client.get("/board").status_code == 401
    events = Access(database).list(events=True)
    assert sum(e["action"] == "revoke" for e in events) == 2
    assert code not in json.dumps(events) and cookie not in json.dumps(events)


def test_separate_grants_never_inherit_device_access(database):
    gateway = team.Gateway(database, ORIGIN)
    device_owner, _, code, _ = owner(gateway)
    access = gateway.access
    enrollment = gateway.enrollment
    agent = access.verify(code)
    assert enrollment.valid(agent) and enrollment.owner(agent)
    with pytest.raises(RuleError):
        enrollment.agent(agent, fingerprint("bad"))
    with TestClient(gateway.app(), base_url=ORIGIN) as client:
        for agent_only in (True, False):
            _, other = access.grant(device_owner.name, agent=agent_only)
            separate = access.verify(other)
            assert not enrollment.valid(separate) and not enrollment.owner(separate)
            with pytest.raises(RuleError):
                enrollment.agent(separate, fingerprint("bad"))
            headers = {"Authorization": "Bearer " + other}
            response = client.post("/mcp", headers=headers, json={})
            assert response.status_code == 401
        new_code = "ax_" + secrets.token_urlsafe(32)
        enrollment.agent(device_owner, fingerprint(new_code))
        assert not enrollment.valid(agent) and not access.verify(code)
        assert enrollment.owner(access.verify(new_code))
        access.revoke(device_owner.account)
        assert not enrollment.valid(access.verify(new_code))
        headers = {"Authorization": "Bearer " + new_code}
        response = client.post("/mcp", headers=headers, json={})
        assert response.status_code == 401


def test_private_invitation_audit(database, monkeypatch):
    gateway = team.Gateway(database, ORIGIN)
    person, cookie, code, _ = owner(gateway)
    mailbox = []
    monkeypatch.setattr(onboard, "deliver", lambda email, link: mailbox.append(link))
    invite = dict(
        name="Alex", title="Reviewer", email="alex@example.invalid", operationId=uuid.uuid4().hex
    )
    with TestClient(gateway.app(), base_url=ORIGIN) as client:
        for _ in range(2):
            assert call(client, code, "invite_person", **invite)["sent"]
        assert len(mailbox) == 1
        client.cookies.set(gateway.cookie, cookie)
        for expected in (200, 400):
            response = client.post(
                "/cancel", headers={"origin": ORIGIN}, json={"id": invite["operationId"]}
            )
            assert response.status_code == expected
        browser = client.get("/audit").json()
        agent = call(client, code, "export_audit")["entries"]
    assert browser == agent
    events = [entry for entry in browser if entry["kind"] in ("invite", "cancelInvitation")]
    assert events == gateway.enrollment.audit()
    assert [(e["kind"], e["channel"], e["actor"]) for e in events] == [
        ("invite", "MCP", person.name),
        ("cancelInvitation", "team browser", person.name),
    ]
    private = [invite["email"], invite["operationId"], cookie, code, mailbox[0].split("#")[1]]
    if url_file := os.getenv("ASEXEC_DATABASE_URL_FILE"):
        private.append(urlsplit(Path(url_file).read_text()).password)
    serialized = json.dumps([browser, gateway.access.list(events=True)])
    assert not any(secret and secret in serialized for secret in private)


def test_invitation_transaction(database, monkeypatch):
    gateway = team.Gateway(database, ORIGIN)
    person, _, _, owner_file = owner(gateway)
    enrollment = gateway.enrollment
    messages = []
    args = ("Alex", "Reviewer", "alex@example.invalid", "invite1")

    def failure(*args):
        raise OSError("SMTP down")

    monkeypatch.setattr(onboard, "deliver", failure)
    with pytest.raises(RuleError, match="Mail delivery"):
        enrollment.invite(person, *args)
    assert enrollment.invitations(person)["invitations"] == []
    monkeypatch.setattr(onboard, "deliver", lambda email, link: messages.append(link))
    assert enrollment.invite(person, *args)["sent"]
    assert enrollment.invite(person, *args)["sent"]
    assert len(messages) == 1
    token = messages[0].split("#")[1]
    pending = dict(name=args[0], title=args[1], token=token, file=device())
    before = gateway.board.raw()
    with pytest.raises(RuleError):
        enrollment.enroll(pending | dict(file=owner_file), False)
    assert gateway.board.raw() == before and len(gateway.access.list()) == 2
    restarted = team.Gateway(database, ORIGIN)
    with restarted.access.db() as db:
        assert db.execute("SELECT digest FROM invitation WHERE owner=0").fetchone() == (
            fingerprint(token),
        )
    again = restarted.enrollment
    with pytest.raises(RuleError):
        again.enroll(pending | dict(name="New administrator"), False)
    assert again.enroll(pending, True)["name"] == args[0]

    def redeem(_):
        try:
            return again.enroll(pending, False)
        except RuleError:
            return None

    with ThreadPoolExecutor(max_workers=5) as pool:
        accepted = [x for x in pool.map(redeem, range(5)) if x]
    assert len(accepted) == 1
    guest = restarted.access.verify(accepted[0], cookie=True)
    assert guest.name == args[0] and not again.owner(guest)
    assert len(restarted.access.list()) == 3
    helper = "ax_" + secrets.token_urlsafe(32)
    again.agent(guest, fingerprint(helper))
    assert restarted.access.verify(helper).name == guest.name
    with pytest.raises(RuleError):
        again.invite(guest, "Kai", "Reviewer", "kai@example.invalid", "invite2")
    with pytest.raises(RuleError):
        again.invite(person, "ALEX", "Owner", "someone@example.invalid", "invite2")
    with pytest.raises(RuleError):
        again.invite(person, "Kai", "Reviewer", "ALEX@EXAMPLE.INVALID", "invite2")
    again.invite(person, "Kai", "Reviewer", "kai@example.invalid", "invite2")
    token2 = messages[-1].split("#")[1]
    again.cancel(person, "invite2")
    with pytest.raises(RuleError):
        again.enroll(dict(token=token2), True)
    again.invite(person, "Kai", "Reviewer", "kai@example.invalid", "invite3")
    token3 = messages[-1].split("#")[1]
    with restarted.access.db() as db:
        db.execute("UPDATE invitation SET expires=0 WHERE id='invite3'")
    with pytest.raises(RuleError):
        again.enroll(dict(token=token3), True)
    delete = dict(
        kind="deletePerson",
        operationId="remove",
        keyid=pending["file"]["keyid"],
        revision=1,
        status="Approved",
    )
    with pytest.raises(RuleError):
        restarted.change(guest, delete, "team browser")
    restarted.change(person, delete, "team browser")
    assert not restarted.access.verify(accepted[0], cookie=True)
    assert not restarted.access.verify(helper)
    assert [p["name"] for p in restarted.board.view()["people"]] == [person.name]
    with pytest.raises(RuleError):
        again.agent(guest, fingerprint("replacement"))


@pytest.mark.parametrize("database", ["postgres"], indirect=True)
def test_restore_quarantine(database, monkeypatch):
    gateway = team.Gateway(database, ORIGIN)
    person, cookie, code, owner_file = owner(gateway)
    enrollment = gateway.enrollment
    mailbox = []
    monkeypatch.setattr(onboard, "deliver", lambda email, link: mailbox.append(link.split("#")[1]))
    enrollment.invite(person, "Alex", "Reviewer", "alex@example.invalid", "one")
    enrollment.invite(person, "Kai", "Reviewer", "kai@example.invalid", "two")
    guest_file = device()
    guest = enrollment.enroll(
        dict(token=mailbox[0], name="Alex", title="Reviewer", file=guest_file), False
    )
    enrollment.signin(dict(keyid=owner_file["keyid"]), True)
    with gateway.access.db() as db:
        db.execute("DELETE FROM gateway_activation")  # pg_dump omits this table's data.
    with pytest.raises(ValueError, match="quarantined"):
        team.Gateway(database, ORIGIN)
    with pytest.raises(RuleError, match="fingerprint mismatch"):
        pg_restore.activate(guest_file["keyid"])
    with pytest.raises(ValueError, match="quarantined"):
        Access(database)
    pg_restore.activate(owner_file["keyid"])
    with pytest.raises(RuleError, match="quarantined"):
        pg_restore.activate(owner_file["keyid"])
    restored = team.Gateway(database, ORIGIN)
    assert not restored.access.verify(cookie, cookie=True)
    assert not restored.access.verify(guest, cookie=True)
    assert not restored.access.verify(code)
    assert restored.enrollment.owner(person)
    assert [p["name"] for p in restored.board.view()["people"]] == ["Tester"]
    with pytest.raises(RuleError):
        restored.enrollment.enroll(dict(token=mailbox[1]), True)
    with restored.access.db() as db:
        assert db.execute("SELECT account FROM member WHERE revoked IS NULL").fetchall() == [
            (person.account,)
        ]
        for table in ("challenge", "session", "switched"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone()
    restored.enrollment.invite(person, "Alex", "Reviewer", "alex@example.invalid", "three")


def test_enrolled_owner_cannot_bypass_device_authorization(database):
    gateway = team.Gateway(database, ORIGIN)
    person, cookie, code, key = owner(gateway)
    with TestClient(gateway.app(), base_url=ORIGIN) as client:
        headers = {
            "Authorization": "Bearer " + code,
            "Accept": "application/json, text/event-stream",
        }
        assert client.get("/board", headers=headers).status_code == 401
        client.cookies.set(gateway.cookie, cookie)
        rpc = dict(jsonrpc="2.0", id=1, method="tools/list")
        assert client.post("/mcp", json=rpc).status_code == 401
        result = client.post("/mcp", headers=headers, json=rpc).json()["result"]
        tools = {tool["name"]: tool for tool in result["tools"]}
        assert {"invite_person", "cancel_invitation", "list_invitations"} <= tools.keys()
        assert "fakeChoice" not in json.dumps(tools)
        assert "forSigner" not in json.dumps(tools["submit_signature"]["inputSchema"])
        assert "publish" not in json.dumps(tools["manage_experiment"]["inputSchema"])
        assert "upload" not in json.dumps(tools["manage_people"]["inputSchema"])
        browser = {"Origin": ORIGIN, "X-AsExec": "dashboard"}
        for path in ("/login", "/switch"):
            assert client.post(path, headers=browser, json={}).status_code == 404
        for action in (
            dict(kind="decide", fakeChoice={}),
            dict(kind="decide", forSigner="Somebody", administrator=True),
            dict(kind="upload", name="Another", file=device(), title="Lead", revision=0),
            dict(kind="deletePerson", keyid=key["keyid"], status="Approved", revision=1),
        ):
            action["operationId"] = uuid.uuid4().hex
            assert client.post("/board", headers=browser, json=action).status_code == 409
        assert gateway.enrollment.valid(person)
        assert [p["keyid"] for p in call(client, code, "list_people")["people"]] == [key["keyid"]]
        # Origin and Host are checked before processing or rotating credentials.
        for override in ({"Origin": "https://elsewhere.invalid"}, {"Host": "elsewhere.invalid"}):
            assert client.post("/agent", headers=browser | override, json={}).status_code == 403
        fresh = "ax_" + secrets.token_urlsafe(32)
        assert client.post(
            "/agent", headers=browser, json={"fingerprint": fingerprint(fresh)}
        ).is_success
        assert client.post("/mcp", headers=headers, json=rpc).status_code == 401
        assert call(client, fresh, "list_people")["people"]
