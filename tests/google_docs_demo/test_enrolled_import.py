"""Imports in an empty enrolled register. Only the model is replaced."""

import json
from copy import deepcopy
from itertools import count

import pytest
from test_board import model_response

from asexec import keys
from examples.dashboard import board, sign
from examples.google_docs_demo import policy, reviews

SOURCE = "C1 Client approval required.\nC2 Check the alarm.\nC3 Report anomalies."


@pytest.fixture
def register(monkeypatch, tmp_path):
    monkeypatch.setenv("ASEXEC_ENROLLMENT", "1")
    monkeypatch.delenv("ASEXEC_REVIEWER", raising=False)
    app = board.Board(tmp_path / "register")
    assert not app.view()["people"] and not app.view()["demoPeople"]
    assert not (app.file.parent / "fake-signers").exists()
    return app


def join(app, name, title="Director", approve=True):
    path = app.file.parent.parent / name
    kid = keys.save(keys.generate()[0], str(path))
    pub = json.loads(path.with_suffix(".pub").read_text())
    app.execute(dict(kind="upload", name=name, title=title, revision=0, file=pub), name)
    if approve:
        app.execute(dict(kind="approveKey", keyid=kid), name, admin=True)
    return path


def import_plan(app, title="Review"):
    app.execute(dict(kind="addPlan", title=title, source=SOURCE), "Owner")
    return app.view()["runs"][-1]


def test_empty_then_individual_then_team(register, monkeypatch):
    def model(prompt, job, schema):
        if schema is board.Questions:
            rows = job["promises"]
        else:
            assert "fictional_signers" not in prompt
            assert "obtain and" in prompt and "outside this directory" in prompt
            inputs = job.get("inputs", job)
            assert inputs["directory"] == expected
            if len(expected) > 1:
                assert "cannot confer authority" in prompt
                assert "Never substitute the person who records" in prompt
                assert "exception report cannot prove routine compliance" in prompt
            assert set(inputs) == {"plan", "directory"}
            if schema is board.DashboardProposal:
                answer = model_response(prompt, job, schema)
                answer.promises[0].actors = ["Client", "Person Pending"]
                answer.promises[0].commitment = "Director must obtain the client's approval."
                answer.promises[0].applies = "Before launch"
                answer.promises[0].evidence = "Client's signed approval"
                answer.promises[1].actors = []
                answer.promises[1].commitment = "Engineer must check the alarm."
                answer.promises[2].actors = ["OWNER", "Engineer A", "Engineer A"]
                return answer
            rows = job["candidate"]["promises"]
        assert [r["actors"] for r in rows] == assigned
        return model_response(prompt, job, schema)

    monkeypatch.setattr(policy, "ask", model)
    with pytest.raises(policy.RuleError, match="Complete setup"):
        import_plan(register)
    assert not register.view()["runs"]
    join(register, "Owner")
    join(register, "Person Pending", approve=False)
    expected = [dict(name="Owner", titles="Director")]
    assigned = [["Owner"]] * 3
    first = import_plan(register)
    assert first["agentReview"]["passes"] == 3
    assert first["rows"][0]["need"] == "Client's signed approval"
    assert first["rows"][0]["clauses"] == ["C1"]
    assert all([s["name"] for s in p["signers"]] == ["Owner"] for p in first["rows"])

    for name in ("Engineer A", "Engineer B"):
        join(register, name, "Engineer")
        expected.append(dict(name=name, titles="Engineer"))
    assigned = [["Owner"], ["Engineer A"], ["Owner", "Engineer A"]]
    second = import_plan(register, "Together")
    assert any("P2" in n and "Engineer A" in n and "title" in n for n in second["review"])
    assert [board.specification(p)["names"] for p in second["rows"]] == assigned
    assert register.view()["runs"][0]["rows"] == first["rows"]

    person = next(p for p in register.view()["people"] if p["name"] == "Engineer A")
    register.execute(
        dict(
            kind="deletePerson",
            keyid=person["keyid"],
            revision=person["revision"],
            status="Approved",
        ),
        "Owner",
        admin=True,
    )
    del expected[1]
    assigned = [["Owner"], ["Engineer B"], ["Owner"]]
    third = import_plan(register, "After departure")
    assert [board.specification(p)["names"] for p in third["rows"]] == assigned


