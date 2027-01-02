# AsExec on Docker

Use a separate project, host account, database, keys and mail settings for each
organization. Start with only yourself. You can move the same project to private
HTTPS and invite teammates later. Nobody needs a database account or a shared
signing key. The operator and anyone who controls Docker can read the database
and change the service. Keep that access private.

## Start with one person

Install Docker with Compose v2.24.4 or newer. Run the following from the repository
root. Keep the terminal private. The command starts the app and PostgreSQL, waits
for health and prints a single-use setup link good for 15 minutes.

```sh
docker compose up -d --build --wait && docker compose exec app python -m examples.dashboard.container owner
```

Open the link on this computer in a recent browser with Web Crypto Ed25519.
Enter your name and job title and select **Create workspace**. The link uses a
URL fragment. Keep it out of logs, screenshots and chat. Calling the owner command
again before enrollment invalidates the previous link. After enrollment use
[the local dashboard](http://127.0.0.1:8787). A different port can be selected with
`export ASEXEC_PORT=8788` before startup. Use the same settings for later commands.

1. Open **People & keys → Connect agent → Save private key**. Store this unencrypted
   backup in encrypted storage you control. Losing both the key and the browser
   profile loses sign-in. On a new browser or origin use **Sign in with a saved key**.
2. Click **Add plan**. Enter a name, paste text and select **Review plan**. Check
   the highlighted first nonblank line, then **Add plan**. The full text is saved.
   You must add other duties and evidence requirements yourself in this mode.
   Select the outstanding request, review and sign. No model, external login,
   SMTP or Google connection is needed for this exercise.
3. To use MCP, choose **Connect agent → Replace and save token** on your own
   device. Give your client the displayed Streamable HTTP URL ending in `/mcp`
   and put the token in its private credential store. The app stores a SHA-256
   fingerprint. The token expires after 30 days. Replacing it immediately revokes
   the previous one. A token cannot sign a request. Keep the signing key on the
   signing device and review each exact packet before signing.

For a local Codex CLI session, with a protected token file on that device, use
the actual origin in the following example. On a team use the HTTPS hostname.

```sh
chmod 600 "$HOME/private/asexec-token.txt"
export ASEXEC_TOKEN="$(cat "$HOME/private/asexec-token.txt")"
codex mcp add asexec --url http://127.0.0.1:8787/mcp --bearer-token-env-var ASEXEC_TOKEN
codex mcp list
```

Run the agent in a process that inherits this variable. Never paste tokens or
private keys into a model prompt. Check `list_people` and `list_experiments`.
Browser sessions last eight hours. Sign out on shared devices. Browser storage
persists after logout so use a separate OS account and browser profile per person.

## Invite a team on a private network

Save your signing key first. Use the **same project name** to expand an existing
installation. Prepare a private hostname, a specific LAN or VPN IPv4 address on
the host, a trusted certificate and an internal SMTP relay. Put only
`fullchain.pem`, `privkey.pem` and, if needed, `smtp-password` in a dedicated
directory outside Git readable by the container user (UID 1000). Protect the
private files from other users. If using a private CA, install it on each client.
Restrict traffic at the host and perimeter to the intended LAN or VPN. Verify
from another network that the port is unreachable. Do not forward ports, publish
a public hostname or open a tunnel. A private bind alone does not enforce a
source network policy.

```sh
export ASEXEC_BIND=192.168.10.20 ASEXEC_HOST=plans.internal.example
export ASEXEC_PORT=8787 ASEXEC_TLS_DIR="$HOME/private/asexec-tls"
export ASEXEC_SMTP_HOST=mail.internal.example ASEXEC_SMTP_PORT=587
export ASEXEC_SMTP_FROM=plans@internal.example
export COMPOSE_FILE=compose.yaml:compose.team.yaml
docker compose config --quiet && docker compose up -d --build --wait
```

Replace the example values. STARTTLS with certificate checks is enabled.
Set `ASEXEC_SMTP_USER` for an authenticated relay. Use the isolated mailbox
below for testing. The app listens on HTTPS only in team mode. Check
`docker compose ps` and the host firewall before inviting people. Use a
nonstandard HTTPS port as shown so the browser origin includes the port.

On a new installation run `docker compose exec app python -m examples.dashboard.container owner`.
For an existing owner, open the HTTPS origin and sign in with the saved key.
Replace the agent token and update the agent's URL. Recheck previous signatures.

* In **People & keys → Invite**, supply a name, job title and email address.
  Choose **Send invitation**. The owner can cancel a pending invite there.
* In the owner's MCP session, call `invite_person` with `name`, `title`, `email`
  and a fresh `operationId`. Use the same values on retry. Check
  `list_invitations`. To withdraw one, call `cancel_invitation` with its `id`.
* The recipient opens the email on the team network, verifies the name and
  title and clicks **Accept invitation**. This creates their account and key
  and signs them in. Nobody runs a separate provisioning command. Each person
  sets up their own agent if desired. The owner can change titles and remove
  members. Removal invalidates their sessions and agent access.

The email link is a single-use credential valid for 24 hours. Anyone who gets
it first on the network can redeem it. Check the recipient's key ID separately
before relying on a sensitive signature. SMTP acceptance does not prove inbox
delivery. Verify delivery and recipient identity. This deployment uses local
device authentication. It does not integrate an organization's OAuth provider.

### Disposable inbox

In a **test project only**, use the same team settings and append the Mailpit
override. Use a dedicated private TLS certificate and `.invalid` test addresses.
Messages remain in a temporary inbox visible to anyone on the host loopback.

```sh
export COMPOSE_FILE=compose.yaml:compose.team.yaml:docker/compose.mailpit.yaml
docker compose up -d --build --wait
```

Open the [local mailbox](http://127.0.0.1:8025) on the host. No email leaves
Mailpit. Test recipients use the links on separate browser profiles. Never
run the mailbox override on an organization's deployment.

## Connect Google Docs and OpenAI explicitly

Manual setup needs no reviewer. For live Google Docs, use the Codex overlay
only when Codex is the selected harness. Use a dedicated account with access
to the Google Drive connector and only the approved plans. The host can read
its saved Codex session. Do not mount your personal home or credentials.
The container needs outbound access to the authorized services. The workspace
stays private. Plans, prompts and evidence go to the selected model. Confirm
organization policy before enabling this connection.

Put one approved Google Doc edit URL per line in a private file outside the
repository, readable by UID 1000. Everyone in the workspace can import any
listed plan. The overlay installs a pinned CLI for Linux x86_64 or arm64.

```sh
export HARNESS=codex ASEXEC_REVIEWER=codex
export ASEXEC_DOCS="$HOME/private/asexec-docs"
export COMPOSE_FILE="${COMPOSE_FILE:-compose.yaml}:compose.codex.yaml"
docker compose up -d --build --wait
docker compose exec app codex login --device-auth
docker compose exec app codex login status
```

Use the account approved for these documents. Complete device login privately.
In **Add plan**, paste each link separately. If access is missing the import must
fail. No other harness is selected automatically. Keep the allowlist and the
same Compose configuration for restarts. Recreate the app after changing the file.
Revoke external credentials before decommissioning the project.

## Operations

Use `docker compose config --quiet`, `ps -a`, `logs --tail=50 app db`,
`restart app`, `stop`, `start` and `up -d --build --wait` with the same configuration.
Inspect logs privately. Verify the host listener with `docker compose port app 8787`.
If an occupied port prevented startup, release it first. Once the database is
healthy, run `docker compose up -d --force-recreate --no-deps --wait app` and
test the actual URL. PostgreSQL and its generated credentials live on project
volumes. PostgreSQL has no host port. The app runs without root, with a read-only
image and a private writable home. Use [backup and restore](restore.md) before
changes. `docker compose down` keeps named volumes. **Never use `down -v` on
a register you need.** Run [the full acceptance test](../tests/google_docs_demo/team_sync/FULL_TEST.md)
only on disposable projects.
