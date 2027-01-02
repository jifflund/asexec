let directoryUsers = [];
const peopleSort = { key: "name", descending: false };
const peopleColumns = {
  name: "Name",
  title: "Titles",
  public_key: "Public key · Ed25519",
  profile: "Profile",
};
function comparePeople(a, b) {
  const { key, descending } = peopleSort;
  const order =
    key === "public_key" ? a[key].localeCompare(b[key]) : titleOrder.compare(a[key], b[key]);
  return (descending ? -order : order) || titleOrder.compare(a.name, b.name);
}

const initials = (name) =>
  name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => [...part][0])
    .join("");

function personLabel(name, row) {
  const signer = row?.signers.find((s) => s.name === name);
  const role = fakePerson(name)?.title || signer?.title || active?.roles?.[name];
  if (role && typeof role === "string") return name.endsWith(role) ? name : name + " · " + role;
  const match = [...demoPeople, ...directoryUsers].filter((person) => person.name === name);
  return name + " · " + (match.length === 1 ? match[0].title : "Title unavailable");
}

function showPeople(users) {
  directoryUsers = users;
  const mine = users.find((person) => person.mine);
  const people = [...users, ...demoPeople].map((p) => ({
    ...p,
    profile: p.demo
      ? p.status === "Revoked"
        ? "Revoked · Fake"
        : "Fake"
      : p.status || (p.mine ? "You" : "Uploaded"),
  }));
  main.className = "list directory";
  main.innerHTML = `
    <h1>People &amp; keys (${people.length})</h1>
    <p class="sub">${enrollment ? "Each member signs on their own device. Back up your private key under Connect agent." : keysHere ? "Signing keys are made and kept on this computer. You never choose a file." : "Public keys for the experiment team. Uploading a key does not grant signing authority."}</p>
    <div class="box">
      <div class="tools"><h2>Directory</h2><div class="actions">${search}
        ${managed ? button("keyHistory", "People history") + (enrollment ? button("agent", "Connect agent") : keysHere ? "" : button("newPair", "Generate key pair")) : ""}
        ${isOwner && teamEnabled ? button("invite", "Invite", "primary") : managed && administrator ? button("enroll", "Add person", keysHere ? "primary" : "") : ""}
        ${preview || keysHere || enrollment ? "" : button("uploadKey", mine ? "Replace my key" : "Upload my public key", "primary")}
      </div></div>
      <div class="key-table"><table class="sortable">
        <colgroup><col style="width:21%"><col style="width:22%"><col><col style="width:110px"><col style="width:32px"></colgroup>
        <thead><tr>${sortHeaders(peopleColumns, peopleSort)}<th></th></tr></thead>
        <tbody id="body"></tbody>
      </table></div>
    </div>
    <div class="caption">Select a person to view the key ID, download their .pub file or review previous keys.${enrollment ? "" : " Fake profiles use fictional public keys."}</div>`;
  $("search").placeholder = "Find a person, title or key";
  const update = bindTable(
    (q) =>
      people
        .filter((p) => [p.name, p.title, p.public_key].join(" ").toLowerCase().includes(q))
        .sort(comparePeople)
        .map((p) => {
          return `<tr tabindex="0" data-id="${p.public_key}">
          <td><div class="flex"><span class="portrait">${escape(initials(p.name))}</span><b class="clip">${escape(p.name)}</b></div></td>
          <td title="${escape(p.title)}">${escape(p.title)}</td>
          <td><code>${p.public_key}</code></td>
          <td>${pill(p.demo ? "neutral" : "before", p.profile)}</td>
          <td class="arrow">›</td></tr>`;
        }),
    (hex) => personProfile(people.find((p) => p.public_key === hex)),
  );
  bindSort(peopleSort, update);
  if (managed) {
    if ($("newPair")) $("newPair").onclick = generatePair;
    $("keyHistory").onclick = directoryHistory;
  }
  if ($("invite")) $("invite").onclick = inviteMember;
  if ($("agent")) $("agent").onclick = connectAgent;
  if ($("enroll"))
    $("enroll").onclick = () => (keysHere ? addPerson() : uploadPublicKey(null, true));
  if ($("uploadKey")) $("uploadKey").onclick = () => uploadPublicKey(mine);
  window.scrollTo(0, 0);
}

