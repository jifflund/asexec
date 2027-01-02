"""Live smoke test. Run as a script with the team extra and Playwright Chromium."""

import asyncio
import json
import re
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from playwright.async_api import async_playwright

from asexec import keys
from examples.dashboard import board, team

LINK = "https://docs.google.com/document/d/test-document-1234567890/edit"


def serve_fixture():
    """Use the normal authenticated gateway with isolated document and model reads."""
    from test_board import model_response

    from examples.google_docs_demo import policy

    source = Path(sys.argv.pop(1))
    board.read_plan = lambda doc: source.read_text()

    def ask(*args, **kw):
        # The test holds or fails one draft by creating a file.
        while source.with_name("hold").exists():
            time.sleep(0.05)
        policy.require(not source.with_name("fail").exists(), "The agent is not signed in.")
        return model_response(*args, **kw)

    policy.ask = ask
    team.main()


async def keeps_what_is_typed(page, rid):
    """Back, Esc, an ended sign-in and a second window never wipe an open form."""
    kept = lambda: page.input_value("#reason")  # noqa: E731
    await page.evaluate("history.back()")
    await page.locator("#unsaved", has_text="Save or close this first").wait_for()
    assert await kept() == "Typed at once" and page.url.endswith("?run=" + rid)
    gone = lambda route: route.fulfill(status=401, body="{}")  # noqa: E731
    await page.route("**/status", gone)
    await page.locator("#signedOut", has_text="Your sign-in ended").wait_for()
    await page.unroute("**/status", gone)
    other = dict(revision=1, offline=False, name="Fake CTO", imports=[])
    await page.route("**/status", lambda route: route.fulfill(json=other))
    await page.locator("#switched", has_text="You are now Fake CTO").wait_for()
    await page.unroute("**/status")
    assert await kept() == "Typed at once"
    asked = []
    page.once("dialog", lambda d: (asked.append(d.type), asyncio.ensure_future(d.dismiss())))
    await page.evaluate("setTimeout(() => location.reload())")
    await page.wait_for_timeout(300)
    assert asked == ["beforeunload"] and await kept() == "Typed at once"
    await page.evaluate("$('unsaved').remove()")
    await page.press("#reason", "Escape")
    await page.locator("#unsaved", has_text="Press Esc again").wait_for()
    assert await kept() == "Typed at once"
    await page.press("#reason", "Escape")
    await page.locator("dialog[open]").wait_for(state="hidden")


async def walks_back(page, url, rid):
    """The browser's Back and Forward follow the experiment, the list and People."""
    started = await page.evaluate("performance.timeOrigin")
    await page.click("#home")
    await page.click("#people")
    await page.locator("h1", has_text="People").wait_for()
    for step, heading in (("back", "Experiments"), ("back", ""), ("forward", "Experiments")):
        await page.evaluate(f"history.{step}()")
        place = page.locator("h1", has_text=heading) if heading else page.locator("#nextTask")
        await place.first.wait_for()
    await page.click(f'tr[data-id="{rid}"]')
    await page.wait_for_selector("#nextTask")
    assert await page.evaluate("performance.timeOrigin") == started
    # A link to an experiment that is not here says so.
    await page.goto(f"{url}/?run=unknown")
    await page.locator("#toast", has_text="opens no experiment").wait_for()
    assert await page.evaluate("location.search") == ""
    await page.click(f'tr[data-id="{rid}"]')
    await page.wait_for_selector("#nextTask")


async def arrows(page):
    """Left and right follow the list as it is sorted and filtered, and stop at its ends."""
    listed = "[...main.querySelectorAll('tr[data-id]')].map((tr) => tr.dataset.id)"
    seen = set()
    for setup in (None, '[data-sort="promise"]', '[data-sort="promise"]', '[data-filter="before"]'):
        if setup:
            await page.click(setup)
        order = await page.evaluate(listed)
        seen.add(tuple(order))
        await page.click(f'tr[data-id="{order[0]}"]')
        if len(order) == 1:
            assert not await page.locator(".walk").count()
            await page.click("#close")
            continue
        path = [*range(len(order)), len(order) - 1, *reversed(range(len(order) - 1)), 0]
        for n, at in enumerate(path):
            if n:
                forward = n <= len(order)
                await page.keyboard.press("ArrowRight" if forward else "ArrowLeft")
            title = await page.inner_text("#panelTitle")
            assert title.endswith(order[at]), (setup, order, n, title)
            assert await page.inner_text(".walk small") == f"{at + 1} of {len(order)}"
            assert await page.locator("tr.picked").get_attribute("data-id") == order[at]
        assert await page.is_disabled("#previousPromise")
        await page.click("#nextPromise")
        assert (await page.inner_text("#panelTitle")).endswith(order[1])
        await page.click("#close")
    assert len(seen) > 2, seen


