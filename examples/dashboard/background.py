"""Work that outlives one request: drafting promises and following linked Google Docs.

Browsers, agents and proxies drop slow requests at different times. Drafting a long plan can
take ten minutes, so no caller ever holds one connection open for it.
"""

import json
import sys
import threading
import time
from concurrent.futures import Future
from datetime import UTC, datetime

from examples.google_docs_demo.policy import RuleError, digest, require

from . import board as boards
from . import plans

SLOW = ("addPlan", "extract", "updateSource")
# Answer an agent well before the shortest client limit, which is 60 seconds.
ANSWER_SECONDS = 40
CHECK_SECONDS = 30
RETRY_SECONDS = 600
ACTOR = "AsExec"


RESTARTED = "AsExec restarted before the promises were saved. Try again."
KEEP_SECONDS = 7 * 86400


def reason(exc):
    known = isinstance(exc, RuleError)
    return str(exc) if known else "Could not confirm. Reload and check history."


def same_name(a, b):
    return " ".join(str(a or "").split()).casefold() == " ".join(str(b or "").split()).casefold()


class Jobs:
    """Run each slow action once, however often its caller asks."""

    def __init__(self, access, board):
        self.lock = threading.RLock()
        self.jobs = {}
        self.access = access
        self.board = board
        # New plans that are not saved yet. A restart cuts them short. The gateway continues them.
        with access.db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS import(id TEXT PRIMARY KEY, owner TEXT, channel TEXT,"
                " via TEXT, action TEXT, began DOUBLE PRECISION, error TEXT)"
            )
            db.execute("DELETE FROM import WHERE began<?", (time.time() - KEEP_SECONDS,))
            rows = db.execute("SELECT id,owner,channel,via,action,began,error FROM import")
            rows = rows.fetchall()
        self.cut = []
        for key, owner, channel, via, action, began, error in rows:
            future = Future()
            future.set_exception(RuleError(error or RESTARTED))
            job = dict(action=json.loads(action), future=future, account=None, owner=owner)
            self.jobs[key] = dict(job, channel=channel, via=via, began=began)
            if not error:
                self.cut.append(self.jobs[key])

    def note(self, key, error=None, job=None):
        """Keep an import on disk until it is saved, with the reason if it failed."""
        with self.access.db() as db:
            if job:
                plan = json.dumps(job["action"])
                db.execute(
                    "INSERT INTO import VALUES(?,?,?,?,?,?,NULL) ON CONFLICT(id) DO UPDATE "
                    "SET owner=excluded.owner,channel=excluded.channel,via=excluded.via,"
                    "action=excluded.action,began=excluded.began,error=NULL",
                    (key, job["owner"], job["channel"], job["via"], plan, job["began"]),
                )
            elif error:
                db.execute("UPDATE import SET error=? WHERE id=?", (error, key))
            else:
                db.execute("DELETE FROM import WHERE id=?", (key,))

    def busy(self, title):
        """An import that has not finished already holds its name."""
        with self.lock:
            return any(
                j["action"]["kind"] == "addPlan"
                and not j["future"].done()
                and same_name(j["action"].get("title"), title)
                for j in self.jobs.values()
            )

    def drop(self, owner, key=None, title=None):
        """Forget failed imports: one that its owner removes, or any that a new try replaces."""
        with self.lock:
            gone = [
                k
                for k, j in self.jobs.items()
                if j["action"]["kind"] == "addPlan"
                and j["owner"] == owner
                and j["future"].done()
                and j["future"].exception()
                and (k == key or (title and same_name(j["action"].get("title"), title)))
            ]
            for k in gone:
                del self.jobs[k]
                self.note(k)

    def draft(self, owner, key):
        """What someone typed for an import that failed, so they can try again."""
        with self.lock:
            job = self.jobs.get(key)
        mine = job and job["owner"] == owner and job["action"]["kind"] == "addPlan"
        return {k: job["action"].get(k) for k in ("title", "url", "source")} if mine else {}

    def start(self, person, channel, action, work, began=None):
        account, owner = person.account + channel, person.account
        key = digest([account, action["operationId"]])
        adding = action["kind"] == "addPlan"
        with self.lock:
            known = self.jobs.get(key)
            # After a restart the same request simply starts again.
            if adding and (not known or known["account"] is None):
                require(
                    not self.busy(action.get("title")),
                    "An experiment with this name is being added. Choose another name.",
                )
                self.drop(owner, key=key, title=action.get("title"))
            # Forget old results. The register still recognises their operation IDs.
            for old in [k for k, j in self.jobs.items() if j["future"].done()][:-50]:
                del self.jobs[old]
            job = self.jobs.get(key)
            if job:
                require(job["action"] == action, "Operation ID already used for different data.")
                return key, job["future"]
            future = Future()
            job = dict(action=action, future=future, account=account, owner=owner)
            job.update(channel=channel, via=person.via, began=began or time.time())
            self.jobs[key] = job
            if adding:
                self.note(key, job=job)

        def run():
            try:
                result = work()
                if adding:
                    self.note(key)
                future.set_result(result)
            except BaseException as exc:
                # When the server stops, its model stops too. That is no failure of the plan.
                if adding and not self.board.closing:
                    self.note(key, error=reason(exc))
                future.set_exception(exc)

        # A daemon thread lets the gateway stop during a draft. Nothing is saved until the end.
        threading.Thread(target=run, daemon=True).start()
        return key, future

    def find(self, account, key):
        with self.lock:
            job = self.jobs.get(key)
        require(job and job["account"] == account, RESTARTED)
        return job["future"]

    def imports(self, owner):
        """New plans being drafted, so every dashboard can show them before they are saved.

        The whole team sees a running or finished import. Only its owner sees a failure.
        """
        with self.lock:
            jobs = [(k, j) for k, j in self.jobs.items() if j["action"].get("kind") == "addPlan"]
        found = []
        for key, job in jobs:
            item = dict(
                id=key,
                title=str(job["action"].get("title", "")).strip()[:160] or "New plan",
                seconds=int(time.time() - job["began"]),
            )
            if job["future"].done():
                failure = job["future"].exception()
                if failure and job["owner"] != owner:
                    continue
                item.update(
                    dict(error=reason(failure)) if failure else dict(run=job["future"].result())
                )
            found.append(item)
        return found