async function personProfile(p) {
  const file = await publicFile(p.public_key);
  const canApprove = managed && administrator && !p.demo && p.status === "Pending";
  // Without Admin you may only change your own name, title and key.
  const mayRemove = enrollment
    ? isOwner && operator !== p.name
    : managed && (!teamGateway || administrator);
  const mayChange = mayRemove || (managed && p.name === operator && p.status !== "Revoked");
  panel(
    "Person details",
    `<section><h2>${escape(p.name)}</h2><p>${escape(p.title)}</p>
      ${p.demo ? pill("neutral", p.status === "Revoked" ? "Fake person · revoked" : "Fake person") : sub((p.status || "Uploaded") + " · " + stamp(p.at))}
     ${enrollment ? (isOwner ? button("editPerson", "Edit title") : "") + (mayRemove ? button("deletePerson", "Remove member", "danger") : "") : mayChange ? '<div class="keyactions">' + button("editPerson", "Edit person") + (keysHere && p.demo ? "" : button("replaceKey", "Replace key")) + (mayRemove && p.status !== "Revoked" ? button("removeKey", "Revoke key", "danger") : "") + (mayRemove ? button("deletePerson", "Delete person", "danger") : "") + "</div>" : managed ? sub("Turn on Admin to change other people.") : ""}
     </section>
     <section><h3>Ed25519 public key</h3><code>${p.public_key}</code>
       <h3>Key ID</h3><code>${file.keyid}</code>${p.reviews?.length ? jsonBlock("Key approval history", p.reviews) : ""}<span id="copyStatus" role="status"></span>
     </section>
     ${
       p.history?.length
         ? '<section><details id="oldKeys"><summary>Advanced · old keys</summary>' +
           p.history
             .map(
               (old, i) =>
                 `<p>${escape(old.name)} · ${escape(old.title)}</p><small>${old.status === "Revoked" ? "Revoked · " : ""}${stamp(old.at)}</small><code>${old.public_key}</code>` +
                 (!enrollment && mayRemove && old.keyid && old.status !== "Revoked"
                   ? `<button data-old="${i}">Revoke old key</button>`
                   : ""),
             )
             .join("") +
           "</details></section>"
         : ""
     }`,
    button("copyPublic", "Copy public key") +
      (p.mine && !managed ? button("replaceKey", "Replace my key") : "") +
      button("downloadPublic", "Download .pub", canApprove ? "" : "primary") +
      (canApprove ? button("approveKey", "Approve key", "primary") : ""),
  );
  if ($("approveKey"))
    $("approveKey").onclick = () => {
      panel(
        "Approve public key",
        "<h3>" +
          escape(p.name) +
          " · " +
          escape(p.title) +
          "</h3>" +
          "<p>Confirm the name, titles and full key ID directly with the signer using a separate trusted channel. Approval lets this key sign for them.</p><code>" +
          escape(p.keyid) +
          "</code>" +
          input("confirmedId", "Key ID received from the signer") +
          errors(),
        button("cancelKey", "Cancel") + button("confirmKey", "Approve verified key", "primary"),
      );
      $("cancelKey").onclick = () => personProfile(p);
      $("confirmKey").onclick = async () => {
        if (busy) return;
        busy = true;
        try {
          const users = await submitKey({
            kind: "approveKey",
            keyid: p.keyid,
            name: p.name,
            title: p.title,
            revision: p.revision,
            confirmedId: $("confirmedId").value.trim(),
          });
          drawer.close();
          showPeople(users);
          toast("Key approved");
        } catch (e) {
          fail(e);
        } finally {
          busy = false;
        }
      };
    };
  $("copyPublic").onclick = async () => {
    try {
      await navigator.clipboard.writeText(p.public_key);
      $("copyStatus").textContent = "Copied";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(drawer.querySelector("code"));
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      $("copyStatus").textContent = "Press Ctrl / ⌘ + C";
    }
  };
  $("downloadPublic").onclick = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(file, null, 2)], { type: "application/json" }),
    );
    a.download = "asexec-" + file.keyid.slice(8, 20) + ".pub";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  };
  for (const kind of ["editPerson", "removeKey", "deletePerson"])
    if ($(kind)) $(kind).onclick = () => manageProfile(p, kind);
  for (const b of drawer.querySelectorAll("[data-old]"))
    b.onclick = () => manageProfile(p, "removeKey", p.history[b.dataset.old]);
  if ($("replaceKey")) $("replaceKey").onclick = () => (keysHere ? newKey(p) : uploadPublicKey(p));
}