async def own_key(root, browser, url, command, call):
    """Add a real person by name. They sign with one click, also after their key is replaced."""
    subprocess.run([*command, "grant", "Sky", "--out", root / "sky"], check=True)
    context = await browser.new_context()
    page = await context.new_page()
    page.set_default_timeout(9000)
    await page.goto(url)
    await page.fill("input", (root / "sky").read_text().strip())
    await page.click("button")
    await page.click("#people")
    await page.click("#enroll")
    await page.fill("#personName", "Sky")
    await page.fill("#personTitle", "Lead")
    assert not await page.locator("input[type=file], #uploadKey, #newPair").count()
    await page.click("#save")
    await page.locator("dialog[open]").wait_for(state="hidden")
    promise = dict(phase="approval", names=["Sky"], clauses=["C1"])
    action = dict(
        kind="snapshot",
        operationId=uuid.uuid4().hex,
        title="Own key",
        source="C1 Sky signs.",
        promises=[dict(promise, text=text) for text in ("First", "Second")],
    )
    run = (await call("create_experiment", action=action))["run"]

    async def signed():
        rows = (await call("get_experiment", run=run))["rows"]
        return [s["status"] for p in rows for s in p["signers"]]

    async def sign():
        await page.click("#nextTask")
        assert not await page.locator("#chooseKey, #localKey").count()
        async with page.expect_response(
            lambda r: (r.request.post_data_json or {}).get("kind") == "decide"
        ) as reply:
            await page.click("#approveOne")
        assert (await reply.value).ok

    await page.goto(url + "/?run=" + run)
    await sign()
    assert await signed() == ["approved", "pending"]
    # The key file is lost. The page offers a new key and never asks for a file.
    for file in (root / "people").glob("sky*"):
        file.rename(root / file.name)
    await page.reload()
    await page.click("#nextTask")
    await page.click("#makeKey")
    await page.locator("dialog[open]").wait_for(state="hidden")
    await sign()
    assert (await signed()).count("approved") == 1
    await context.close()


async def signer_left(page, call):
    """Someone leaves after the run. The page says who can sign, and the run still finishes."""

    async def act(tool, kind, **values):
        seen = await call("get_experiment", run=run) if run else {"revision": 0}
        action = dict(values, kind=kind, operationId=uuid.uuid4().hex)
        if run:
            action |= dict(run=run, revision=seen["revision"])
        return await call(tool, action=action)

    async def sign(other=None):
        """Sign what the blue button asks for, as yourself or from the list for someone else."""
        await page.click("#nextTask")
        await page.wait_for_selector("dialog[open]")
        if other:
            await page.locator("[data-cover]", has_text=other).click()
        async with page.expect_response(
            lambda r: (r.request.post_data_json or {}).get("kind") == "decide"
        ) as reply:
            await page.click("#approveOne")
        assert (await reply.value).ok
        # The response can arrive before dispatch finishes rendering. Each decision here
        # is the last in its queue, so the application must close the drawer itself.
        await page.locator("dialog[open]").wait_for(state="hidden")

    run, left = None, "Fake Backup Run Owner"
    promises = [
        dict(text="Approve it.", phase="approval", names=["Fake CEO"], clauses=["C1"]),
        dict(text="Read the log.", phase="post", names=[left], clauses=["C2"], need="Log"),
    ]
    made = await act(
        "create_experiment",
        "snapshot",
        title="Signer left",
        source="C1 Approve it.\nC2 Read the log.",
        promises=promises,
    )
    run = made["run"]
    await page.goto(page.url.split("?")[0] + "?run=" + run)
    await page.locator("#nextTask", has_text="Sign").wait_for()
    await sign()
    await page.locator("#nextTask", has_text="See what’s unsigned").wait_for()
    await sign(left)
    await act("verify_experiment", "verifyPre")
    await act("record_run", "beginPost", reference="Run 1", finished=board.timestamp())
    person = next(p for p in (await call("list_people"))["people"] if p["name"] == left)
    gone = {k: person[k] for k in ("name", "title", "keyid", "status", "revision")}
    gone |= dict(kind="deletePerson", operationId=uuid.uuid4().hex)
    await call("manage_people", action=gone)
    await act("submit_evidence", "result", id="P2", outcome="fulfilled", note="Log is complete.")
    await page.locator(".heading", has_text="An Administrator must sign for " + left).wait_for()
    assert "Sign for " + left in await page.inner_text("#nextTask")
    assert "No key" in await page.inner_text('tr[data-id="P2"]')
    await sign()
    await page.locator(".heading", has_text="All done").wait_for()
    # A message about this experiment does not stay up over another one.
    await page.evaluate("toast('Saved here')")
    await page.evaluate("openRun(active.id, false)")
    assert await page.is_visible("#toast")
    await page.click("#home")
    assert await page.is_hidden("#toast")


