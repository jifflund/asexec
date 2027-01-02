"""Clean owner Playwright and MCP check. Use --sqlite, or pipe the Docker owner URL on stdin.

Run only against a disposable, newly initialized deployment with the model disabled.
The browser, downloads and keys live in temporary storage for the duration of the test.
"""

import argparse
import asyncio
import base64
import hashlib
import os
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from playwright.async_api import async_playwright

from asexec import keys
from examples.dashboard.sign import sign

PLAN = "\nReview the launch checklist before proceeding.\nRetain this second line verbatim."
OWNER = "Workspace Owner"


@contextmanager
def fresh_gateway():
    from examples.dashboard.team import Gateway

    os.environ["ASEXEC_ENROLLMENT"] = "1"
    os.environ.pop("ASEXEC_REVIEWER", None)
    with tempfile.TemporaryDirectory() as folder:
        workspace = Path(folder) / "board"
        cmd = [sys.executable, "-m", "examples.dashboard.team", "--workspace", str(workspace)]
        subprocess.run([*cmd, "init"], check=True, stdout=subprocess.DEVNULL)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        gateway = Gateway(workspace, origin)
        register = gateway.board.view()
        assert not register["runs"] and not register["people"] and not register["demoPeople"]
        token = gateway.enrollment.bootstrap()
        with subprocess.Popen(
            [*cmd, "serve", "--port", str(port)], stdout=subprocess.DEVNULL
        ) as server:
            try:
                with httpx.Client(trust_env=False) as client:
                    for _ in range(100):
                        assert server.poll() is None
                        try:
                            client.get(origin).raise_for_status()
                            break
                        except httpx.ConnectError:
                            time.sleep(0.1)
                    else:
                        raise TimeoutError("Local enrollment gateway did not start")
                yield origin + "/join#" + token
            finally:
                server.terminate()


async def download(page, selector):
    async with page.expect_download() as expected:
        await page.click(selector)
    path = await (await expected.value).path()
    path.chmod(0o600)
    return path


async def onboard(page, link):
    await page.goto(link)
    await page.locator("#claim").wait_for()
    assert "#" not in page.url
    assert not re.search("Pat Example|Fake CEO", await page.content())
    await page.fill("#name", OWNER)
    await page.fill("#title", "Lead")
    async with page.expect_response("**/enroll") as reply:
        await page.click("#claim")
    response = await reply.value
    assert response.ok, (await response.json()).get("error")
    assert "private_key" not in response.request.post_data
    await page.locator("#newDoc").wait_for()
    assert not re.search("Pat Example|Fake CEO", await page.content())
    assert not await page.is_visible("#admin")
    assert await page.inner_text("#who") == OWNER + " · Sign out"
    await page.click("#people")
    await page.locator("tr[data-id]").first.wait_for()
    assert await page.locator("tr[data-id]").count() == 1
    assert not await page.locator("#uploadKey,#newPair,#enroll").count()
    assert not await page.get_by_text("Fake", exact=False).count()
    await page.click("tr[data-id]")
    assert not await page.locator("#deletePerson,#replaceKey").count()
    await page.click("#editPerson")
    assert await page.locator("#personName").get_attribute("readonly") is not None
    await page.fill("#personTitle", "Review lead")
    await page.click("#save")
    await page.locator("tr[data-id]", has_text="Review lead").wait_for()
    await page.click("#agent")
    key_path = await download(page, "#backupKey")
    _, public = keys.load_signing_key(str(key_path))
    assert await page.locator("tr[data-id]").get_attribute("data-id") == public.hex()
    async with page.expect_response("**/agent") as response:
        token = (await download(page, "#agentToken")).read_text()
    assert re.fullmatch(r"ax_[A-Za-z0-9_-]{43}", token)
    assert (await response.value).request.post_data_json == {
        "fingerprint": hashlib.sha256(token.encode()).hexdigest()
    }
    await page.click("#done")
    await page.click("#home")
    return key_path, token