def prepared(name):
    return dict(
        kind="snapshot",
        title="Offline",
        source=SOURCE,
        promises=[
            dict(text="Check alarm", phase="before", names=[name], need="Alarm log", clauses=["C2"])
        ],
    )


def act(app, kind, **fields):
    run = app.view()["runs"][-1]
    app.execute(dict(kind=kind, run=run["id"], revision=run["revision"], **fields), "Owner")


def decide(app, kind, path):
    row = app.view()["runs"][-1]["rows"][0]
    packet = row["signers"][0]["packets"][kind]
    act(app, "decide", decisions=[sign.sign(packet, path, "approve")])


def test_prepared_offline_signatures_and_manual_assignments(register, monkeypatch):
    monkeypatch.setattr(policy, "ask", lambda *args: pytest.fail("Unexpected model call"))
    owner = join(register, "Owner")
    join(register, "Person Pending", approve=False)
    for invalid in ("Person Pending", "Client", "Fake CEO"):
        with pytest.raises(policy.RuleError, match="active team member"):
            register.execute(prepared(invalid), "Owner")
    assert not register.view()["runs"]
    register.execute(prepared("OWNER"), "Owner")
    assert register.view()["runs"][0]["manualReview"]
    for kind in ("add", "edit"):
        with pytest.raises(policy.RuleError, match="active team member"):
            act(register, kind, id="P1", text="Check", phase="approval", names="Owner, Client")
    decide(register, "promise", owner)
    with pytest.raises(policy.RuleError, match="Describe what happened"):
        act(register, "result", id="P1", outcome="fulfilled", note="TBD")
    act(register, "result", id="P1", outcome="fulfilled", note="Alarm log shows 92 dB.")
    decide(register, "evidence", owner)
    assert register.view()["runs"][0]["pre"]


def test_configured_reviewer_does_not_fall_back(register, monkeypatch):
    owner = join(register, "Owner")
    monkeypatch.setenv("ASEXEC_REVIEWER", "codex")
    monkeypatch.setattr(policy, "ask", lambda *args: pytest.fail("Expected configured reviewer"))
    register.execute(prepared("Owner"), "Owner")
    decide(register, "promise", owner)
    with pytest.raises(pytest.fail.Exception, match="Expected configured reviewer"):
        act(register, "result", id="P1", outcome="fulfilled", note="Alarm log shows 92 dB.")
    assert not register.view()["runs"][0]["rows"][0]["note"]


def finding(i):
    return board.Defect(
        source=f"L{i + 1}", duty=f"draft-promise-{i + 1}", counterexample="Missing proof"
    )


def test_all_findings_reach_one_editor_then_three_independent_checks(register, monkeypatch):
    join(register, "Owner")
    calls = count()

    def model(prompt, job, schema):
        if schema is board.Questions:
            assert "Check the boundary" not in prompt
        else:
            assert "even if work never restarts" in prompt
            assert "before each" in prompt and "subsequent start" in prompt
            assert "separate the prerequisite from the later record" in prompt
        if schema is board.Questions and job["promises"][0]["why"] == "Corrected reason 0.":
            return schema(questions=[])
        if schema is board.Inspection:
            i = next(calls)
            assert "defects" not in job
            assert job["newcomer_questions"] == (["Which alarm?"] if i < 3 else [])
            rows = job["candidate"]["promises"]
            if i < 3:
                assert len(rows) == 3
                rows.clear()  # No reviewer can edit a sibling's input.
                return schema(defects=[finding(i)])
            assert all(r["why"] == f"Corrected reason {j}." for j, r in enumerate(rows))
            assert all(r["actors"] == ["Owner"] for r in rows)
            return schema(defects=[])
        if schema is board.DirectoryRevision:
            assert sorted(d["source"] for d in job["defects"]) == ["L1", "L2", "L3"]
            return revision(
                [
                    partial(id=row["id"], why=f"Corrected reason {i}.", actors=["Outsider"])
                    for i, row in enumerate(job["candidate"]["promises"])
                ]
            )
        return model_response(prompt, job, schema)

    monkeypatch.setattr(policy, "ask", model)
    run = import_plan(register)
    assert next(calls) == run["agentReview"]["passes"] == 6
    assert run["agentReview"]["changes"] == [3]