// Only someone with an approved key can sign.
const hasKey = (name) =>
  [...directoryUsers, ...demoPeople].some(
    (p) => p.name === name && ["Approved", "Demo"].includes(p.status),
  );
const replaceKeyHere = (p) =>
  submitKey({
    kind: "replaceKey",
    name: p.name,
    title: p.title,
    keyid: p.keyid,
    status: p.status,
    revision: p.revision,
  });
// The gateway on this computer makes the key. Its private half never reaches the browser.
function keyForm(title, body, label, save, done) {
  panel(title, body + errors(), button("cancelKey", "Cancel") + button("save", label, "primary"));
  $("cancelKey").onclick = () => drawer.close();
  $("save").onclick = async () => {
    if (busy) return;
    busy = true;
    try {
      const users = await save();
      drawer.close();
      showPeople(users);
      toast(done);
    } catch (e) {
      fail(e);
    } finally {
      busy = false;
    }
  };
}
function addPerson() {
  keyForm(
    "Add person",
    "<p>Their signing key is made on this computer. They can sign right away.</p>" +
      input("personName", "Full name") +
      input("personTitle", "Titles · separate with commas"),
    "Add person",
    () => submitKey({ name: $("personName").value, title: $("personTitle").value, revision: 0 }),
    "Person added · ready to sign",
  );
  publicIdentityFields();
  $("personName").focus();
}
function newKey(p) {
  keyForm(
    "Replace key",
    "<h3>" +
      escape(p.name) +
      "</h3><p>A new key is made on this computer. In open experiments this person signs again with it. Recorded runs keep their signatures. If someone else may have the old key, use Revoke key first.</p>",
    "Replace key",
    () => replaceKeyHere(p),
    "New key ready",
  );
}

function uploadPublicKey(mine, enroll = false) {
  panel(
    enroll ? "Add person" : mine ? "Replace public key" : "Upload my public key",
    `<p>Your name, titles and public key are visible to everyone with dashboard access. A workspace administrator must verify the key ID before you can sign.</p>
     ${mine?.demo ? "<p>Use a fictional key only. After replacing it, you will need the matching private key to sign.</p>" : ""}
     ${input("personName", "Full name", mine?.name)}
     ${input("personTitle", "Titles · separate with commas", mine?.title)}
     <label for="publicFile">AsExec public key (.pub)</label>
     <input id="publicFile" type="file" accept=".pub">
     <p class="sub">Choose the .pub file created by AsExec. Keep your private key on your device.</p>
     <div id="keyPreview"></div>
     ${mine ? '<p class="sub">In open experiments this person signs again with the new key, after it is approved. Recorded runs keep their signatures.</p>' : ""}
     <div class="alert" id="keyError" role="alert"></div>`,
    button("cancelKey", "Cancel") +
      button("save", mine ? "Replace public key" : "Save public key", "primary"),
  );
  if (mine && managed) {
    $("personName").readOnly = true;
    $("personTitle").readOnly = true;
  } else publicIdentityFields();
  $("cancelKey").onclick = () => drawer.close();
  const picker = $("publicFile"),
    saveButton = $("save"),
    error = $("keyError");
  saveButton.disabled = true;
  picker.onchange = async () => {
    const selected = picker.files[0];
    saveButton.disabled = true;
    error.textContent = "";
    $("keyPreview").replaceChildren();
    if (!selected) return;
    try {
      if (!/\.pub$/i.test(selected.name) || selected.size > 4096)
        throw Error("Select an AsExec .pub file under 4 KB.");
      const file = await checkPublicFile(JSON.parse(await selected.text()));
      if (selected !== picker.files[0] || !picker.isConnected) return;
      $("keyPreview").innerHTML = `<h3>Key ID</h3><code>${file.keyid}</code>`;
      saveButton.disabled = false;
      saveButton.onclick = async () => {
        if (busy || selected !== picker.files[0]) return;
        busy = true;
        picker.disabled = saveButton.disabled = true;
        try {
          const data = {
            enroll,
            name: $("personName").value,
            title: $("personTitle").value,
            revision: mine?.revision ?? 0,
            file,
          };
          const users = managed
            ? await submitKey(
                mine
                  ? {
                      kind: "replaceKey",
                      keyid: mine.keyid,
                      status: mine.status,
                      revision: mine.revision,
                      file,
                    }
                  : data,
              )
            : await api(data, "/people");
          drawer.close();
          showPeople(users);
          toast("Public key saved");
        } catch (e) {
          error.textContent = e.message;
        } finally {
          busy = false;
          picker.disabled = saveButton.disabled = false;
        }
      };
    } catch (e) {
      if (selected === picker.files[0])
        error.textContent =
          e instanceof SyntaxError ? "Choose an AsExec public key in JSON format." : e.message;
    }
  };
  $("personName").focus();
}