async def approval(page):
    await page.click("#newDoc")
    await page.fill("#docName", "First plan")
    await page.fill("#docURL", PLAN)
    await page.click("#extractPlan")
    await page.locator("#manualPreview", has_text="Line 2").wait_for()
    await page.click("#extractPlan")
    await page.locator('tr[data-id="P1"]').wait_for()
    await page.click("#nextTask")
    await page.locator("#requestBatch,#approveOne").first.wait_for()
    if await page.is_visible("#requestBatch"):
        await page.click("#requestBatch")
    await page.locator("#approveOne").wait_for()
    assert not await page.is_visible("#chooseKey")
    await page.click("#approveOne")
    await page.locator("#nextTask", has_text="Record completed run").wait_for()
    assert await page.evaluate("active.rows[0].signers[0].status") == "approved"
    await page.reload()
    await page.locator("#nextTask", has_text="Record completed run").wait_for()
    assert await page.evaluate("active.rows[0].signers[0].status") == "approved"
    assert await page.evaluate("active.sourceText") == PLAN
    await page.click("#add")
    assert await page.input_value("#names") == OWNER
    await page.fill("#promiseTitle", "Archive plan")
    await page.fill("#text", "Retain this second line verbatim.")
    await page.fill("#need", "Archive receipt")
    await page.fill("#clauses", "L3")
    await page.click("#save")
    await page.locator("#nextTask", has_text="Sign 1 promise").click()
    await page.click("#approveOne")
    await page.locator("#nextTask", has_text="Record evidence").wait_for()
    if await page.is_visible("#drawer"):
        await page.keyboard.press("Escape")
    await page.click("#nextTask")
    await page.select_option("#outcomeP2", "fulfilled")
    note = "Archive receipt 004 contains the complete second line, verified at 15:00 UTC."
    await page.fill("#noteP2", note)
    await page.click("#requestBatch")
    await page.click("#approveOne")
    await page.locator("#nextTask", has_text="Record completed run").wait_for()
    assert await page.evaluate("active.rows[1].note") == note
    assert await page.evaluate("active.rows[1].signers[0].result")
    await page.reload()
    await page.locator("#nextTask", has_text="Record completed run").wait_for()
    return await page.evaluate("active.id")


def persist(path, key, token):
    if path:
        path.mkdir(mode=0o700, exist_ok=True)
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise ValueError("Select a private output folder.")
        for filename, blob in (("key.json", key.read_bytes()), ("token", token.encode())):
            with (path / filename).open("xb") as out:
                out.write(blob)


async def mailbox_link(mailpit, origin, email):
    async with httpx.AsyncClient(base_url=mailpit, trust_env=False) as mailbox:
        for _ in range(30):
            messages = (await mailbox.get("/api/v1/messages")).raise_for_status().json()["messages"]
            matches = [item for item in messages if [to["Address"] for to in item["To"]] == [email]]
            if matches:
                (message,) = matches
                assert message["Subject"] == "Invitation to join AsExec"
                body = (
                    (await mailbox.get("/api/v1/message/" + message["ID"]))
                    .raise_for_status()
                    .json()["Text"]
                )
                assert "24 hours" in body and "ax_" not in body
                (url,) = re.findall(r"https://\S+", body)
                assert url.startswith(origin + "/join#")
                return url
            await asyncio.sleep(0.2)
        raise AssertionError("Invitation did not arrive in the test inbox")


async def ui_invite(page, invite):
    await page.click("#invite")
    await page.fill("#inviteName", invite["name"])
    await page.fill("#inviteTitle", invite["title"])
    await page.fill("#inviteEmail", invite["email"])
    async with page.expect_response("**/invite") as response:
        await page.click("#sendInvite")
    reply = await response.value
    assert reply.ok, (await reply.json()).get("error")
    await page.locator("#pendingInvites", has_text=invite["email"]).wait_for()


