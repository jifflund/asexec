# Full test · Docker setup, invitations, dashboard and MCP

**Run the two setup tests first, in order, on every round.** A passing unit test, a
preloaded database or a screenshot of a sign-in page cannot substitute for either.
Record PASS, FAIL or BLOCKED for each check. If either setup test fails, preserve the
evidence, fix the cause and repeat from an empty project before the detailed workflow.

## Before running anything

Use a test machine with Docker Engine and Docker Compose. Record the commit, image IDs,
Compose version and operating system. Choose an unused private project name and port
for each run. Inspect existing projects and volumes before starting. Never reset a
shared database. No existing AsExec accounts, invitations, signing keys, browser storage
or agent credentials may be reused. No preinstalled Python, database or mail service
should be needed to start. Run with the active harness selected explicitly, without a
default or fallback. This verification uses OpenAI Codex.

Obtain three distinct Google Docs privately. Check permission to read them, capture their
text and revision independently and leave them unchanged. Never put links, raw credentials,
invite secrets or keys in Git, screenshots, logs or the test report. For offline onboarding
use a small pasted plan first. Exercise live Docs and model access separately. A fixture,
cached draft or a pasted copy cannot count as a live import. No public inbound route
is required. Document the outbound connection used for the three live reads and model.

## Gate A · individual on a clean machine

Follow the [Docker guide](../../../docker/README.md) from the checkout root.
Use a new shell for each project. Replace the example project names and ports
with unused values. Substitute the chosen port in all client URLs. Do not inherit a team or live override during initial setup.

```sh
export COMPOSE_PROJECT_NAME=ax-solo-01 ASEXEC_PORT=18787 COMPOSE_FILE=compose.yaml
docker compose config --quiet
docker compose up -d --build --wait && docker compose exec app python -m examples.dashboard.container owner
```

Keep the last line private. The owner link expires after 15 minutes. Opening it
does not create a user. Before accepting it, run this independent check in the
same shell. The expected result is `0|0|0`. Repeat on each new team project.

```sh
docker compose exec -T db psql -U postgres -d asexec -Atc "
  SELECT (SELECT count(*) FROM member),
         json_array_length(convert_from(payload,'UTF8')::json->'keys'),
         json_array_length(convert_from(payload,'UTF8')::json->'runs')
  FROM head WHERE id=1"
```

1. Time the startup command above. Check the
   health of PostgreSQL and the app, inspect published ports and open the local dashboard.
   Only loopback may accept connections. Confirm a second machine cannot connect.
2. Before first use query PostgreSQL directly. Expect zero people and zero experiments.
   Open the link locally. Enter your name and title and choose **Create workspace**.
   Save your private key through **People & keys → Connect agent** to encrypted
   storage. Generate a token on this device with **Replace and save token**.
   Configure the operator's agent using the Docker guide. Verify its identity.
   Try a second claim from another window. Only one owner may exist. No sample,
   automatic, external or switchable identity may appear in the UI, MCP or database.
3. Click **Add plan**, name a short plan and paste text with a leading blank line
   and two duties. **Review plan** must highlight only the first duty and the
   right source line. Click **Add plan** and sign the approval. Verify the entire
   plan, including the second duty, through MCP and PostgreSQL. Add a before-run
   promise for that second duty with a proof requirement, sign, add evidence and
   sign the evidence. Independently repeat with `create_experiment` using
   `kind: snapshot`, `get_signing_packet`, local signing, `submit_signature`
   and `submit_evidence`. Check history and refusal of invalid signatures.
   No external connection or model review should be needed for manual promises.

