// Store the key before claiming the account. A lost response can then be
// recovered with a challenge, even after the single-use link has expired.
const hexBytes = (bytes) =>
  Array.from(new Uint8Array(bytes), (n) => n.toString(16).padStart(2, "0")).join("");
const jwkHex = (part) =>
  hexBytes(
    Uint8Array.from(atob(part.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0)),
  );

async function createLocalKey(name) {
  const pair = await crypto.subtle.generateKey("Ed25519", true, ["sign", "verify"]);
  const file = await publicFile(hexBytes(await crypto.subtle.exportKey("raw", pair.publicKey)));
  return { id: file.keyid, file, name, key: pair.privateKey };
}

async function privateFile(record) {
  const jwk = await crypto.subtle.exportKey("jwk", record.key);
  return { ...record.file, private_key: jwkHex(jwk.d) };
}

function deviceKeys(action, value) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open("asexec-device", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("keys", { keyPath: "id" });
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      try {
        const tx = db.transaction(
          "keys",
          action === "put" || action === "delete" ? "readwrite" : "readonly",
        );
        const store = tx.objectStore("keys");
        const req = action === "getAll" ? store.getAll() : store[action](value);
        tx.oncomplete = () => resolve(req.result);
        tx.onabort = () => reject(tx.error);
      } catch (e) {
        reject(e);
      } finally {
        db.close();
      }
    };
  });
}