async def team_smoke(browser, page, session, origin, options):
    async def call(tool, **data):
        response = await session.call_tool(tool, data)
        assert not response.isError, tool
        return response.structuredContent

    def invitation(name, title):
        return dict(name=name, title=title, email=uuid.uuid4().hex + "@example.invalid")

    await page.click("#people")
    cancel = invitation("Cancelled member", "Assistant")
    await ui_invite(page, cancel)
    dead_link = await mailbox_link(options.mailpit, origin, cancel["email"])
    await page.get_by_role("button", name="Cancel invitation").click()
    await page.locator("#pendingInvites p").wait_for(state="detached")
    invalid = await browser.new_page()
    invalid.set_default_timeout(6000)
    await invalid.goto(dead_link)
    await invalid.locator("#message", has_text="invalid").wait_for()
    await invalid.close()
    await page.click("#cancel")
    print("PASS owner cancels an invitation and its email link no longer opens enrollment")
    first, second = (
        invitation("Review member", "Reviewer"),
        invitation("Run member", "Lead operator"),
    )
    await ui_invite(page, first)
    await page.click("#cancel")
    op = uuid.uuid4().hex
    for _ in range(2):
        result = await call("invite_person", **second, operationId=op)
        assert result["sent"]
    for duplicate in (
        dict(first, name=first["name"].upper()),
        dict(first, name="Other member", email=first["email"].upper()),
    ):
        refused = await session.call_tool(
            "invite_person", dict(**duplicate, operationId=uuid.uuid4().hex)
        )
        assert refused.isError
    pending = (await call("list_invitations"))["invitations"]
    assert {invite["name"] for invite in pending} == {first["name"], second["name"]}
    assert len((await call("list_people"))["people"]) == 1
    participants = []
    for invite in (first, second):
        link = await mailbox_link(options.mailpit, origin, invite["email"])
        guest = await browser.new_page()
        guest.set_default_timeout(8000)
        await guest.goto(link)
        await guest.locator("#claim").wait_for()
        assert await guest.input_value("#name") == invite["name"]
        assert await guest.input_value("#title") == invite["title"]
        assert not await guest.locator("#name").is_editable()
        assert not await guest.locator("#title").is_editable()
        assert len((await call("list_people"))["people"]) == 1 + len(participants)
        await guest.click("#claim")
        await guest.locator("tr[data-id]", has_text="First plan").wait_for()
        await guest.click("#people")
        await guest.locator("tr[data-id]", has_text=invite["name"]).wait_for()
        assert not await guest.locator("#invite,#enroll").count()
        assert not await guest.is_visible("#admin")
        denied = await guest.evaluate(
            """async (data) => {
                try { await api(data, "/invite"); return false; }
                catch (error) { return error.message.includes("owner"); }
            }""",
            dict(**cancel, operationId=uuid.uuid4().hex),
        )
        assert denied
        await guest.locator("tr[data-id]", has_text=OWNER).click()
        await guest.locator("#copyPublic").wait_for()
        assert not await guest.locator("#editPerson,#deletePerson,#replaceKey").count()
        await guest.keyboard.press("Escape")
        await guest.click("#agent")
        private = await download(guest, "#backupKey")
        member_token = (await download(guest, "#agentToken")).read_text()
        if options.save_to:
            folder = "ui-member" if invite is first else "mcp-member"
            persist(options.save_to / folder, private, member_token)
        await guest.click("#done")
        members = (await call("list_people"))["people"]
        member = next(record for record in members if record["name"] == invite["name"])
        assert member["public_key"] == keys.load_signing_key(str(private))[1].hex()
        assert member["status"] == "Approved"
        async with (
            httpx.AsyncClient(
                headers={"Authorization": "Bearer " + member_token},
                trust_env=False,
                verify=options.verify,
            ) as client,
            streamable_http_client(origin + "/mcp", http_client=client) as (r, w, _),
            ClientSession(r, w) as member_session,
        ):
            await member_session.initialize()
            denied = await member_session.call_tool(
                "invite_person", dict(**cancel, operationId=uuid.uuid4().hex)
            )
            assert denied.isError
            visible = await member_session.call_tool("list_experiments")
            assert visible.structuredContent["experiments"][0]["title"] == "First plan"
        participants.append((guest, member_token))
    assert not (await call("list_invitations"))["invitations"]
    print("PASS UI and MCP invitations, mail delivery, acceptance, local keys and member access")
    disposable = invitation("Temporary member", "Assistant")
    await ui_invite(page, disposable)
    await page.click("#cancel")
    guest = await browser.new_page()
    guest.set_default_timeout(8000)
    await guest.goto(await mailbox_link(options.mailpit, origin, disposable["email"]))
    await guest.click("#claim")
    await guest.locator("#newDoc").wait_for()
    await guest.click("#people")
    await guest.click("#agent")
    old_token = (await download(guest, "#agentToken")).read_text()
    row = page.locator("tr[data-id]", has_text=disposable["name"])
    await row.click()
    await page.click("#deletePerson")
    await page.click("#save")
    await row.wait_for(state="detached")
    assert len((await call("list_people"))["people"]) == 3
    assert await guest.evaluate('fetch("/board").then(response => response.status)') == 401
    async with httpx.AsyncClient(trust_env=False, verify=options.verify) as client:
        response = await client.post(
            origin + "/mcp", headers={"Authorization": "Bearer " + old_token}, json={}
        )
        assert response.status_code == 401
    print("PASS owner removes member, invalidating both session and MCP access")


async def mcp_evidence(session, page, key):
    async def call(tool, **params):
        response = await session.call_tool(tool, params)
        assert not response.isError, (tool, response.content[0].text[:150])
        return response.structuredContent

    context = {}

    async def save(tool, kind, **fields):
        action = dict(kind=kind, operationId=uuid.uuid4().hex, **context, **fields)
        result = await call(tool, action=action)
        assert result["saved"]
        context.update(run=result["run"], revision=result["revision"])

    text = "Confirm the alert before launch."
    await save(
        "create_experiment",
        "snapshot",
        title="MCP evidence check",
        source=text,
        promises=[dict(text=text, phase="before", clauses=["L1"], names=[OWNER], need="Alert log")],
    )
    note = "The monitor recorded a 92 dB alert at 15:00 UTC."
    for kind in ["promise", "evidence"]:
        packet = await call("get_signing_packet", run=context["run"], promise="P1", kind=kind)
        assert packet["revision"] == context["revision"]
        assert text in packet["payload"]
        if kind == "evidence":
            assert note in packet["payload"]
        receipt = sign(packet["payload"], key, "approve")
        bad = dict(receipt, signature="00" * 64)
        rejected = await session.call_tool(
            "submit_signature",
            dict(
                action=dict(**context, kind="decide", operationId=uuid.uuid4().hex, decisions=[bad])
            ),
        )
        assert rejected.isError
        await save("submit_signature", "decide", decisions=[receipt])
        if kind == "promise":
            await save("submit_evidence", "result", id="P1", outcome="fulfilled", note=note)
    history = (await call("get_history", run=context["run"]))["events"]
    assert sum(e["kind"] == "decision" and e["channel"] == "MCP" for e in history) == 2
    await page.locator("tr[data-id]", has_text="MCP evidence check").click()
    await page.locator('tr[data-id="P1"]').wait_for()
    # The first listing can be the prior revision while the final signature
    # is in flight. Require the dashboard to converge without a manual reload.
    await page.locator("#nextTask", has_text="Record completed run").wait_for()
    row = await page.evaluate("active.rows[0]")
    assert row["note"] == note and row["signers"][0]["result"]
    await page.click("#home")
    print("PASS MCP snapshot, signed before-run promise, evidence, history and dashboard update")