async def keeps_up(page, call):
    """The open page shows every saved change by itself and never loses your place."""

    async def add(title):
        source = "C1 Approve it.\nC2 Read the log."
        promises = [
            dict(text=text, phase="approval", names=["Fake CTO"], clauses=["C1"])
            for text in ("Approve the first part.", "Approve the second part.")
        ]
        action = dict(kind="snapshot", operationId=uuid.uuid4().hex, title=title)
        action |= dict(source=source, promises=promises)
        return (await call("create_experiment", action=action))["run"]

    # An import that finishes between two reads of the server still appears.
    await page.click("#home")
    await page.route("**/status", lambda route: route.abort())
    await page.locator("#mode", has_text="Disconnected").wait_for()
    job = "{id: 'job', title: 'Between two reads', seconds: 1"
    await page.evaluate(f"noteImports([{job}}}])")
    run = await add("Between two reads")
    await page.evaluate(f"noteImports([{job}, run: '{run}'}}])")
    await page.evaluate(f"syncImports([{job}, run: '{run}'}}])")
    assert await page.locator(f'tr[data-id="{run}"]').count() == 1
    await page.unroute("**/status")
    await page.locator("#refresh", has_text="Auto-sync on").wait_for()

    # A chosen filter or a search leaves the cursor in its field. The list goes on updating.
    await page.focus("#scope")
    await page.select_option("#scope", "review")
    run = await add("While a filter is chosen")
    await page.locator(f'tr[data-id="{run}"]').wait_for()
    assert await page.evaluate("[document.activeElement.id, $('scope').value].join()") == (
        "scope,review"
    )
    await page.fill("#search", "while")
    await page.press("#search", "ArrowLeft")
    run = await add("While someone searches")
    await page.locator(f'tr[data-id="{run}"]').wait_for()
    place = "[document.activeElement.id, $('search').value, $('search').selectionStart].join()"
    assert await page.evaluate(place) == "search,while,4"

    # The chosen row stays chosen, so a key never acts on another promise.
    await page.goto(page.url.split("?")[0] + "?run=" + run)
    row = page.locator('tr[data-id="P2"]')
    await row.focus()
    now = await call("get_experiment", run=run)
    note = dict(kind="comment", run=run, revision=now["revision"], id="P1", note="Seen.")
    await call("comment", action=note | dict(operationId=uuid.uuid4().hex))
    await page.wait_for_function("(n) => active.revision > n", arg=now["revision"])
    assert await page.evaluate("main.querySelector('tr.picked').dataset.id") == "P2"
    assert await page.evaluate("document.activeElement.dataset.id") == "P2"
    await page.click("#home")


async def placeholder(root, page, call):
    """A slow import shows at once, survives leaving and reloading, and never blocks the page."""
    hold, fail = root / "hold", root / "fail"

    async def add(title):
        await page.click("#home")
        await page.click("#newDoc")
        await page.fill("#docName", title)
        await page.fill("#docURL", "C1 Fake CEO signs.\nC2 Check the alarm.\nC3 Report.")
        await page.click("#extractPlan")
        # It imports in the main list, beside the other experiments.
        await page.locator(".import-row", has_text=title).wait_for()
        assert await page.locator("tr[data-id]:not(.import-row)").count()
        assert not await page.locator("dialog[open]").count()

    hold.touch()
    await add("Slow plan")
    await page.click(".import-row")
    await page.locator(".status.importing").wait_for()
    assert "up to 10 for longer plans" in await page.inner_text("main")
    await page.reload()
    await page.locator(".status.importing").wait_for()
    # Other work continues, and the list counts the plan under its stage.
    await page.click("#home")
    row = page.locator(".import-row", has_text="Slow plan")
    assert "Work needed before run" in await row.inner_text()
    await page.select_option("#scope", "pre")
    assert not await row.count()
    await page.select_option("#scope", "review")
    await row.click()
    await page.locator(".status.importing").wait_for()
    assert (await call("list_experiments"))["importing"] == ["Slow plan"]
    hold.unlink()
    # The same page turns into the experiment.
    await page.wait_for_selector("#openSigning")
    assert await page.evaluate("active.title + active.rows.length") == "Slow plan3"
    await page.click("#close")
    await arrows(page)
    assert (await call("list_experiments"))["importing"] == []
    # Someone who moved on gets a message and keeps their page.
    hold.touch()
    await add("Second plan")
    await page.click("#home")
    hold.unlink()
    await page.locator("#toast", has_text="Second plan is ready").wait_for()
    await page.locator("tr[data-id]:not(.import-row)", has_text="Second plan").wait_for()
    assert not await page.locator("dialog[open], .import-row").count()
    # A failure says why and keeps the plan for another try.
    hold.touch()
    await add("Third plan")
    fail.touch()
    hold.unlink()
    await page.locator(".import-row", has_text="Import failed").click()
    await page.locator(".status.failed", has_text="Import failed").wait_for()
    fail.unlink()
    await page.click("#retryImport")
    assert "Check the alarm" in await page.input_value("#docURL")
    await page.click("#extractPlan")
    await page.wait_for_selector("#openSigning")
    await page.click("#close")
    await page.click("#home")
    # The new try replaced the failed one. One that is given up can be removed for good.
    await page.locator("tr[data-id]", has_text="Third plan").wait_for()
    assert not await page.locator(".import-row").count()
    fail.touch()
    hold.touch()
    await add("Given up")
    hold.unlink()
    await page.locator(".import-row", has_text="Import failed").click()
    fail.unlink()
    # The plan text survives a reload too.
    await page.reload()
    await page.click("#retryImport")
    await page.locator("#docURL").wait_for()
    assert "Check the alarm" in await page.input_value("#docURL")
    await page.click("#close")
    await page.click("#removeImport")
    await page.locator("h1", has_text="Experiments (").wait_for()
    await page.reload()
    await page.locator("h1", has_text="Experiments (").wait_for()
    assert not await page.locator(".import-row").count()