4. Follow [Connect Google Docs and OpenAI explicitly](../../../docker/README.md#connect-google-docs-and-openai-explicitly)
   with this project, private allowlist and `compose.codex.yaml` for Codex.
   Verify an unlisted Doc fails before reading it. Add **all three live
   Docs** separately. Use the dashboard for the first, MCP for the second and both
   for the third. Check the clock, saved text, sources and under-ten-minute limit for
   each. Every duty goes to the sole owner even if the document names other people.
   Keep original role requirements in the text. Signing a review never proves that
   an external party gave consent. Inspect for missing or altered duties.
5. Restart the services, then recreate containers without deleting volumes. Recheck
   identity, access, requests, signatures, history and all three experiments. Repeat
   startup without duplicating data. Check that missing authorization, a bad URL and
   an interrupted import fail clearly and never leave a partially completed record.
6. Exercise optional expansion to a team on that same installation. Back up
   the signing key before changing origins. Keep the project name and database.
   Add the team override below before the selected model override. Sign in on
   HTTPS with the saved key and renew the local agent token. Check the old token
   is refused and the previous approvals verify. Preserve the
   owner, prior signatures and records. No second operator may gain access until
   their invitation is accepted. Also run Gate B from scratch.

## Gate B · team on a private LAN or VPN

Use [the LAN and disposable inbox instructions](../../../docker/README.md#invite-a-team-on-a-private-network)
to supply `ASEXEC_BIND`, `ASEXEC_HOST`, `ASEXEC_TLS_DIR`, `ASEXEC_SMTP_HOST`
and `ASEXEC_SMTP_FROM`. Use an isolated private address, a test certificate
trusted by the clients and Mailpit. Do not use production mailboxes.

```sh
export COMPOSE_PROJECT_NAME=ax-team-01 ASEXEC_PORT=18788 ASEXEC_MAIL_PORT=18025
export COMPOSE_FILE=compose.yaml:compose.team.yaml:docker/compose.mailpit.yaml
docker compose config --quiet
docker compose up -d --build --wait && docker compose exec app python -m examples.dashboard.container owner
```

Inspect the test inbox at http://127.0.0.1:18025 on the Docker host. Confirm
ordinary browsers on the LAN can reach only the team origin. Use a trusted
private CA or pin the exact disposable leaf certificate during automation.

1. Use a second fresh Compose project. Start the team deployment on an explicit
   private address with trusted HTTPS and a test SMTP inbox. Create only the owner.
   Check that the service rejects unsafe binds and that the database and mail
   test UI are never published to the LAN. From a second client on the test LAN
   verify the site is reachable. Check an unrelated network cannot reach it.
   A private network alone never authenticates a user.
2. As owner open **People & keys → Invite**. Enter a name, title and email and send.
   Separately use the owner's MCP tool `invite_person` to send a second invitation
   to a different mailbox. Supply `name`, `title`, `email` and a new UUID as `operationId`. The invite is the enrollment path. No follow-up account,
   directory, key-approval or CLI grant step should be required of the operator.
3. Inspect delivery through the actual test mailbox for each recipient. Match the
   envelope, subject, private origin, expiry and sender. Never email a reusable
   credential. A mail scanner opening the link must not redeem it. Follow the link
   in a fresh browser, accept explicitly and verify sign-in. Compare the person's
   name, title, key ID, membership and access in the UI, MCP and PostgreSQL. Verify
   the two recipients can see the same workspace and act as themselves.
4. Check before and after acceptance. Pending invitations cannot sign or receive
   assignments. Test duplicates, including case differences, SMTP failure and retry,
   expired, cancelled, altered and already used links, simultaneous acceptance and
   a restart with an invite outstanding. Expect at most one account per invitation
   and one delivery per successful operation. Refuse invitations by non-owners in
   both channels. Attempt manual creation and self-promotion with the same credentials.
5. Create credentials on each participant's own device. Keep private keys and agent
   tokens local. Check no secret is returned by list, audit or history tools or stored
   as plaintext on the host. An agent token cannot open the browser. Test missing,
   wrong and revoked credentials. Invite and enroll a fourth disposable participant. Remove that member and
   check their sessions and MCP access immediately. Count active device rows
   separately from agent grants (`member.agent=1`). Leave at least three accepted members for the later steps.
6. Connect the selected live overlay as in Gate A. Import all three Docs again into the team register. Compare assignments to the
   active roster and job titles for every promise. Test a named member, a role-only
   duty, a tie, an outsider, an inactive member and a job with no exact match.
   Require an accountable active member and an explanation of uncertain choices.
   An invitation, a plan or a model response must never create another signer.
   A new import after a roster change must use the new roster. Older signed records
   must remain intact. Have each member sign their own requests. Watch both other
   clients update without reload.

## Docker operations in both gates

For a busy port, require a clear startup failure. After freeing it, use
`docker compose up -d --force-recreate --no-deps --wait app` with a healthy
database. Confirm `docker compose port app 8787` and make a real request.

Use `docker compose config --quiet`, `ps`, `logs`, `restart`, `stop`, `start`,
`down` and `up -d --wait` with the same project and configuration. Inspect logs
privately for leaks. Test a busy port, unavailable database and recovery, container
replacement, repeat migrations, [backup and restore](../../../docker/restore.md) into an isolated project.
Check previous sessions, data and evidence after each restart. Restore must never
silently restore access for a departed member. Verify a second organization's
tokens and links are rejected. Stop all test services and remove only disposable
test volumes after preserving sanitized evidence. Never run a global prune.

## Detailed test after both gates pass

One long test of the whole product. It takes three real Google Docs from invitation acceptance to
"All done", once in the dashboard, once over MCP and once switching between them. Every action
is checked five ways. It repeats until three rounds in a row find nothing wrong.

Follow the owner and the invited members throughout the workflow.

- **The lead wants it finished.** John signs his promises, edits a few, adds all the evidence he
  can and follows up on outstanding requests. Each teammate signs personally.
- **Everyone else has their own part.** Mary and the others see what is theirs, sign it, decline
  what is wrong and contribute evidence they collected. Any member may add evidence.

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
| The launcher, server and database | The exercise uses role labels and private test inboxes. |
| The Google Docs, read live and never changed | The evidence text. It is invented. |
| The model that drafts the promises and reviews evidence | The experiment. Nothing is run. |
| Clicks and typing in a real browser | |
| MCP calls with each person's own agent token | |
| Keys generated on each device and all signatures | |

Use a new private register in every round. Never run this against a register people use.
Never sign as a real person. Experiment names start with `TEST`.

## How a round works

Each detailed round uses a fresh team register, three Docs and three ways of working. Use Gate B startup and live connection for it. Step 1 below is its enrollment. Do not preload the three imports.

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

The channel rule begins after setup and enrollment. Where both channels are required, cover each in its designated round. Exercise refused mutations on both channels in every round. Start with zero experiments in the detailed register. It grows to three. The second and third import while the first
is being worked on. Work on one must never change another.

### People

John, Mary and Casey are shorthand in this document for the newly enrolled lead,
reviewer and third signer. Use actual enrolled names in the product. Add them through setup and accepted
invitations only. Use isolated mailboxes and devices. No test identity ships with
the product. John is the owner. Mary and Casey are ordinary members.

## Check every action five ways

Do this after **every** change: each add, edit, delete, signature, decline, comment, piece of
evidence and correction.

1. **Database.** Read PostgreSQL directly in a separate transaction. The change is there.
2. **MCP.** Read with a different member's agent, or an independent owner client in Gate A. It matches the database.
3. **Dashboard.** Read the visible page in a different browser session. It matches too, without a
   reload, also while a filter or a search is in use. The row you chose stays chosen.
4. **History.** There are new entries for this action and only this action. Each one shows
   **who** did it, **what** they did, and the **date and time** in UTC. The time falls between
   the start and end of the action. The entry says whether it came from the dashboard or MCP.
5. **Nothing else moved.** Earlier history is byte for byte the same. The other experiments did
   not change.

Who means the person who acted. Only the assigned signer can approve. When somebody
adds evidence to another person's promise, their own name shows, not the signer's.

## The steps

Each step says what to do each way and what must be true after. "Don't be fooled by" lists how
the step could look right and be wrong.

### 1 · Invite and verify members

Repeat Gate B's UI and MCP invitations on this new register. Check the time,
initiator and channel of invitation, acceptance and membership changes. Compare each
public key with its local signing key. Reject a duplicate name and email. Change a
title in one channel and verify the other. Verify each directory change appears once.
Ordinary members cannot change anyone else's profile or elevate their own privileges.
Check token rotation, revocation and removal with a separate disposable invitee.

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
- It has at least one current member as signer. Flag uncertain matches for review.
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

Reject an attempted assignment to an outsider. Change an assigned member to John, with a reason.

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

**Deleting a promise.** Prior signers decide. When nobody has signed, ask all current assigned signers. Use a promise with three signers.
John deletes it each time, with a reason.

| Situation | What happens | Must be true |
| --- | --- | --- |
| Nobody signed | Its signers are asked | It stays until they approve. Forging `administrator: true` cannot bypass this |
| John and Mary signed, the third did not | John and Mary are asked, the third is not | It stays and blocks the run. The page and MCP name who still has to approve |
| The same, and John approves | Mary is still asked | One approval is not enough |
| The same, and Mary declines | It stays | John's and Mary's signatures on the promise still count |
| John asks again, then withdraws | It stays | Nobody has to approve any more |
| Edit the wording, then delete before anyone signs again | John and Mary are asked | Editing first is no way around them |
| Both approve | Gone from the list | **Edited & deleted** keeps its text, the reason, who asked, who approved and when |
| All assigned members left before anyone signed | Gone at once | Nobody has to approve what nobody could sign |

Editing works the same way. An edit needs no approval, and whoever signed the old wording signs
the new one.

Cover each case in the dashboard and MCP rounds. Use a disposable invitee for the departure case.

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

**One person, two windows.** Sign out in one window while John is typing in the
other in the same browser profile. Submitting the draft must fail. Sign in again
with John's device key. Check that no action changed identity or silently saved.
Use Mary's separate device to try the same operation ID. Confirm the history
records the correct account. Check browser Back and Forward with unsaved text.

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

### 10 · Separate members and sessions

| Dashboard | MCP |
| --- | --- |
| Sign in separately as Mary, then Casey | Use their own agent tokens |

Must be true:

- The page and audit identify the actual signed-in account. No impersonation control is available.
- Their promises are marked as theirs and come first. John's are not.
- They can sign theirs, decline one, add evidence and correct evidence.
- Declining asks why. The promise shows as declined to everyone, with who, when and the reason, in
  the dashboard and over MCP. It can be edited and signed again.
- Nobody can sign as someone else, including the owner.

### 11 · Try to sign for someone else

Use both an owner and an ordinary member. Check the dashboard has no switch,
admin override or **Sign for** action. Attempt a direct dashboard POST with
`administrator: true`, a different operator, a fabricated choice or a receipt
for another person. Try MCP `get_signing_packet` with `cover: true` and
`submit_signature` with `forSigner`. All impersonation attempts must fail.
Verify the request is still open and no approval was recorded. Have the assigned
person sign it. Verify the exact signer, key, timestamp and prior refusal record.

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
- No automatic accounts, unsigned substitutes or unresolved evidence remain.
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
  keys, invitations and refused attempts. Each has who, when, from where and why, and the whole old and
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
| Agent token replaced | Old token stops working, key stays the same | All earlier signatures still verify |
| Lost browser profile | Restore the signing key locally and prove possession | Signatures still verify |
| Person removed | Their open duties need a current signer | Earlier valid signatures and attribution remain |
| Reinvitation | A new single-use invitation and device key are required | No older session, token or receipt can act as this person |

Try changing another member's name, uploading a replacement public key, removing
the owner's key, approving an arbitrary key and using `removeKey` for an older
key. Verify these legacy directory operations cannot bypass device enrollment.
Test title changes and removal both ways. Compare directory history, journal,
time, actor and channel. Separately retain the legacy gateway regression checks
for corrected names, current and old key revocation and recorded-run validity
in `tests/google_docs_demo/test_team.py`. Do not enable those powers in Docker.

Then record a run and remove a signer before they sign their evidence.

- [ ] The UI and MCP identify the missing signer. They never offer proxy signing.
- [ ] The departed member cannot sign with a previous session, key or agent token.
- [ ] The run stays incomplete while an assigned signature is missing. No invented
      identity, owner signature or name reuse may clear that requirement.
- [ ] A message about one experiment never stays on screen over another experiment.

## Read the promises like a skeptic

Put the Doc and the promises side by side. Take each sentence of the plan and ask who has to do
something, then find the promise. Then take each promise and ask:

| Question | It is a fault if |
| --- | --- |
| Is anything missing? | The plan gives someone a duty that no promise covers |
| Is it said twice? | Doing one promise would always satisfy another |
| Is it true to the plan? | It invents a duty, number or external party, changes a requirement or confuses an internal coordinator with the required party |
| Is it the right person? | The assigned member lacks responsibility, or an external duty was silently transferred instead of requiring the member to obtain proof |
| Is it the right time? | Proof is due after the run for something that must be safe before it |
| Is the proof right? | The proof would exist even if the promise was broken, or lets someone skip a part without saying so |
| Could a new colleague do it? | They would have to ask what it means |

Quote the plan privately for every fault. Redact private details from public evidence. Without a quote it is an opinion, not a fault. Judge each Doc by
its own text. Never tune the prompt to these three Docs.

## Bugs and the three-round rule

Review this document in three independent passes before execution. In each pass
check the complete document against the requirements, commands and actual UI,
including negative tests. Reset the documentation count after every change.
Record the findings of each pass. Separately, run both setup gates and every
detailed step three times consecutively on unchanged code. Any bug, test change
or missing evidence resets that count. A blocked gate earns no credit.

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

- Select the active harness explicitly. For this run set `HARNESS=codex` and
  `ASEXEC_REVIEWER=codex` and use the Codex Compose overlay for live tests. There is no default or fallback. If the selected client is unavailable
  or unknown, report BLOCKED. Use the same client for drafting, independent review, evidence
  review and plain-language checks.
- Run Gate A and Gate B from the top of this document with distinct Compose project names.
  Record initial and final row counts, mail delivery and redemption, port bindings,
  time to first usable page, time per Doc, and the first failing action in each attempt.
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
- Report which physical machines, isolated network clients and emulated phone sizes were tested.
- The evidence is invented, so this proves the record keeping, not that a real run was safe.
