const el = (id) => document.getElementById(id);
let code = location.hash.slice(1);
history.replaceState(null, "", location.pathname);

async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-AsExec": "dashboard" },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    const error = Error(data.error || "The request failed.");
    error.rejected = response.status >= 400 && response.status < 500;
    throw error;
  }
  return data;
}

async function run(task) {
  const fields = document.querySelectorAll("button, input, select");
  for (const field of fields) field.disabled = true;
  el("message").textContent = "";
  try {
    if (!crypto.subtle)
      throw Error("Open this page over trusted HTTPS or localhost to use local signing.");
    await task();
  } catch (e) {
    el("message").textContent =
      e instanceof SyntaxError ? "Check the file or try signing in again." : e.message;
  } finally {
    for (const field of fields) field.disabled = false;
  }
}

async function inspect() {
  const info = await post("/enroll/info", { token: code });
  el("heading").textContent = info.owner ? "Set up your workspace" : "Join your team";
  el("claim").textContent = info.owner ? "Create workspace" : "Accept invitation";
  for (const field of ["name", "title"]) {
    el(field).readOnly = !info.owner;
    el(field).value = info[field] || "";
  }
  el("accept").hidden = false;
  for (const id of ["login", "start", "restore"]) el(id).hidden = true;
}

async function login(record, restore = false) {
  const keyid = record.id;
  const { challenge } = await post("/signin/challenge", { keyid });
  const message = new TextEncoder().encode("AsExec login\n" + location.origin + "\n" + challenge);
  const signature = hexBytes(await crypto.subtle.sign("Ed25519", record.key, message));
  await post("/signin", { keyid, challenge, signature });
  if (restore) await deviceKeys("put", record);
  location.replace("/");
}

el("start").onsubmit = (event) => {
  event.preventDefault();
  code = el("code").value.trim();
  el("code").value = "";
  run(inspect);
};
el("accept").onsubmit = (event) => {
  event.preventDefault();
  run(async () => {
    const name = el("name").value.trim();
    const title = el("title").value.trim();
    if (!name || !title) throw Error("Enter your name and title.");
    const record = await createLocalKey(name);
    await deviceKeys("put", record);
    try {
      await post("/enroll", { token: code, name, title, file: record.file });
    } catch (error) {
      if (error.rejected) await deviceKeys("delete", record.id);
      throw error;
    }
    location.replace("/");
  });
};
el("login").onsubmit = (event) => {
  event.preventDefault();
  run(async () => login(await deviceKeys("get", el("account").value)));
};
el("backup").onchange = () =>
  run(async () => {
    const backup = el("backup").files[0];
    el("backup").value = "";
    if (!backup) return;
    if (backup.size > 4096) throw Error("Choose an AsExec private key.");
    const data = JSON.parse(await backup.text());
    const file = await publicFile(data.public_key);
    if (file.keyid !== data.keyid || !/^[a-f0-9]{64}$/.test(data.private_key))
      throw Error("Choose an AsExec private key.");
    const bytes = ("302e020100300506032b657004220420" + data.private_key).match(/../g);
    const key = await crypto.subtle.importKey(
      "pkcs8",
      Uint8Array.from(bytes, (b) => parseInt(b, 16)),
      "Ed25519",
      true,
      ["sign"],
    );
    await login({ id: file.keyid, name: "Restored account", key, file }, true);
  });

run(async () => {
  for (const record of await deviceKeys("getAll")) {
    el("account").add(new Option(record.name + " · " + record.id.slice(8, 20), record.id));
    el("login").hidden = false;
  }
  if (code) await inspect();
});