async def check(root, command, url, account):
    errors = []
    seen = set()
    elapsed = []
    token = (root / "agent").read_text().strip()
    async with (
        async_playwright() as pw,
        httpx.AsyncClient(headers={"Authorization": "Bearer " + token}, trust_env=False) as client,
        streamable_http_client(url + "/mcp", http_client=client) as (reader, writer, _),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        expected = {x.name for x in (await session.list_tools()).tools}
        assert expected == team.READS | set(team.TOOLS)

        async def call(tool, **kw):
            start = time.monotonic()
            result = await session.call_tool(tool, kw)
            assert not result.isError, (tool, result.content)
            seen.add(tool)
            elapsed.append(time.monotonic() - start)
            return result.structuredContent

        state = {}

        async def act(tool, kind, **kw):
            data = dict(kind=kind, operationId=uuid.uuid4().hex, **state, **kw)
            response = await call(tool, action=data)
            assert response["saved"]
            if response["run"]:
                state.update(run=response["run"], revision=response["revision"])

        browser = await pw.chromium.launch()
        page = await browser.new_page(viewport={"width": 1280, "height": 720})
        page.set_default_timeout(9000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(url)
        await page.fill("input", (root / "browser").read_text().strip())
        await page.click("button")
        await page.wait_for_selector("#newDoc")
        assert "Fake CEO" in await page.inner_text("#who")
        keys.save(keys.generate()[0], str(root / "user"))
        await act(
            "manage_people",
            "upload",
            name="River",
            title="Reviewer",
            revision=0,
            file=json.loads((root / "user.pub").read_text()),
        )
        assert any(p["name"] == "River" for p in (await call("list_people"))["people"])
        await act(
            "create_experiment",
            "snapshot",
            title="QA safety check",
            source="C1 Test one replica.\nC2 Log its shutdown.",
            promises=[
                dict(
                    text="Approve one replica.",
                    phase="approval",
                    names=["Fake CEO"],
                    clauses=["C1"],
                )
            ],
        )
        rid = state["run"]
        await page.wait_for_selector("tr[data-id]")
        assert "QA safety check" in await page.inner_text("body")
        row = dict(text="Log shutdown", phase="post", names="Fake CEO", clauses="C2", need="Log")
        await act("manage_experiment", "rename", title="QA review")
        await act("add_promise", "add", **row)
        # Watch one row in the open experiment. Neither side gets a reload or a new session.
        await page.click("tr[data-id]")
        live_row = page.locator('tr[data-id="P2"]')
        await live_row.filter(has_text="Log shutdown").wait_for()
        document_time = await page.evaluate("performance.timeOrigin")
        row.update(text="Record the shutdown time")
        await act("edit_promise", "edit", id="P2", reason="Clarify", **row)
        await live_row.filter(has_text=row["text"]).wait_for()
        await live_row.click()
        await page.click("#edit")
        assert await page.input_value("#text") == row["text"]
        browser_text = "Record the shutdown time in UTC"
        await page.fill("#text", browser_text)
        await page.fill("#reason", "Specify the time zone")
        # A save is judged against what this form showed, not against anything read since.
        await page.evaluate("active.revision = 1e9")
        await page.click("#save")
        await page.locator("dialog[open]").wait_for(state="hidden")
        from_browser = await call("get_promise", run=rid, promise="P2")
        assert from_browser["promise"]["text"] == browser_text
        # The edit and its automatic signature request are one save with two history entries.
        assert from_browser["revision"] == state["revision"] + 2
        assert from_browser["promise"]["signers"][0]["packets"]["promise"]
        state["revision"] = from_browser["revision"]
        history = await call("get_history", run=rid, details=True)
        edits = [e for e in history["events"] if e["kind"] == "edit"]
        assert [e["channel"] for e in edits] == ["MCP", "team browser"]
        assert edits[0]["account"] != edits[1]["account"]
        assert edits[0]["after"]["P2"]["text"] == edits[1]["before"]["P2"]["text"] == row["text"]
        assert edits[1]["after"]["P2"]["text"] == browser_text
        # The short form says who, when, from where, why, and only what changed.
        short = [e for e in (await call("get_history", run=rid))["events"] if e["kind"] == "edit"]
        for a, b in zip(short, edits, strict=True):
            assert {k: a[k] for k in ("seq", "at", "actor", "channel", "reason")} == {
                k: b[k] for k in ("seq", "at", "actor", "channel", "reason")
            }
        assert short[1]["changed"]["P2"]["promise"] == dict(was=row["text"], now=browser_text)
        # On screen the same change is a sentence, with the old and new text below it.
        await page.click("#history")
        entry = page.locator(".event", has_text="Why: " + edits[1]["reason"]).first
        told = await entry.inner_text()
        for part in ("Edited promise · P2", edits[1]["actor"], "in the dashboard", browser_text):
            assert part in told, (part, told)
        assert row["text"] in told and "UTC" in told and "#" + str(edits[1]["seq"]) in told
        assert await entry.locator("mark").count()
        await page.click("#close")

        # An MCP edit during typing must not overwrite the draft or accept a stale save.
        await live_row.click()
        await page.click("#edit")
        await page.fill("#text", "Unsaved local draft")
        await page.fill("#reason", "Review still open")
        row["text"] = "Record the shutdown time in UTC and the log ID"
        await act("edit_promise", "edit", id="P2", reason="Cite log", **row)
        await page.wait_for_selector("#workspaceChanged")
        assert await page.input_value("#text") == "Unsaved local draft"
        await page.click("#save")
        await page.locator("#error", has_text="edited P2 while you had this open").wait_for()
        # The next check for news must not add a second, softer message.
        await page.wait_for_timeout(3500)
        assert not await page.locator("#workspaceChanged").count()
        # Going back and editing again starts from the new text, never from the old one.
        await page.click("#back")
        await page.locator("dialog", has_text=row["text"]).wait_for()
        await page.click("#edit")
        assert await page.input_value("#text") == row["text"]
        await page.click("#close")
        await live_row.filter(has_text=row["text"]).wait_for()
        assert (await call("get_promise", run=rid, promise="P2"))["promise"]["text"] == row["text"]
        assert await page.evaluate("performance.timeOrigin") == document_time
        print(
            "P2 synchronized both ways without reload. Concurrent draft protected. Audit matches."
        )
        # Nobody signed this one, so it is gone at once.
        await act("add_promise", "add", **row | dict(text="Log it twice"))
        await page.wait_for_selector('tr[data-id="P3"]')
        await act("delete_promise", "delete", id="P3", reason="Same as P2")
        await page.wait_for_selector('tr[data-id="P3"]', state="detached")
        await act("comment", "comment", id="P2", note="Keep this check")
        seq = (await call("get_screen", screen="comments", run=rid))["items"][0]["seq"]
        await act(
            "comment", "editComment", commentSeq=seq, note="Keep shutdown check", reason="Clarify"
        )
        await act("comment", "deleteComment", commentSeq=seq, reason="Resolved")
        assert not (await call("get_screen", screen="comments", run=rid))["items"]
        # Saving already requested the signatures. Asking twice must not reset them.
        again = dict(
            kind="request",
            run=rid,
            revision=state["revision"],
            operationId=uuid.uuid4().hex,
            phase="promise",
            accept=True,
        )
        seen.add("request_signatures")
        reply = await session.call_tool("request_signatures", dict(action=again))
        assert reply.isError and "already requested" in reply.content[0].text
        assert (await call("get_screen", screen="pending", mine=True, run=rid))["total"] == 2
        packet = await call("get_signing_packet", run=rid, promise="P1", kind="promise")
        assert json.loads(packet["payload"])["title"] == "QA review"
        # Sign only once the open page shows the latest revision. Older ones are refused.
        await page.wait_for_function("(n) => active.revision === n", arg=state["revision"])
        await page.locator("#nextTask", has_text="Sign 2 promises").wait_for()
        view = await page.evaluate("active.messages['Fake CEO']")
        assert "the blue “Sign 2 promises” button" in view and f"{url}/?run={rid}" in view
        guest = await browser.new_page()
        await guest.goto(f"{url}/?run={rid}")
        await guest.fill("input", (root / "browser").read_text().strip())
        await guest.click("button")
        await guest.locator("#nextTask", has_text="Sign 2 promises").wait_for()
        await guest.close()
        await page.click("#nextTask")
        for _ in range(2):
            await page.click("#approveOne")
        await page.wait_for_selector(".status[data-pre=true]")
        # Whoever signed it has to approve deleting it.
        state["revision"] = (await call("get_experiment", run=rid))["revision"]
        await act("delete_promise", "delete", id="P2", reason="Check scope")
        await page.locator("#nextTask", has_text="Review deletion").wait_for()
        await act("delete_promise", "withdrawDelete", id="P2")
        await page.wait_for_selector(".status[data-pre=true]")
        # Reading a signed promise that someone edits must not put "Approve" under the finger.
        await page.click('tr[data-id="P1"]')
        await page.wait_for_selector("#edit")
        state["revision"] = (await call("get_experiment", run=rid))["revision"]
        await act("edit_promise", "edit", id="P1", reason="Plainer", text="Approve this replica.")
        await page.locator("#toast", has_text="P1 changed. Open it again to sign.").wait_for()
        assert not await page.locator("dialog[open]").count()
        await page.click('tr[data-id="P1"]')
        await page.click("#approveOne")
        await page.wait_for_selector(".status[data-pre=true]")
        # Without an answer from the server nothing is called deleted and the panel stays.
        await page.click('tr[data-id="P1"]')
        await page.wait_for_selector("#edit")
        down = lambda route: route.fulfill(status=503, body="{}")  # noqa: E731
        await page.route("**/board", down)
        await page.evaluate("boardRevision = -1")
        await page.click("#edit")
        await page.locator("#error", has_text="AsExec does not answer").wait_for()
        await page.unroute("**/board", down)
        # An answer asked for before your own save never replaces it on the page.
        now = await page.evaluate("loadBoard().then(() => active.revision)")
        old = await page.evaluate(
            "api(null, '/board').then((x) => ({ ...x, revision: 0, runs: [] }))"
        )
        await page.route("**/board", lambda route: route.fulfill(json=old))
        await page.evaluate("(() => { const late = reload(); boardRevision++; return late; })()")
        await page.unroute("**/board")
        assert await page.evaluate("active.revision") == now and await page.evaluate("runs.length")
        # A restored server can have an older register. The page follows it.
        await page.evaluate("boardRevision = 1e9; reload()")
        assert await page.evaluate("boardRevision") < 1e9
        # Two quick clicks open one form, and it keeps what is typed.
        await page.evaluate("$('edit').onclick(); $('edit').onclick()")
        await page.fill("#reason", "Typed at once")
        await page.wait_for_timeout(500)
        assert await page.input_value("#reason") == "Typed at once"
        await keeps_what_is_typed(page, rid)
        await walks_back(page, url, rid)
        run = await call("get_experiment", run=rid)
        assert run["pre"] and not run["post"]
        state["revision"] = run["revision"]
        await act("verify_experiment", "verifyPre")
        await act(
            "record_run",
            "beginPost",
            finished=board.timestamp(),
            reference="Isolated practice only",
        )
        await act(
            "submit_evidence",
            "report",
            phase="post",
            accept=True,
            entries=[
                dict(
                    id="P2",
                    outcome="fulfilled",
                    note="Replica shut down at 15:05 UTC according to the monitor log.",
                )
            ],
        )
        p = (await call("get_promise", run=rid, promise="P2"))["promise"]
        await act(
            "submit_signature",
            "decide",
            fakeChoice=dict(
                id="P2",
                kind="evidence",
                decision="approve",
                payload=p["signers"][0]["packets"]["evidence"],
            ),
        )
        await act("verify_experiment", "verifyPost")
        assert (await call("list_experiments"))["experiments"][0]["post"]
        events = (await call("get_history", run=rid, limit=100))["events"]
        assert len([e for e in events if e["kind"] == "decision"]) == 4
        assert {"team browser", "MCP"} <= {e["channel"] for e in events}
        assert (await call("get_activity", offset=0))["total"] >= len(events)
        await page.locator(".status[data-post=true]").wait_for()
        # A promise that is only being read shows what others save, and keeps its details open.
        await page.click('tr[data-id="P2"]')
        await page.locator("#reviewDetails summary").first.click()
        await act("comment", "comment", id="P2", note="Shown while you read")
        await page.locator("dialog", has_text="Shown while you read").wait_for()
        assert await page.evaluate("document.querySelector('#reviewDetails').open")
        await page.click("#deleteEvidence")
        await page.fill("#reason", "Withdraw inaccurate time")
        await page.click("#save")
        await page.locator("#panelTitle", has_text="Promise P2").wait_for()
        await page.click("#close")
        corrected = await call("get_experiment", run=rid)
        assert not corrected["post"] and not corrected["rows"][1]["note"]
        state["revision"] = corrected["revision"]
        # A broken promise shows at once, with who said so and when.
        await act(
            "submit_evidence",
            "result",
            id="P2",
            note="The shutdown was not recorded.",
            outcome="violated",
        )
        await page.locator(".status", has_text="Did not pass: P2").wait_for()
        row = page.locator('tr[data-id="P2"]')
        assert "Violated" in await row.inner_text()
        record = (await call("get_experiment", run=rid))["rows"][1]["record"]
        added = row.locator("td").nth(5).locator(".receipt")
        assert await added.locator("time").get_attribute("datetime") == record["at"]
        assert record["actor"] in await added.inner_text()
        await act(
            "submit_evidence",
            "result",
            id="P2",
            note="The new shutdown log shows 15:06 UTC.",
            outcome="fulfilled",
            reason="Found the log",
        )
        await act(
            "submit_evidence",
            "result",
            id="P2",
            note="The shutdown log records 15:07 UTC.",
            outcome="fulfilled",
            reason="Correct the minute",
        )
        await act("delete_evidence", "deleteEvidence", id="P2", reason="Log was withdrawn")
        assert not (await call("get_experiment", run=rid))["post"]
        await act("manage_experiment", "archive", reason="Practice done")
        await page.locator("#nextTask", has_text="Restore").wait_for()
        await act("manage_experiment", "restore", reason="Review")
        audit = (await call("export_audit", run=rid))["entries"]
        assert any(
            e["kind"] == "deleteEvidence" and e["changed"]["P2"]["evidence"]["was"] for e in audit
        )
        await page.reload()
        await page.click("#planInfo")
        await page.click("#archivePlan")
        await page.fill("#reason", "Review later")
        await page.click("#save")
        await page.locator("#nextTask", has_text="Restore").wait_for()
        # A deleted experiment leaves the list but stays under Deleted.
        await page.click("#home")
        listed = page.locator(f'tr[data-id="{rid}"]')
        assert await listed.count() == 0
        await page.select_option("#scope", "deleted")
        assert re.search(r"Deleted by .+ · \d+ \w+ \d{4}, \d\d:\d\d UTC", await listed.inner_text())
        await listed.click()
        await page.click("#nextTask")
        await page.fill("#reason", "Continue review")
        await page.click("#save")
        await page.locator("#nextTask", has_text="Record evidence").wait_for()
        await page.click("#home")
        made = await call(
            "create_experiment",
            action=dict(
                kind="snapshot",
                operationId=uuid.uuid4().hex,
                title="Browser plan",
                source="C1 Test a disconnected replica.",
            ),
        )
        await page.click(f'tr[data-id="{made["run"]}"]')
        await page.click("#planInfo")
        await page.click("#renamePlan")
        await page.fill("#docName", "Browser revision")
        await page.click("#save")
        await page.locator("#crumb", has_text="Browser revision").wait_for()
        assert (await call("get_screen", screen="experiments", query="Browser revision"))[
            "total"
        ] == 1
        # Pasted text drafts promises at once, or later if an agent saved the plan without them.
        text = "C1 Fake CEO signs.\nC2 Check the alarm.\nC3 Report anomalies."
        for later in (False, True):
            await page.click("#home")
            if later:
                made = await call(
                    "create_experiment",
                    action=dict(
                        kind="snapshot",
                        operationId=uuid.uuid4().hex,
                        title="Saved plan",
                        source=text,
                    ),
                )
                await page.click(f'tr[data-id="{made["run"]}"]')
                await page.click("#planInfo")
                await page.click("#extract")
            else:
                await page.click("#newDoc")
                await page.fill("#docName", "Pasted plan")
                await page.fill("#docURL", text)
                await page.click("#extractPlan")
            # The import itself requests the signatures. Nothing is left to approve first.
            await page.wait_for_selector("#openSigning")
            assert not await page.is_visible("#requestBatch")
            assert await page.evaluate("active.rows.length") == 3
            assert await page.evaluate("active.rows.every((p) => p.promiseRequest)")
            await page.click("#close")
        await placeholder(root, page, call)
        await keeps_up(page, call)
        # Exercise the URL-only action through real MCP and watch the open browser.
        source = root / "source.txt"
        text = "C1 Fake CEO signs.\nC2 Check the alarm.\nC3 Report anomalies."
        source.write_text(text)
        await page.click("#home")
        await page.click("#newDoc")
        # The name comes first, then one box for a link or the plan text, and one way to add it.
        fields = "[...drawer.querySelectorAll('input, textarea')].map((e) => e.id)"
        assert await page.evaluate(fields) == ["docName", "docURL"]
        assert await page.locator("#save").count() == 0
        await page.fill("#docURL", LINK)
        await page.fill("#docName", "Linked plan")
        await page.click("#extractPlan")
        await page.wait_for_selector("#openSigning")
        await page.click("#close")
        linked = await page.evaluate("active.id")
        source.write_text(text + "\nC4 Changed in the document.")
        updated = await call(
            "manage_experiment",
            action=dict(kind="updateSource", url=LINK, operationId=uuid.uuid4().hex),
        )
        assert updated["run"] == linked
        await page.locator(".heading .title", has_text="Register v2").wait_for()
        assert await page.evaluate("active.sources.C4") == "C4 Changed in the document."
        source.write_text(text + "\nC4 Updated from the browser.")
        await page.click("#home")
        await page.click("#newDoc")
        # A used name is refused at once. The same link with a new name is a new experiment.
        await page.fill("#docURL", LINK + "?tab=t.0")
        await page.fill("#docName", "linked plan")
        await page.click("#extractPlan")
        await page.locator("#error", has_text="already exists").wait_for()
        assert await page.evaluate("loadBoard().then(() => imports.every((x) => !x.error))")
        await page.fill("#docName", "Same Doc again")
        await page.click("#extractPlan")
        await page.wait_for_selector("#openSigning")
        await page.click("#close")
        again = await page.evaluate("active.id")
        assert again != linked
        saved = await call("get_experiment", run=again, details=True)
        assert saved["sources"]["C4"] == "C4 Updated from the browser."
        assert (await call("get_experiment", run=linked))["version"] == 2
        # Admin off hides signing for others and is refused by the server too.
        assert await page.inner_text("#admin") == "Admin: On"
        await page.click("#admin")
        assert await page.inner_text("#admin") == "Admin: Off"
        await page.reload()
        await page.wait_for_selector("#nextTask")
        assert await page.inner_text("#admin") == "Admin: Off"
        await page.click("#people")
        assert not await page.locator("#enroll").count()
        refused = await page.evaluate(
            "api({operator, administrator, operationId: crypto.randomUUID(), kind: 'upload',"
            " name: 'No Admin', title: 'Lead', revision: 0}, '/board').catch((e) => e.message)"
        )
        assert "Administrator" in refused, refused
        await page.click("#admin")
        await page.locator("#enroll").wait_for()
        await own_key(root, browser, url, command, call)
        await signer_left(page, call)
        # Another window of this browser follows a switch, and says why it changed.
        me = (await page.inner_text("#who")).split(" · ")[0]
        second = await browser.new_page(storage_state=await page.context.storage_state())
        await second.goto(url)
        await second.wait_for_selector("#newDoc")
        await page.click("#who")
        async with page.expect_navigation():
            await page.click('[data-person="Fake CTO"]')
        await second.locator("#toast", has_text="You are now Fake CTO").wait_for()
        assert (await second.inner_text("#who")).startswith("Fake CTO")
        await second.close()
        await page.click("#who")
        async with page.expect_navigation():
            await page.click(f'[data-person="{me}"]')
        await page.wait_for_function("(n) => operator === n", arg=me)
        # Switch to a fake person and back without a code, then sign out.
        for name in ("Fake CTO", me):
            await page.click("#who")
            await page.wait_for_selector(".switch-people")
            assert "practice" not in (await page.inner_text("body")).lower()
            async with page.expect_navigation():
                await page.click(f'[data-person="{name}"]')
            await page.wait_for_selector("#nextTask, #home")
            await page.wait_for_function("(n) => operator === n", arg=name)
        await page.click("#who")
        await page.click("#signOut")
        await page.wait_for_selector("input[name=token]")
        assert (await page.request.get(url + "/board")).status == 401
        subprocess.run([*command, "revoke", account], check=True)
        assert (await client.post(url + "/mcp", json={})).status_code == 401
        assert not errors, errors
        assert seen == expected
        await browser.close()
        print(
            len(seen),
            "tools. Browser sync, two signatures, evidence, logout and revocation passed.",
            "Slowest local tool (ms)",
            round(1000 * max(elapsed)),
        )


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        command = [
            sys.executable,
            "-m",
            "examples.dashboard.team",
            "--workspace",
            str(root / "board"),
        ]

        def cli(*args):
            return subprocess.check_output([*command, *args], text=True).strip()

        cli("init", "--practice")
        cli("grant", "Fake CEO", "--out", root / "browser")
        account = cli("grant", "Fake CEO", "--out", root / "agent")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        fixture = [
            sys.executable,
            __file__,
            str(root / "source.txt"),
            *command[3:],
            "serve",
            "--port",
            str(port),
            "--allow-doc",
            board.doc_id(LINK),
            "--keys",
            str(root / "people"),
        ]
        (root / "people").mkdir(mode=0o700)
        with subprocess.Popen(fixture) as server:
            try:
                for _ in range(160):
                    try:
                        if httpx.get(url, trust_env=False).status_code == 200:
                            break
                    except httpx.ConnectError:
                        time.sleep(0.05)
                asyncio.run(check(root, command, url, account))
            finally:
                server.terminate()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        serve_fixture()
    else:
        main()