class DocWatcher:
    """Keep promises in step with each linked Google Doc until its run is recorded.

    A change pauses the signatures at once. The promises update after the text has stayed the
    same for a full interval, so half-typed edits are never drafted and an undo loses nothing.
    """

    def __init__(self, board):
        self.board = board
        self.status = {}

    def start(self):
        def loop():
            while True:
                time.sleep(CHECK_SECONDS)
                try:
                    self.check()
                except Exception as exc:  # A failed pass must not end all later checks.
                    print("Google Doc check failed:", repr(exc), file=sys.stderr, flush=True)

        threading.Thread(target=loop, daemon=True).start()

    def describe(self, run):
        known = self.status.get(run["id"], {})
        return {k: known[k] for k in ("error", "updating") if known.get(k)}

    def check(self):
        state = json.loads(self.board.raw())
        allowed = self.board.allowed_docs
        runs = [
            r
            for r in state["runs"]
            if boards.follows_doc(r) and (allowed is None or r["doc"] in allowed)
        ]
        for gone in self.status.keys() - {r["id"] for r in runs}:
            del self.status[gone]
        for run in runs:
            known = self.status.setdefault(run["id"], {})
            try:
                raw = boards.read_plan(run["doc"])
                text = plans.original(raw, state.get("published", {}).get(run["doc"], []))
            except Exception as exc:
                self.fail(known, "Could not read the Google Doc.", exc)
                continue
            if known.get("unread"):
                known.update(error=None, unread=False)
            self.follow(run, known, digest(text))

    def follow(self, run, known, current):
        if current == run["plan"] and not run.get("sourceChanged"):
            known.clear()
            return
        if current != run["plan"]:
            if not run.get("sourceChanged"):
                self.act(run, "checkSource")
            if known.get("seen") != current:
                known.clear()
                known["seen"] = current
                return
            if time.monotonic() < known.get("retry", 0):
                return
        known.update(updating=True, error=None)
        try:
            self.act(run, "updateSource")
            known.clear()
        except Exception as exc:
            known.update(updating=False, retry=time.monotonic() + RETRY_SECONDS)
            self.fail(known, "Could not update the promises.", exc, unread=False)

    def fail(self, known, message, exc, unread=True):
        reason = str(exc) if isinstance(exc, RuleError) else ""
        at = datetime.now(UTC).strftime("%H:%M UTC")
        known.update(unread=unread, error=" ".join(filter(None, (message, reason, f"({at})"))))
        print(message, repr(exc), file=sys.stderr, flush=True)

    def act(self, run, kind):
        action = dict(kind=kind, run=run["id"], operator=ACTOR)
        self.board.execute(action, ACTOR, channel="automatic")