def test_enrollment_cannot_reopen_a_practice_register(register):
    with register.transaction() as state:
        state["demoPeople"] = [dict(name="Practice signer")]
    with pytest.raises(policy.RuleError, match="without practice accounts"):
        register.view()


def test_draft_changes_with_membership_and_invalid_citations_are_refused(register, monkeypatch):
    join(register, "Owner")
    seen = []

    def model(prompt, job, schema):
        reply = model_response(prompt, job, schema)
        if schema is board.DashboardProposal:
            seen.append(job["directory"])
            if len(seen) == 1:
                join(register, "Reviewer", "Engineer")
            reply.promises[0].clauses = ["L500"]
        return reply

    monkeypatch.setattr(policy, "ask", model)
    with pytest.raises(policy.RuleError, match="citation"):
        import_plan(register)
    assert [len(directory) for directory in seen] == [1, 2]
    assert not register.view()["runs"]


def test_title_fallback_preserves_joint_signers_and_flags_ties():
    row = dict(
        id="P1", actors=["Owner", "Unavailable"], commitment="Director and Engineer must agree."
    )
    proposal = dict(promises=[row], issues=[])
    directory = {
        "Owner": dict(title="Director"),
        "First": dict(title="Engineer"),
        "Second": dict(title="Engineer"),
    }
    board.assign_members(proposal, directory)
    assert row["actors"] == ["Owner", "First"]
    assert any("First" in issue and "shared" in issue for issue in proposal["issues"])


def revision(upsert, **changes):
    return board.DirectoryRevision.model_validate(
        dict(
            upsert=upsert,
            unchanged=False,
            problem="Review the affected field.",
            remove=[],
            issues=None,
            summary=None,
            contact=None,
            affected=None,
            covered_edits=None,
        )
        | changes
    )


def partial(**changes):
    return (
        {k: None for k in board.PromiseChanges.model_fields} | dict(id="draft-promise-1") | changes
    )


@pytest.mark.parametrize(
    "change",
    [
        dict(title="Check the alarm's volume"),
        dict(commitment="Test the alarm at full volume."),
        dict(when="At sunset."),
        dict(why="Workers could miss the warning."),
        dict(actors=["Owner", "Reviewer"]),
        dict(actors=[]),
        dict(clauses=["C1", "L2"]),
        dict(evidence="Volume recorded in dB."),
        dict(applies="After run"),
    ],
)
def test_sparse_edits_only_replace_selected_fields(change):
    from test_board import proposal

    original = proposal("Owner")
    expected = deepcopy(original)
    expected["promises"][0].update(change)
    update = revision([partial(**change)])
    result = reviews.revise(original, update, proposal_type=board.DashboardProposal)
    assert result == expected
    assert original == proposal("Owner")


def test_sparse_edits_can_add_and_remove_rows_and_change_metadata():
    from test_board import proposal

    original = proposal("Owner")
    extra = dict(original["promises"][1], id="draft-promise-4")
    expected = deepcopy(original)
    expected["promises"] = [*expected["promises"][:2], extra]
    expected.update(issues=[], summary="Updated", contact="clone", affected=["draft-promise-4"])
    update = revision(
        [extra],
        remove=["draft-promise-3"],
        issues=[],
        summary="Updated",
        contact="clone",
        affected=["draft-promise-4"],
    )
    result = reviews.revise(original, update, proposal_type=board.DashboardProposal)
    assert result == expected
    assert original == proposal("Owner")