function publicIdentityFields() {
  if (!$("personTitle").readOnly)
    tokens(
      "personTitle",
      [
        ...new Set(
          [...directoryUsers, ...demoPeople].flatMap((p) =>
            p.title.split(",").map((x) => x.trim()),
          ),
        ),
      ].map((t) => [t, ""]),
      ",",
    );
  choices(
    "personName",
    runs.filter((r) => r.managed).flatMap((r) => allSigners(r).map((s) => s.name)),
  );
}
const peopleActions = {
  upload: "Added",
  approveKey: "Key approved",
  editPerson: "Edited",
  replaceKey: "Key replaced",
  revokeKey: "Key revoked",
  removeKey: "Key revoked",
  deletePerson: "Deleted",
};
function directoryHistory() {
  panel(
    "People history",
    [...keyEvents]
      .reverse()
      .map(
        (e) =>
          "<section><h3>" +
          escape(visibleName(e.name)) +
          " · " +
          escape(e.old ? "Old key" : e.status === "Demo" ? "Fake" : e.status) +
          "</h3>" +
          when(
            (peopleActions[e.action] || e.action) + " by",
            e.actor,
            e.at,
            roleLabel(e) + channelLabel(e),
          ) +
          (e.action === "editPerson" && e.change
            ? "<p>Was " +
              escape(e.change.before.name + " · " + e.change.before.title) +
              ". Now " +
              escape(e.name + " · " + e.title) +
              ".</p>"
            : "") +
          jsonBlock("Full record", e) +
          "</section>",
      )
      .join("") || "<p>No directory changes yet.</p>",
  );
}
async function manageProfile(p, kind, old) {
  const edit = kind === "editPerson",
    key = old || p;
  const title = edit
    ? enrollment
      ? "Edit title"
      : "Edit person"
    : kind === "deletePerson"
      ? enrollment
        ? "Remove member"
        : "Delete person"
      : old
        ? "Revoke old key"
        : "Revoke key";
  const finishedWith = runs
    .filter(
      (r) =>
        r.runRecord &&
        allSigners(r).some((s) =>
          [s.promiseReceipt, s.evidenceReceipt].some((x) => x?.public_key === key.public_key),
        ),
    )
    .map((r) => r.title);
  const note = edit
    ? enrollment
      ? "A title change keeps the member’s key and signatures."
      : "A new title keeps every signature. A new name is also used in open experiments, and everyone on those promises signs them again. Recorded runs keep the old name." +
        (keysHere || p.demo ? "" : " The key then needs approval again.")
    : kind === "deletePerson"
      ? "Remove this person and their key? In open experiments their signatures stop counting and their promises need another signer. Recorded runs keep their signatures. History keeps everything." +
        (enrollment ? "" : " If someone else may have their key, use Revoke key first.")
      : "Use this only if someone else may have the key. Its signatures stop counting everywhere" +
        (finishedWith.length
          ? ", also in these recorded runs, which cannot be signed again: " +
            finishedWith.join(", ")
          : "") +
        (old
          ? ". Their current key keeps working."
          : ". The person stays in the directory and can get a new key.");
  panel(
    title,
    "<h3>" +
      escape(p.name) +
      " · " +
      escape(p.title) +
      "</h3><p>" +
      escape(note) +
      "</p>" +
      (edit
        ? input("personName", "Full name", p.name) +
          input("personTitle", "Titles · separate with commas", p.title)
        : "<code>" + escape(key.keyid) + "</code>") +
      errors(),
    button("cancel", "Cancel") +
      button("save", edit ? "Save changes" : title, edit ? "primary" : "danger"),
  );
  if (edit && enrollment) $("personName").readOnly = true;
  else if (edit) publicIdentityFields();
  $("cancel").onclick = () => personProfile(p);
  $("save").onclick = async () => {
    if (busy) return;
    busy = true;
    try {
      const users = await submitKey({
        kind,
        keyid: key.keyid,
        status: key.status,
        revision: key.revision,
        ...(edit ? { name: $("personName").value, title: $("personTitle").value } : {}),
      });
      drawer.close();
      showPeople(users);
      toast(
        edit
          ? "Profile updated"
          : kind === "deletePerson"
            ? "Person deleted · history kept"
            : "Key revoked",
      );
    } catch (e) {
      fail(e);
    } finally {
      busy = false;
    }
  };
}
function generatePair() {
  panel(
    "Generate key pair",
    "<p>Generate an Ed25519 key pair in this browser. Save both files before closing. The private key file is unencrypted. Keep it on your own device in a protected folder. Only share the .pub file.</p><div id='generated' role='status'></div>" +
      errors(),
    button("cancel", "Cancel") + button("generate", "Generate", "primary"),
  );
  $("cancel").onclick = () => drawer.close();
  const generate = $("generate");
  generate.onclick = async () => {
    generate.disabled = true;
    try {
      const pair = await crypto.subtle.generateKey("Ed25519", true, ["sign", "verify"]);
      const jwk = await crypto.subtle.exportKey("jwk", pair.privateKey);
      const hex = (v) =>
        Array.from(atob(v.replaceAll("-", "+").replaceAll("_", "/")), (c) =>
          c.charCodeAt(0).toString(16).padStart(2, "0"),
        ).join("");
      const pub = await publicFile(hex(jwk.x));
      if (!generate.isConnected || !drawer.open) return;
      const name = "asexec-" + pub.keyid.slice(8, 20);
      panel(
        "Save your key pair",
        "<p>The key pair was generated on this device. Save the private file first. You cannot recover it here after closing.</p><h3>Key ID</h3><code>" +
          pub.keyid +
          "</code><p>Upload only the .pub file to People &amp; keys. Your administrator must verify it before use.</p>",
        button("done", "Done") +
          button("publicDownload", "Save public .pub") +
          button("privateDownload", "Save private key", "primary"),
      );
      const saved = new Set();
      function saveKey(id, data, extension) {
        exportJson(name, data, extension);
        saved.add(id);
        const next = ["privateDownload", "publicDownload"].find((k) => !saved.has(k)) || "done";
        const footer = drawer.querySelector(".panelend");
        footer.querySelector(".primary").classList.remove("primary");
        $(next).classList.add("primary");
        footer.append($(next));
      }
      $("privateDownload").onclick = () =>
        saveKey("privateDownload", { ...pub, private_key: hex(jwk.d) });
      $("publicDownload").onclick = () => saveKey("publicDownload", pub, ".pub");
      $("done").onclick = () => drawer.close();
      drawer.addEventListener(
        "close",
        () => {
          jwk.d = "";
        },
        { once: true },
      );
    } catch {
      if (generate.isConnected) {
        generate.disabled = false;
        $("error").textContent =
          "Browser key generation unavailable. Run asexec keygen --out my-key locally.";
      }
    }
  };
}

