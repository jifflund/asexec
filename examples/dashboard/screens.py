"""Screen-level projections for agents. The authenticated board remains authoritative."""

import difflib
import json
import re
from typing import Literal

from examples.google_docs_demo.policy import require

from .board import PEOPLE, administrator_packet, lookup

Screen = Literal[
    "experiments",
    "people",
    "directoryHistory",
    "activity",
    "promises",
    "plan",
    "evidence",
    "pending",
    "history",
    "changes",
    "comments",
    "drafts",
    "checks",
    "archive",
]


FACTS = dict(
    summary="title", text="promise", phase="due", need="proof", clauses="source", outcome="outcome"
) | dict(note="evidence")
SHOWN = (
    *("seq", "at", "actor", "identitySource", "channel", "kind", "message", "reason", "id", "ids"),
    *("forSigner", "note", "previousNote", "commentSeq", "title", "previousTitle", "document"),
)


# What an old import called the same things.
OLD = dict(text="commitment", phase="applies", need="evidence")


def facts(row):
    row = row or {}
    found = {label: row.get(k) or row.get(OLD.get(k)) or None for k, label in FACTS.items()}
    names = row.get("actors") or [s["name"] for s in row.get("signers", [])]
    return found | dict(signers=names or None)


def promises(e, side):
    """The promises before or after an entry, by ID. An old import saved a single one."""
    rows = e.get(side)
    if not isinstance(rows, dict):
        return {}
    return (
        {e.get("id") or rows.get("id"): rows} if {"commitment", "signers"} & rows.keys() else rows
    )


def plan_lines(was, now, whole=False):
    """The plan lines someone added or removed. Long rewrites are cut, and say so."""
    found = dict(removed=[], added=[])
    changed = difflib.unified_diff(was.splitlines(), now.splitlines(), n=0, lineterm="")
    for line in list(changed)[2:]:
        if line[0] in "-+" and line[1:].strip():
            found["added" if line[0] == "+" else "removed"].append(line[1:].strip())
    return {
        k: v if whole or len(v) <= 20 else [*v[:20], f"and {len(v) - 20} more lines"]
        for k, v in found.items()
    }


def differences(was, now):
    return {k: dict(was=was.get(k), now=now[k]) for k in now if was.get(k) != now[k]}


def brief_event(e, whole=False):
    """Who did what, when, from where and why, and what changed. Agents read many at once."""
    kept = {k: e[k] for k in SHOWN if e.get(k) not in (None, "", [])}
    if e.get("kind") == "beginPost":
        kept["runRecord"] = e.get("runRecord")
    if e.get("source") and e.get("previousSource") and e["source"] != e["previousSource"]:
        kept["planText"] = plan_lines(e["previousSource"], e["source"], whole)
    before, after = promises(e, "before"), promises(e, "after")
    changed = {}
    for pid in dict.fromkeys([*before, *after]):
        fields = differences(facts(before.get(pid)), facts(after.get(pid)))
        if fields:
            changed[pid] = fields
    for item in e.get("items", ()) if e.get("kind") == "wording" else ():
        was = e["previousTitles"].get(item["id"])
        changed[item["id"]] = differences(dict(title=was), dict(title=item["title"]))
    return kept | (dict(changed=changed) if changed else {})


# Saved at the same moment as the signature or request they belong to.
BESIDE = dict(decide="decision", approval="request")


def who(e):
    """Who did it and how, in every entry of the audit."""
    shown = ("at", "actor", "administrator", "automatic", "identitySource", "channel")
    return {k: e[k] for k in shown if e.get(k)}


def audit(view, run=None):
    """Every action once, oldest first: who, when, from where, why and exactly what changed.

    Clicks and reads changed nothing. A save repeats nothing: its check joins the signature or
    request it came with, and a change to a person lists the experiments it reached."""
    entries, people = [], {}
    for e in view["directoryHistory"]:
        kind = e["action"]
        now = {k: e.get(k) for k in ("name", "title", "status", "keyid")}
        if e.get("old"):  # It changed only the key. The name is what the person has now.
            now = dict(status=e["status"])
        was = (e.get("change") or {}).get("before") or ({} if kind == "upload" else now)
        entry = who(e) | dict(kind=kind, person=e["name"], keyid=e["keyid"])
        entry["message"] = e.get("message") or f"{PEOPLE.get(kind, kind)} {e['name']}"
        if changed := differences(was, now):
            entry["changed"] = changed
        people[e["at"], e["actor"], kind] = entry
        entries.append(entry)
    for r in view["runs"]:
        where = dict(experiment=r["title"], run=r["id"])
        saved = {}
        for e in sorted(r["events"], key=lambda e: e.get("kind") in BESIDE):
            at, actor, kind = (e.get(k) for k in ("at", "actor", "kind"))
            brief = where | who(e) | brief_event(e, whole=True)
            if e.get("signerKey"):
                brief["signerKey"] = e["signerKey"]
            main = saved.get((at, actor, BESIDE.get(kind)))
            if main:
                if "changed" in brief:
                    main["changed"] = brief["changed"]
                continue
            person = people.get((at, actor, kind))
            if person:
                person.setdefault("experiments", []).append(r["title"])
                person.setdefault("runs", []).append(r["id"])
                if "changed" not in brief:
                    continue
            saved[at, actor, kind] = brief
            entries.append(brief)
    titles = {r["id"]: r["title"] for r in view["runs"]}
    for e in view["activity"]:
        acts = e["action"] == "activity" and re.match(r"(Switched|Turned) ", e["message"])
        if acts or (e.get("failed") and e["action"] != "activity"):
            where = dict(experiment=titles[e["run"]], run=e["run"]) if e.get("run") else {}
            said = dict(message=e["message"])
            if e.get("failed"):
                said["reason"] = e.get("reason") or e["error"]
            entries.append(where | who(e) | dict(kind=e["action"]) | said)
    found = [e for e in entries if run in (None, e.get("run"), *e.get("runs", ()))]
    return sorted(found, key=lambda e: e.get("at") or "")


