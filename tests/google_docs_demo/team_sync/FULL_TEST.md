# Full test · every step, in the dashboard and over MCP

One long test of the whole product. It takes three real Google Docs from "add a person" to
"All done", once in the dashboard, once over MCP and once switching between them. Every action
is checked five ways. It repeats until three rounds in a row find nothing wrong.

It follows two people who both have to get their work done:

- **The lead wants it finished.** John signs his promises, edits a few, adds all the evidence he
  can and signs for others as Administrator. Nothing makes him wait while he has work left.
- **Everyone else has their own part.** Mary and the others see what is theirs, sign it, decline
  what is wrong and add evidence that John cannot.

Assume the product is broken and try to prove it. A step passes only when the saved record
shows it, never because a button worked or a reply said "saved".

- [What is real](#what-is-real)
- [How a round works](#how-a-round-works)
- [Check every action five ways](#check-every-action-five-ways)
- [The steps](#the-steps)
- [Read the promises like a skeptic](#read-the-promises-like-a-skeptic)
- [Bugs and the three-round rule](#bugs-and-the-three-round-rule)
- [Run it](#run-it)
- [Limits](#limits)

## What is real

| Real | Not real |
| --- | --- |
| The launcher, server and database | The people. John Smith and Mary Jones are invented. |
| The Google Docs, read live and never changed | The evidence text. It is invented. |
| The model that drafts the promises and reviews evidence | The experiment. Nothing is run. |
| Clicks and typing in a real browser | |
| MCP calls over HTTP with each person's own access code | |
| Keys made on this computer, and every signature | |

Use a new private register in every round. Never run this against a register people use.
Never sign as a real person. Experiment names start with `TEST`.

## How a round works

Each round has one register, three Docs and three ways of working.

| Round | Doc 1 | Doc 2 | Doc 3 |
| --- | --- | --- | --- |
| 1 | Dashboard | MCP | Mixed |
| 2 | MCP | Mixed | Dashboard |
| 3 | Mixed | Dashboard | MCP |

After three rounds every Doc has been done every way, nine full runs in all.

- **Dashboard** · every change is a click. MCP only reads.
- **MCP** · every change is an MCP call. The browser only reads.
- **Mixed** · each change uses the other way from the one before. What starts in one must
  finish in the other.

The register grows from one experiment to three. The second and third import while the first
is being worked on. Work on one must never change another.

### People

| Person | Title | Added with | Key |
| --- | --- | --- | --- |
| John Smith | Lead experiment runner | Dashboard | Made on this computer |
| Mary Jones | Safety Reviewer | MCP | Made on this computer |
| Fake CEO and the other fake people | Their job | Already there | Already there |

John leads and has Administrator. Mary and the fake people each do their own part.

A new workspace starts with seven fake people, one for each role in the team: CEO, CTO, Experiment
Lead, Safety Reviewer, Infrastructure Lead, Run Owner and Backup Run Owner. No real person is in it
and nobody from outside the team. Afterwards People holds only them and whoever someone added. An
import adds nobody, whatever names the plan has. What a partner must agree to is a promise of the
person in the team who has to get it.

## Check every action five ways

Do this after **every** change: each add, edit, delete, signature, decline, comment, piece of
evidence and correction.

1. **Database.** Open the register file directly, not through the server. The change is there.
2. **MCP.** Read it with a different person's access code. It matches the database.
3. **Dashboard.** Read the visible page in a different browser session. It matches too, without a
   reload, also while a filter or a search is in use. The row you chose stays chosen.
4. **History.** There are new entries for this action and only this action. Each one shows
   **who** did it, **what** they did, and the **date and time** in UTC. The time falls between
   the start and end of the action. The entry says whether it came from the dashboard or MCP.
5. **Nothing else moved.** Earlier history is byte for byte the same. The other experiments did
   not change.

Who means the person who acted. When John signs for someone, both names show. When somebody
adds evidence to another person's promise, their own name shows, not the signer's.

## The steps

Each step says what to do each way and what must be true after. "Don't be fooled by" lists how
the step could look right and be wrong.

### 1 · Add people

| Dashboard | MCP |
| --- | --- |
| People & keys → **Add person** → name and title → **Add person** | `manage_people` with `kind: upload`, `revision: 0`, name and title |

Must be true:

- A private and a public key file exist on this computer. Only this user can open the private one.
- The person is in the database, in `list_people` and on the People page, with that name and title.
- They can sign at once. Nobody is asked to choose a key file.
- The same name again is refused, in both.
- A title changed in one shows in the other. **People history** shows each change once, with who
  and when. Adding a person is one entry, not an entry for the person and one for the key.
- A person removed in one is gone in the other. People history still shows them.
- With **Admin: Off** you can change your own name, title and key, and nobody else's.
- An agent's code opens MCP and is refused by the dashboard, which says so.

Don't be fooled by: a key file that does not match the public key in the register. Compare the
key IDs. Search the database, the page, the MCP replies and the server log for the private key.
It must be in none of them.

### 2 · Add the experiment

| Dashboard | MCP |
| --- | --- |
| **Add plan** → name → Google Doc link → **Add plan** | `create_experiment` with `kind: addPlan`, title and url. Repeat the same call until `saved` is true |

Must be true:

- The list shows the experiment as importing straight away, with a running clock. Other people
  can keep working meanwhile.
- The promises arrive in **under 10 minutes**. Record the time.
- The saved plan text is the same as the Doc, word for word.
- A name already in use is refused at once, before any drafting, whatever its capital letters.
- The same Doc under a new name makes a separate experiment.
- Restart the server while two are importing, one from each side. The restart is quick. Both carry
  on by themselves and are saved once. The waiting agent only has to repeat its call.
- Stop the model while one is importing. It shows as failed, with the reason, only to whoever
  started it. **Try again** has the name and plan filled in. **Remove** makes it go away for good.

Don't be fooled by: an import that saves the link instead of the plan, or stops halfway and
saves a few promises.

### 3 · Check the promises by rule

Must be true for every promise:

- It has an ID, a title, at least one thing to do, a deadline and a reason.
- It names the proof, unless signing is the proof. If a part is needed only sometimes, the proof says
  when. "Any new label" is a fault, because someone who forgot it would still look finished.
- It has at least one signer. If a job has nobody, it is left open with a note that says so.
- It points to a real passage in the plan.
- No two promises say the same thing. No numbered section of the plan is left out.
- The promises are numbered P1, P2, P3 and so on, with no number skipped, also if the plan has labels
  such as P7 of its own. No draft number is left in any text.

### 4 · Read the promises as an agent

Follow [Read the promises like a skeptic](#read-the-promises-like-a-skeptic). A second agent
that did not write them reads them against the Doc. Then the tester reads both. Rules cannot tell
whether a promise makes sense.

### 5 · Go through each promise

| Dashboard | MCP |
| --- | --- |
| Open the first promise. Press **→** until the last one | `get_promise` for each ID |

Must be true: both show the same title, steps, proof, deadline, reason, signers and source. Each
promise comes up once, in the same order as the list. Evidence is asked for only where the
promise needs it.

### 6 · Fix signers

The plan can name someone who is not in People. Change that signer to John, with a reason.

Must be true: signatures are then requested by themselves. The old signer stays in history.

### 7 · Sign your own

| Dashboard | MCP |
| --- | --- |
| Blue button → **Approve & sign** on each | `get_signing_packet`, sign with your key, `submit_signature` |

Must be true:

- The blue button counts exactly the promises waiting for you.
- Yours come first in the list. Each one shows your name and the time once signed.
- The signature verifies against your public key. Check it outside the product's own code path.
- A signature made with someone else's key is refused.
- Signing twice is refused or changes nothing.

### 8 · Edit, add, delete and comment

Do this after signing, so a wrong reset is visible.

| Do | Must be true |
| --- | --- |
| Edit the wording of a signed promise | Only that one needs signing again. All others keep their signatures |
| Add a promise | It gets the next ID and only it needs signing |
| Add, change and remove a comment | Each is in history with who and when. No signature changes |
| Rename the experiment, from a Doc or from pasted text | Every signature and all evidence stay. Everyone sees the new name. History has the old and new name, who and when |
| Give it a name that another experiment has | Refused. Nothing changes |
| Sign a request that was read before the rename | The signature counts |

**Deleting a promise.** Only people who signed it have a say. Use a promise with three signers.
John deletes it each time, with a reason.

| Situation | What happens | Must be true |
| --- | --- | --- |
| Nobody signed, Admin on | Gone at once | No request and no waiting. Everyone else's work stays |
| Nobody signed, Admin off | Its signers are asked | It stays until they approve. Over MCP, Admin is always on |
| John and Mary signed, the third did not | John and Mary are asked, the third is not | It stays and blocks the run. The page and MCP name who still has to approve |
| The same, and John approves | Mary is still asked | One approval is not enough |
| The same, and Mary declines | It stays | John's and Mary's signatures on the promise still count |
| John asks again, then withdraws | It stays | Nobody has to approve any more |
| Edit the wording, then delete before anyone signs again | John and Mary are asked | Editing first is no way around them |
| Both approve | Gone from the list | **Edited & deleted** keeps its text, the reason, who asked, who approved and when |
| No signer has a key | Gone at once | Nobody has to approve what nobody could sign |

Editing works the same way. An edit needs no approval, and whoever signed the old wording signs
the new one.

Every one of these can be done completely in the dashboard and completely over MCP. Only Admin
off is a dashboard setting.

**Two people at once.** Mary saves something while John has a window open.

| Mary | John |
| --- | --- |
| Comments, or edits another promise | His open window still saves. Nothing either of them did is lost |
| Edits the same promise first | His save is refused. It says Mary edited it. What he typed stays on screen |
| Nothing more | He goes back and edits again. He sees Mary's text, not the old one |
| Changes the same comment first | His save is refused and says so. An edit of the promise is no reason to refuse |
| Comments while he only reads a promise | The comment appears by itself. What he had open stays open |
| Edits another promise after he read a request | He can still sign what he read |
| Edits other promises while one waits to be deleted | She can. Only the promise that may be deleted is on hold |

**One person, two windows.** Switch to Mary in one window while John is typing in another.

Must be true: the other window says it now acts as Mary and keeps what was typed until the page
is reloaded. Nothing is ever saved under the wrong name. Back and Forward move between the list,
experiments and steps, and never throw away typed text.

### 9 · Add evidence without waiting

Do this while other people still have promises to sign.

| Dashboard | MCP |
| --- | --- |
| Blue button → outcome and evidence → **Save & request signatures**, or **Add evidence** on any promise | `submit_evidence` |

Must be true:

- As soon as your own promises are signed you can add evidence to **any** before-run promise,
  yours or not, signed by its owner or not.
- The list, the promise and its history show who added the evidence and when.
- No outcome is chosen for you. A click outside the window does not throw away what you typed.
- Evidence after the run cannot be added yet.
- The only thing left for you is other people's work, and the page says whose.
- Empty evidence, or evidence that does not fit the promise, is refused. It says what to add for
  each promise. Adding that is enough.

### 10 · Be someone else

| Dashboard | MCP |
| --- | --- |
| Name at top right → **Switch** → pick Mary, then a fake person | Use their own access code |

Must be true:

- The page says who you are now. The switch is recorded with who really signed in.
- Their promises are marked as theirs and come first. John's are not.
- They can sign theirs, decline one, add evidence and correct evidence.
- Declining asks why. The promise shows as declined to everyone, with who, when and the reason, in
  the dashboard and over MCP. It can be edited and signed again.
- Nobody can sign as someone else without Administrator.

### 11 · Sign for others as Administrator

| Dashboard | MCP |
| --- | --- |
| **Admin: On** → See what's unsigned → **Sign for …** | `get_signing_packet` with `cover: true`, then `submit_signature` with `forSigner` |

Must be true:

- With **Admin: Off** there is no Sign for button, and the server refuses it too.
- History says "John Smith, as Administrator, signed the promise for Fake CEO", with the time.
- The promise shows it as well. It never looks as if the other person signed.
- It is John's key on the signature, not theirs.

### 12 · Ready to run

Must be true:

- It says **Don't run yet** until the very last promise and before-run evidence signature.
  Check one signature before the end.
- Then it says **OK to run now** in green, by itself. MCP says `pre: true`.
- Recording a run before this is refused.

### 13 · Restart the server

Stop it and start it again. The database, both views and every sign-in are the same as before.
Carry on from here.

### 14 · Record the run

| Dashboard | MCP |
| --- | --- |
| **Record completed run** → which run → **Use current time** | `record_run` with `kind: beginPost` |

Must be true: who recorded it and when is shown. Promises and before-run evidence are now locked.
An edit is refused. The status says the run ended and is not finished.

### 15 · Evidence after the run

Must be true:

- Anyone can add evidence to any after-run promise.
- An outcome other than "fulfilled" does not turn green, even when everyone signs it. The status
  names the promise that did not pass.
- Corrected evidence needs signing again. History keeps the old text, who changed it and why.
- Removed evidence opens the item again.

### 16 · All done

Must be true:

- The status is **All done** in green. Every promise is green. MCP says `post: true`.
- Nothing is pending for anyone.
- The one exception is evidence a fake person recorded. It says **Simulated**, on purpose.
  When a real person replaces it, it turns green. In this test none is left at the end.
- **View final report** opens and agrees.

### 17 · Audit the whole record

Read all of it, not a sample.

- Every entry in the database is on the screen and in MCP, in the same order, with who, what,
  date, time and dashboard or MCP. Nothing is extra and nothing is missing.
- On screen each entry is a plain sentence with the old and new text below it. The lines that
  changed are marked. Entries of one save are shown as one, with all their numbers.
- The same is true for each promise's own history, People history and Workspace activity. Clicks
  and reads only show there when asked for.
- One change has one time: in the history, in **Edited & deleted** and on the promise itself.
- Count the actions this test took. Every one has its entry, including the refused ones. A refusal
  about a promise names the promise.
- **Export audit** has every action exactly once: changes, signatures, evidence, comments, people,
  keys, switches and refused attempts. Each has who, when, from where and why, and the whole old and
  new text. It has no clicks, no copies of unchanged promises and nothing twice. `export_audit` gives
  the same entries. Compare it with the database, not with the screen.
- The short history an agent reads says who, what, when, from where and why, with the old and new
  text. One page is short enough to read at once.
- Ask the selected assistant over MCP, in plain words, who changed one promise, when and why, and who added its
  evidence. Every name, time and reason in the answer matches the database.
- Every signature verifies with the signer's public key.

### 18 · Delete and restore the experiment

Delete it with a reason, find it under Deleted, and restore it. Its signatures and history are
unchanged. Both actions show who and when, and the Deleted list does too. Its name can be reused
while it is deleted. It cannot be restored beside a new experiment with that name.

Rename it once more, now that it is finished. It is still **All done**.

### 19 · People change afterwards

Do this last, on the finished experiments and on one that has no run yet.

| Change | Open experiments | Finished experiments |
| --- | --- | --- |
| New title | Signatures stay | Still **All done** |
| Corrected name | Their promises show the new name and need signing again | Still **All done**, with the name they signed with |
| New key | Their signatures are needed again | Still **All done** |
| Person deleted | Their promises need a new signer | Still **All done** |
| Key revoked | Every signature made with that key stops counting | No longer complete if that key signed it, and it says why. What an Administrator signed for that person still counts |
| Old key revoked, one that was replaced before | Signatures made with the current key stay | The same as for a revoked key. The warning names these experiments first |

An old key is revoked on the person's page under **Advanced · old keys**, which is closed at first
and needs Admin. Over MCP send `removeKey` with only its `keyid`.

Must be true both ways, and each change is one entry in People history with who, what and when.
After a corrected name the person's own sign-in still works and shows the new name.

Then the hard case. Record a run, and let one signer leave before they signed their evidence.

- [ ] The list says **No key** for that person, and the page says an Administrator must sign for them.
- [ ] The blue button says **Sign for** that person and opens the signature in one click.
- [ ] The person who left can no longer sign, not even with their old key and code.
- [ ] After the Administrator signs, the run is **All done**, and history says who signed for whom.
- [ ] A message about one experiment never stays on screen over another experiment.

## Read the promises like a skeptic

Put the Doc and the promises side by side. Take each sentence of the plan and ask who has to do
something, then find the promise. Then take each promise and ask:

| Question | It is a fault if |
| --- | --- |
| Is anything missing? | The plan gives someone a duty that no promise covers |
| Is it said twice? | Doing one promise would always satisfy another |
| Is it true to the plan? | It adds a duty, number or person the plan does not have, or softens one it does |
| Is it the right person? | The signer is not the one the plan makes responsible |
| Is it the right time? | Proof is due after the run for something that must be safe before it |
| Is the proof right? | The proof would exist even if the promise was broken, or lets someone skip a part without saying so |
| Could a new colleague do it? | They would have to ask what it means |

Quote the plan for every fault. Without a quote it is an opinion, not a fault. Judge each Doc by
its own text. Never tune the prompt to these three Docs.

## Bugs and the three-round rule

**A bug is** anything that does not match this page, including a confusing label, a wrong or
missing name or time, a needless wait, or something possible one way and not the other. A fault
in the test itself is fixed too, and the round is run again.

1. Run a round.
2. For each bug, find the cause. Fix it in the shared rules if both ways are affected.
3. Add a small automatic test that fails without the fix.
4. Run all the other tests.
5. Start counting again from zero.

**Done means three clean rounds in a row on the same code.** A retry is not a clean round. Never
skip a failing check, loosen it, or wait longer to make it pass without knowing why.

## Run it

An agent runs this page from top to bottom. It is not a command. Say: "Run FULL_TEST.md with these
three Google Docs", and paste the links. Do not commit the links.

The agent must:

- Select the active harness explicitly. In Codex set `HARNESS=codex`. In Claude Code set
  `HARNESS=claude`. There is no default or fallback. If the selected client is unavailable
  or unknown, report BLOCKED. Use the same client for drafting, independent review, evidence
  review and plain-language checks.
- Export a fresh, unused `ASEXEC_HOME` path, `ASEXEC_KEYS="$ASEXEC_HOME/people"`, an unused
  `ASEXEC_PORT` and `ASEXEC_REVIEWER="$HARNESS"` for each round. Stop the server at the end.
  - In Codex, run `bash scripts/practice.sh start` in the background. It initializes the
    database on first start. Run `bash scripts/practice.sh codex` with the same environment
    for the assistant checks. Restart with the same home and port during that round.
  - In Claude Code, run `bash scripts/claude.sh init`, then `bash scripts/claude.sh start`
    and use the matching client for the assistant checks.
- Click the real buttons and call the real MCP tools. It may write throwaway helpers to do so. The
  helpers check this page. They do not replace it.
- Look at screenshots of every screen with its own eyes, wide and phone width. Checks on data miss
  a hidden button, cut-off text or a confusing sentence.
- Keep a list of every fault, its cause and its fix, including faults in the test.

## Limits

- MCP steps use the real protocol and each person's own code. They follow this script, so they do
  not show whether an assistant understands a plain request. Every run asks the selected assistant one such
  question, who changed what, and the mixed run also asks "what do I need to do next?". Both
  answers are checked. The `DEMO` test covers more.
- The Docs are never edited here. `IMPORT --write-doc` tests a Doc that changes.
- Time on other computers, phones and a shared team server is not tested.
- The evidence is invented, so this proves the record keeping, not that a real run was safe.