function inviteMember() {
  if (!isOwner) return;
  panel(
    "Invite a team member",
    "<p>They need access to this private network and a trusted HTTPS connection. They join by accepting the email on their own device.</p>" +
      input("inviteName", "Name") +
      input("inviteTitle", "Title") +
      input("inviteEmail", "Email") +
      errors() +
      '<section id="pendingInvites"></section>',
    button("cancel", "Close") + button("sendInvite", "Send invitation", "primary"),
  );
  $("cancel").onclick = () => drawer.close();
  $("inviteEmail").type = "email";
  $("inviteEmail").required = true;
  const pending = $("pendingInvites");
  let revision = 0;
  async function refreshInvites() {
    const current = ++revision;
    try {
      const { invitations } = await api(null, "/invitations");
      if (!pending.isConnected || current !== revision) return;
      pending.innerHTML = invitations.length ? "<h3>Pending invitations</h3>" : "";
      for (const invite of invitations) {
        const row = document.createElement("p");
        row.textContent =
          invite.name +
          " · " +
          invite.email +
          " · Expires " +
          new Date(invite.expires * 1000).toLocaleString() +
          " ";
        const cancel = document.createElement("button");
        cancel.textContent = "Cancel invitation";
        cancel.onclick = async () => {
          cancel.disabled = true;
          try {
            await api({ id: invite.id }, "/cancel");
            await refreshInvites();
          } catch (error) {
            cancel.disabled = false;
            if (pending.isConnected) fail(error);
          }
        };
        row.append(cancel);
        pending.append(row);
      }
    } catch (error) {
      if (pending.isConnected && current === revision) pending.textContent = error.message;
    }
  }
  refreshInvites();
  let operationId = crypto.randomUUID();
  const fields = [$("inviteName"), $("inviteTitle"), $("inviteEmail")];
  for (const field of fields)
    field.oninput = () => {
      operationId = crypto.randomUUID();
    };
  const send = $("sendInvite");
  send.onclick = async () => {
    if (send.disabled) return;
    const [name, title, email] = fields.map((field) => field.value.trim());
    if (!name || !title || !fields[2].checkValidity())
      return fail(Error("Enter a name, title and email address."));
    for (const control of [...fields, send]) control.disabled = true;
    $("error").textContent = "";
    try {
      const result = await api({ name, title, email, operationId }, "/invite");
      if (!result.sent) throw Error("Email was not sent. Check the mail server and retry.");
      if (!send.isConnected) return;
      for (const field of fields) field.value = "";
      operationId = crypto.randomUUID();
      toast("Invitation sent to " + email);
      await refreshInvites();
    } catch (error) {
      if (send.isConnected) fail(error);
    } finally {
      for (const control of [...fields, send]) control.disabled = false;
    }
  };
  fields[0].focus();
}