def brief_run(run):
    """Everything about an experiment except the plan text and the exact signed records."""
    hidden = ("events", "history", "sourceText", "sources", "rows")
    rows = []
    for p in run["rows"]:
        signers = []
        for s in p["signers"]:
            short = {
                k: v
                for k, v in s.items()
                if k not in ("packets", "promiseReceipt", "evidenceReceipt")
            }
            if not short.get("declined"):
                short.pop("declined", None)
            short["mustSign"] = list(s.get("packets", {}))
            counts = dict(promise=s.get("at"), evidence=s.get("resultAt"))
            for kind in counts:
                admin = (s.get(kind + "Receipt") or {}).get("administrator")
                if admin and counts[kind]:  # A signature on older wording no longer counts.
                    short[kind + "SignedBy"] = f"{admin}, as Administrator"
            signers.append(short)
        rows.append({k: v for k, v in p.items() if k != "signers"} | dict(signers=signers))
    return {k: v for k, v in run.items() if k not in hidden} | dict(rows=rows)


def signing_packet(view, actor, run, promise, kind, signer, cover):
    r = lookup(view["runs"], run)
    row = lookup(r["rows"], promise)
    signer = signer or actor
    entry = next((s for s in row["signers"] if s["name"] == signer), None)
    payload = entry and entry.get("packets", {}).get(kind)
    require(not r.get("archived"), "This experiment is deleted. Restore it first.")
    require(payload, f"Nothing to sign for {signer} on {promise}. It may already be signed.")
    if cover:
        person = next(
            (
                p
                for p in view["people"] + view["demoPeople"]
                if p["name"] == actor and p["status"] in ("Approved", "Demo")
            ),
            None,
        )
        require(
            person and signer != actor,
            "Use your own approved administrator key for another signer.",
        )
        require(
            not person.get("demo") or json.loads(payload).get("fakeSigner"),
            "Only cover another fake signer.",
        )
        payload = administrator_packet(payload, person)
    return dict(
        run=run, revision=r["revision"], payload=payload, forSigner=signer if cover else None
    )