def test_sparse_invalid_edits_fail_without_mutating_the_draft():
    from test_board import proposal

    original = proposal("Owner")
    for update in (
        revision([partial(id="draft-promise-4", title="Incomplete new row")]),
        revision([partial(), partial(title="Duplicate")]),
        revision([partial()], remove=["draft-promise-1"]),
        revision([], remove=["draft-promise-4"]),
    ):
        with pytest.raises(ValueError):
            reviews.revise(original, update, proposal_type=board.DashboardProposal)
    for invalid in (partial(actors="Reviewer"), partial(id="P1"), partial(role="unknown")):
        with pytest.raises(ValueError):
            revision([invalid])
    assert original == proposal("Owner")


def test_departed_signers_name_does_not_transfer_recorded_evidence(register):
    join(register, "Owner")
    first = join(register, "Reviewer")
    data = prepared("Reviewer")
    data["promises"][0]["phase"] = "post"
    register.execute(data, "Owner")
    decide(register, "promise", first)
    act(register, "beginPost", reference="Run 1", finished=board.timestamp())
    act(register, "result", id="P1", outcome="fulfilled", note="Alarm log shows 92 dB.")
    assert register.view()["runs"][0]["rows"][0]["signers"][0]["packets"]["evidence"]
    person = next(p for p in register.view()["people"] if p["name"] == "Reviewer")
    register.execute(
        dict(
            kind="deletePerson",
            keyid=person["keyid"],
            revision=person["revision"],
            status="Approved",
        ),
        "Owner",
        admin=True,
    )
    replacement = first.with_name("new-key")
    kid = keys.save(keys.generate()[0], str(replacement))
    pub = json.loads(replacement.with_suffix(".pub").read_text())
    register.execute(
        dict(kind="upload", name="Reviewer", title="Inspector", revision=0, file=pub), "new-account"
    )
    register.execute(dict(kind="approveKey", keyid=kid), "Owner", admin=True)
    run = register.view()["runs"][0]
    assert run["pre"] and not run["post"]
    assert any("no approved key for Reviewer" in b for b in run["blockers"])
    assert not run["rows"][0]["signers"][0]["packets"]


@pytest.mark.parametrize("dissent", [0, 1, 2])
def test_one_dissent_requires_three_fresh_checks_even_if_editor_disagrees(
    register, monkeypatch, dissent
):
    join(register, "Owner")
    calls = count()

    def model(prompt, job, schema):
        if schema is board.Inspection:
            return schema(defects=[finding(0)] if next(calls) == dissent else [])
        if schema is board.DirectoryRevision:
            assert len(job["defects"]) == 1
            return revision([partial(actors=["Outsider"])], unchanged=True, problem="")
        return model_response(prompt, job, schema)

    monkeypatch.setattr(policy, "ask", model)
    run = import_plan(register)
    assert next(calls) == run["agentReview"]["passes"] == 6
    assert not run["agentReview"]["changes"]
    assert run["rows"][0]["signers"][0]["name"] == "Owner"


def test_no_partial_save_if_checks_never_converge(register, monkeypatch):
    join(register, "Owner")
    calls = count()

    def model(prompt, job, schema):
        if schema is board.Inspection:
            return schema(defects=[finding(1)] if next(calls) % 3 == 1 else [])
        if schema is board.DirectoryRevision:
            return revision([], unchanged=True, problem="")
        return model_response(prompt, job, schema)

    monkeypatch.setattr(policy, "ask", model)
    with pytest.raises(reviews.ReviewFailed, match="48 reviews"):
        import_plan(register)
    assert not register.view()["runs"]
    assert next(calls) == 48


def test_number_in_reviewed_order_after_an_editor_reuses_a_gap():
    draft = dict(
        promises=[
            dict(id="draft-promise-1", commitment="See draft-promise-10."),
            dict(id="draft-promise-10", commitment="Compare to draft-promise-2."),
            dict(id="draft-promise-2", commitment="Use the plan's P3."),
        ],
        issues=["Draft-promise-2 follows draft-promise-10."],
    )
    result = board.numbered(draft)
    assert result["promises"] == [
        dict(id="P1", commitment="See P2."),
        dict(id="P2", commitment="Compare to P3."),
        dict(id="P3", commitment="Use the plan's P3."),
    ]
    assert result["issues"] == ["P3 follows P2."]