function connectAgent() {
  panel(
    "Connect your agent",
    "<p>Save the files only on your own device in a protected folder. They are unencrypted. Do not share them, include them in prompts or upload them to the workspace.</p>" +
      "<h3>Signing key</h3><p>Back up this key before clearing browser data or moving to another address. It signs actions as you. Restore from the sign-in page.</p>" +
      button("backupKey", "Save private key") +
      "<h3>MCP token</h3><p>Create a token on this device. This replaces your previous token immediately. Set the token in your agent’s private credential store.</p>" +
      "<code>" +
      escape(location.origin + "/mcp") +
      "</code>" +
      errors(),
    button("done", "Close") + button("agentToken", "Replace and save token", "primary"),
  );
  $("done").onclick = () => drawer.close();
  $("backupKey").onclick = async () => {
    try {
      if (!teamKey || teamKey.name !== operator)
        throw Error("Sign in on the device where you created your key.");
      exportJson("asexec-" + teamKey.id.slice(8, 20), await privateFile(teamKey));
    } catch (error) {
      fail(error);
    }
  };
  const save = $("agentToken");
  save.onclick = async () => {
    if (save.disabled) return;
    save.disabled = true;
    try {
      const bytes = crypto.getRandomValues(new Uint8Array(32));
      const token =
        "ax_" +
        btoa(String.fromCharCode(...bytes))
          .replaceAll("+", "-")
          .replaceAll("/", "_")
          .replaceAll("=", "");
      const fingerprint = hexBytes(
        await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token)),
      );
      await api({ fingerprint }, "/agent");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([token], { type: "text/plain" }));
      a.download = "asexec-token.txt";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 3000);
      save.textContent = "Token replaced";
    } catch (error) {
      save.disabled = false;
      if (save.isConnected) fail(error);
    }
  };
}