def screen(
    view,
    actor,
    screen,
    run=None,
    promise=None,
    query="",
    sort="",
    descending=False,
    mine=False,
    phase=None,
    offset=0,
    limit=25,
    open_only=False,
):
    runs = view["runs"]
    people = view["people"] + view["demoPeople"]
    result = dict(revision=view["revision"], screen=screen, accountName=actor)
    if screen in ("experiments", "archive"):

        def summary(r):
            count = len(r["rows"])
            signed = sum(
                bool(p["signers"]) and all(s["status"] == "approved" for s in p["signers"])
                for p in r["rows"]
            )
            return dict(
                promises=count,
                signed=signed / (count or 1),
                stage="deleted"
                if r.get("archived")
                else "closed"
                if r["post"]
                else "open"
                if r["finished"]
                else "pre"
                if r["pre"]
                else "review",
            )

        rows = [
            {
                k: r.get(k)
                for k in (
                    "id",
                    "title",
                    "revision",
                    "version",
                    "read",
                    "pre",
                    "post",
                    "readyCheck",
                    "finished",
                    "notice",
                    "archived",
                    "deletedBy",
                )
            }
            | summary(r)
            for r in runs
            if bool(r.get("archived")) == (screen == "archive")
        ]
        rows.reverse()
    elif screen == "people":
        rows = [
            dict(
                p,
                profile="Fake" if p["status"] == "Demo" else p["status"],
                file=dict(alg="ed25519", version=1, keyid=p["keyid"], public_key=p["public_key"]),
            )
            for p in sorted(people, key=lambda p: p["name"].casefold())
        ]
    elif screen in ("directoryHistory", "activity"):
        rows = [e for e in view[screen] if not run or e.get("run") == run]
    else:
        r = lookup(runs, run)
        result.update(
            run=run, revision=r["revision"], title=r["title"], pre=r["pre"], post=r["post"]
        )

        def matches(row):
            return (not promise or row["id"] == promise) and (not phase or row["phase"] == phase)

        if screen == "plan":
            rows = [
                {
                    k: r.get(k)
                    for k in (
                        "doc",
                        "sourceText",
                        "plan",
                        "sources",
                        "review",
                        "publication",
                        "agentReview",
                        "sourceChanged",
                    )
                }
            ]
        elif screen == "checks":
            rows = [
                {
                    k: r.get(k)
                    for k in (
                        "blockers",
                        "readyCheck",
                        "promisesSigned",
                        "runRecord",
                        "finished",
                        "sourceChanged",
                        "canReport",
                        "archived",
                    )
                }
            ]
        elif screen in ("history", "changes", "comments", "drafts"):
            rows = (
                r["history"]
                if screen == "changes"
                else r.get("currentComments", [])
                if screen == "comments"
                else r["events"]
            )
            rows = [
                e
                for e in rows
                if (not promise or e.get("id") == promise or promise in (e.get("ids") or []))
                and (screen != "drafts" or e.get("kind") == "wording")
            ]
            if screen == "history":
                rows = [brief_event(e) for e in rows]
            elif screen == "changes":
                rows = [
                    {k: v for k, v in e.items() if k != "original"}
                    | {k: (e.get("original") or {}).get(k) for k in ("summary", "clauses", "note")}
                    for e in rows
                ]
        elif screen == "pending":
            result["slackMessages"] = [
                dict(to=name, text=text)
                for name, text in r.get("messages", {}).items()
                if name != actor
            ]
            rows = [
                dict(
                    id=p["id"],
                    text=p["text"],
                    phase=p["phase"],
                    signer=s["name"],
                    title=s.get("title"),
                    kind=k,
                    mine=s["name"] == actor,
                    request=p.get(k + "Request"),
                )
                for p in r["rows"]
                if matches(p) and not r.get("archived")
                for s in p["signers"]
                if not mine or s["name"] == actor
                for k in s.get("packets", {})
            ]
            # Nobody is asked for these, yet each signer owes the evidence for their promise.
            rows += [
                dict(
                    id=p["id"],
                    text=p["text"],
                    phase=p["phase"],
                    signer=s["name"],
                    title=s.get("title"),
                    kind="addEvidence",
                    mine=s["name"] == actor,
                    request=None,
                )
                for p in r["rows"]
                if matches(p) and p.get("canReport") and not p["note"] and not r.get("archived")
                for s in p["signers"]
                if s["status"] == "approved" and (not mine or s["name"] == actor)
            ]
            rows.sort(key=lambda x: not x["mine"])
        else:
            rows = []
            for p in r["rows"]:
                if not matches(p) or (screen == "evidence" and p["phase"] == "approval"):
                    continue
                assigned = any(s.get("packets") and s["name"] == actor for s in p["signers"])
                done = (
                    bool(p["signers"])
                    and not p.get("deletion")
                    and all(
                        s.get("status") == "approved"
                        and (p["phase"] == "approval" or s.get("result") == "fulfilled")
                        for s in p["signers"]
                    )
                )
                if (mine and not assigned) or (open_only and done):
                    continue
                signers = [
                    {
                        k: v
                        for k, v in s.items()
                        if k not in ("packets", "promiseReceipt", "evidenceReceipt")
                    }
                    for s in p["signers"]
                ]
                rows.append(
                    {k: v for k, v in p.items() if k != "signers"}
                    | dict(
                        mine=assigned,
                        signers=signers,
                        due=p["phase"],
                        promise=p.get("summary") or p["text"],
                        evidence="Not required"
                        if p["phase"] == "approval"
                        else p["note"] or "Pending",
                        promiseSignatures=[(s["name"], s["status"], s["at"]) for s in signers],
                        evidenceSignatures=[
                            (s["name"], s["result"], s["resultAt"]) for s in signers
                        ]
                        if p["phase"] != "approval"
                        else "N/A",
                        done=done,
                        source={k: r.get("sources", {}).get(k) for k in p.get("clauses", [])},
                    )
                )
            rows.sort(key=lambda x: not x["mine"])
    if query:
        rows = [
            item
            for item in rows
            if query.casefold() in json.dumps(item, ensure_ascii=False).casefold()
        ]
    if sort:
        require(not rows or any(sort in x for x in rows), "Choose a field on this screen.")

        def key(item):
            value = item.get(sort)
            if sort == "stage":
                value = ("review", "pre", "open", "closed").index(value)
            if sort == "id" and str(value).startswith("P") and str(value)[1:].isdigit():
                value = int(value[1:])
            return (
                value is None,
                isinstance(value, (int, float)),
                value if isinstance(value, (int, float)) else str(value).casefold(),
            )

        rows.sort(key=key, reverse=descending)
    return dict(result, total=len(rows), items=rows[offset : offset + limit])