async def exercise(link, options):
    options.verify = ssl.create_default_context(cafile=options.ca) if options.ca else True
    flags = []
    if options.ca:
        if not options.pin:
            from cryptography import x509
            from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

            cert = x509.load_pem_x509_certificate(options.ca.read_bytes())
            der = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
            options.pin = base64.b64encode(hashlib.sha256(der).digest()).decode()
        flags = ["--ignore-certificate-errors-spki-list=" + options.pin]
    origin = link.split("/join#")[0]
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(args=flags)
        page = await browser.new_page()
        page.set_default_timeout(12000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(exc.message))
        try:
            key_path, token = await onboard(page, link)
            persist(options.save_to, key_path, token)
            print("PASS owner, title, local key backup and agent enrollment")
            rid = await approval(page)
            print("PASS offline plan, local approval, before-run evidence signature and reload")
            await page.click("#who")
            await page.locator("#login button").click()
            await page.locator("#newDoc").wait_for()
            restored = await browser.new_page()
            restored.set_default_timeout(12000)
            await restored.goto(link)
            await restored.locator("#message", has_text="invalid").wait_for()
            assert not await restored.is_visible("#claim")
            await restored.set_input_files("#backup", key_path)
            await restored.locator("#newDoc").wait_for()
            assert await restored.inner_text("#who") == OWNER + " · Sign out"
            print("PASS single-use setup, local sign-in and backup restore")
            async with (
                httpx.AsyncClient(
                    headers={"Authorization": "Bearer " + token},
                    trust_env=False,
                    verify=options.verify,
                ) as client,
                streamable_http_client(origin + "/mcp", http_client=client) as (reader, writer, _),
                ClientSession(reader, writer) as session,
            ):
                await session.initialize()
                people = (await session.call_tool("list_people")).structuredContent["people"]
                assert [p["name"] for p in people] == [OWNER]
                assert people[0]["title"] == "Review lead"
                result = await session.call_tool("get_experiment", {"run": rid, "details": True})
                run = result.structuredContent
                assert run["sourceText"] == PLAN
                row, evidence = run["rows"]
                assert evidence["phase"] == "before" and evidence["signers"][0]["result"]
                assert row["phase"] == "approval"
                (signer,) = row["signers"]
                assert signer["name"] == OWNER and signer["status"] == "approved"
                print("PASS MCP reads owner, full plan and verified approval")
                await mcp_evidence(session, page, key_path)
                if options.team:
                    await team_smoke(browser, page, session, origin, options)
            assert not errors, errors
        except Exception:
            for selector in ["#error", "#message", "#nextTask", "#panelTitle", "#main .empty"]:
                if await page.is_visible(selector):
                    print(selector, (await page.inner_text(selector))[:140])
            print("Browser errors:", errors)
            raise
        finally:
            await browser.close()


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", action="store_true")
    parser.add_argument(
        "--team", action="store_true", help="Send test invitations to a local Mailpit relay"
    )
    parser.add_argument("--mailpit", default="http://127.0.0.1:18025")
    parser.add_argument("--ca", type=Path, help="Team TLS certificate or CA PEM")
    parser.add_argument("--pin", help="Base64 SPKI SHA-256 when different from CA")
    parser.add_argument("--save-to", type=Path, help="Keep owner credentials in a private folder")
    args = parser.parse_args()
    if args.sqlite:
        with fresh_gateway() as link:
            asyncio.run(exercise(link, args))
    else:
        match = re.search(r"https?://[^/\s]+/join#[A-Za-z0-9_-]+", sys.stdin.read())
        if not match:
            raise SystemExit("Pipe a fresh owner URL on stdin, or use --sqlite.")
        asyncio.run(exercise(match.group(), args))
