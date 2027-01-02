"""Discoverable input contracts for MCP tools. Board checks signed and current state."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Phase = Literal["approval", "before", "post"]
Outcome = Literal["fulfilled", "violated", "blocked", "not verified"]


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Action(Fields):
    operationId: str = Field(pattern="^[A-Za-z0-9_-]{1,100}$")


class Change(Action):
    run: str
    revision: int


# The dashboard shows these lines as separate fields.
Wording = Field(
    description="One plain step per line, then a line 'When: ...' and a line 'Why: ...'."
)


class Promise(Fields):
    title: str | None = None
    text: str = Wording
    phase: Phase
    names: list[str]
    need: str | None = None
    clauses: list[str] = Field(default_factory=list)


class Snapshot(Action):
    kind: Literal["snapshot"]
    title: str
    source: str
    promises: list[Promise] = Field(default_factory=list)


class Document(Action):
    kind: Literal["document"]
    title: str
    url: str


class AddPlan(Action):
    """Supply either url or source. The host's model extracts the promises."""

    kind: Literal["addPlan"]
    title: str
    url: str | None = None
    source: str | None = None


class Extract(Change):
    kind: Literal["extract"]


class Add(Change):
    kind: Literal["add"]
    title: str | None = None
    text: str = Wording
    phase: Phase
    names: str
    clauses: str = ""
    need: str | None = None
    reason: str = ""


class Edit(Change):
    """Anything left out stays as it is."""

    kind: Literal["edit"]
    id: str
    reason: str
    title: str | None = None
    text: str | None = Field(default=None, description=Wording.description)
    phase: Phase | None = None
    names: str | None = None
    clauses: str | None = None
    need: str | None = None


class Revise(Change):
    kind: Literal["revise"]
    startRevision: Literal[True]


class Withdraw(Change):
    kind: Literal["withdrawDelete"]
    id: str


class Delete(Change):
    kind: Literal["delete"]
    id: str
    reason: str


class Comment(Change):
    kind: Literal["comment"]
    id: str
    note: str


class Request(Change):
    kind: Literal["request"]
    phase: Literal["promise", "before", "post"]
    accept: Literal[True]
    evidenceIds: list[str] | None = None


class Publish(Change):
    """Append the current promises to the linked Google Doc, or a private copy if view-only."""

    kind: Literal["publish"]


class Entry(Fields):
    id: str
    note: str
    outcome: Outcome
    reason: str = ""
    simulated: bool = False


class Result(Change, Entry):
    kind: Literal["result"]


class Report(Change):
    kind: Literal["report"]
    phase: Literal["before", "post"]
    entries: list[Entry]
    accept: Literal[True]
    entriesOnly: bool = False
    simulated: bool = False


class Choice(Fields):
    kind: Literal["promise", "evidence", "delete"]
    id: str
    decision: Literal["approve", "decline"]


class Receipt(Choice):
    signedAt: str
    name: str
    signature: str


class Practice(Choice):
    payload: str


class Decide(Change):
    kind: Literal["decide"]
    forSigner: str | None = None
    reason: str | None = Field(default=None, description="When declining, say why.")
    decisions: list[Receipt] | None = None
    fakeChoice: Practice | None = None


class Verify(Change):
    kind: Literal["verifyPre", "verifyPost"]


class Run(Change):
    kind: Literal["beginPost"]
    reference: str
    finished: str


class Public(Fields):
    alg: Literal["ed25519"]
    version: Literal[1]
    keyid: str
    public_key: str


class Person(Action):
    kind: Literal["upload", "approveKey", "editPerson", "replaceKey", "removeKey", "deletePerson"]
    revision: int | None = None
    name: str | None = None
    title: str | None = None
    file: Public | None = None
    keyid: str | None = None
    confirmedId: str | None = None
    status: str | None = None
    enroll: bool = False


class RemoveEvidence(Change):
    kind: Literal["deleteEvidence"]
    id: str
    reason: str


class UpdateSource(Action):
    kind: Literal["updateSource"]
    url: str
    run: str | None = None
    revision: int | None = None
    redraft: bool = False


class UpdateSavedPlan(Action):
    kind: Literal["updatePlan"]
    previousPlan: str
    revision: int
    source: str
    reason: str
    run: str | None = None


class UpdatePlan(Change):
    kind: Literal["updatePlan"]
    source: str
    reason: str


class Rename(Change):
    kind: Literal["rename"]
    title: str


class Archive(Change):
    kind: Literal["archive", "restore"]
    reason: str


class ChangeComment(Change):
    kind: Literal["editComment", "deleteComment"]
    commentSeq: int
    note: str | None = None
    reason: str


SCHEMAS = {
    "manage_experiment": Rename | UpdateSource | UpdateSavedPlan | UpdatePlan | Archive | Publish,
    "delete_evidence": RemoveEvidence,
    "create_experiment": Snapshot | Document | AddPlan | Extract,
    "add_promise": Add,
    "edit_promise": Edit | Revise,
    "delete_promise": Delete | Withdraw,
    "comment": Comment | ChangeComment,
    "request_signatures": Request,
    "submit_evidence": Result | Report,
    "submit_signature": Decide,
    "verify_experiment": Verify,
    "record_run": Run,
    "manage_people": Person,
}


class MemberChange(Action):
    kind: Literal["editPerson", "deletePerson"]
    keyid: str
    revision: int
    status: Literal["Approved"]
    name: str | None = None
    title: str | None = None


class PersonalDecision(Change):
    kind: Literal["decide"]
    reason: str | None = Field(default=None, description="When declining, say why.")
    decisions: list[Receipt]


ENROLLED_SCHEMAS = {
    **SCHEMAS,
    "manage_experiment": Rename | UpdateSource | UpdateSavedPlan | UpdatePlan | Archive,
    "submit_signature": PersonalDecision,
    "manage_people": MemberChange,
}
