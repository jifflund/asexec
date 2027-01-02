# Back up and restore one AsExec installation

Use the PostgreSQL tools in the Compose database container. Use this procedure
only for a workspace whose owner has completed setup. Keep the owner's full
**Key ID** from **People & keys** in a trusted record independent of the backup.
On the owner's device, use **People & keys → Connect agent → Save private key**
and protect the file in encrypted storage. The database cannot replace that key.

## Back up

Run in the checkout with the same Compose project name and configuration as the
live installation. Check the project name and database first. The example creates
a fresh private directory under the operator's home. Use encrypted storage. The
dump contains plans, audit history, personal data and credential digests.

```sh
set -eu
umask 077
docker compose ps
backup_dir=$(mktemp -d "$HOME/asexec-backup.XXXXXXXX")
docker compose exec -T db pg_dump -U asexec -d asexec -Fc --no-privileges \
  --exclude-table-data=public.gateway_activation > "$backup_dir/register.dump"
docker compose exec -T db pg_restore --list < "$backup_dir/register.dump" > /dev/null
printf 'Keep the backup directory private: %s\n' "$backup_dir"
```

The exclusion is essential. It removes the row that permits startup. A full
volume copy or a generic dump can retain that row and old credentials. Never
start the app against such a copy. Keep the archive in authenticated backup
storage and record the matching application revision. A directory listing only
checks readability. Run the restore drill below to verify the backup.

## Restore offline into an isolated project

Use a trusted archive from this installation only. Verify its integrity and
the owner's continued authorization independently. Use the matching checkout.
Keep the source project untouched. Choose an unused project name and loopback
port after checking existing projects, containers and volumes. In a new shell
set `backup_dir` to the saved directory. Replace the example project name,
port and key ID. Obtain the full fingerprint from the trusted owner record.

```sh
set -eu
docker compose ls -a
docker volume ls
docker ps
export ASEXEC_PORT=18787
recovery_project=asexec-recovery-01
owner_key_id='sha256:REPLACE_WITH_THE_FULL_OWNER_FINGERPRINT'
recovery() { docker compose -f compose.yaml -p "$recovery_project" "$@"; }
recovery build app
recovery up -d --wait db
recovery exec -T db pg_restore -U asexec -d asexec \
  --single-transaction --no-owner --no-privileges < "$backup_dir/register.dump"
test "$(recovery exec -T db psql -U asexec -d asexec -Atc \
  'SELECT count(*) FROM gateway_activation')" = 0
recovery run --rm -T --no-deps app python -m examples.dashboard.pg_restore \
  --owner-key-id "$owner_key_id"
recovery up -d --wait app
recovery ps
```

Stop on any error. A missing or mismatched owner, an already active database
or an invalid key ID must block activation. Leave the app offline if you
cannot verify the fingerprint. Never edit the activation row by hand.

## Verify before serving teammates

1. Open the recovered loopback origin on the owner's machine. Use **Sign in
   with a saved key** on the owner device if the browser origin has changed.
   The owner proves possession locally. Never send a private key to the server.
2. Confirm only the owner appears. Verify experiments, evidence, signatures
   and history against independent records. Review outstanding requests and
   failed imports before resuming work.
3. Check that old sessions, agent tokens, outstanding links and other members'
   devices no longer work. The restore retires other profiles, preserves audit
   history and records the recovery. Open experiments can require reassignment
   and fresh signatures. Interrupted imports need a manual retry.
4. Keep only one installation in service. For a real cutover, restore the
   intended private HTTPS origin, trusted certificate, SMTP and any approved
   external connections before allowing teammates back. Invite current members
   again to enroll with new keys. Each person creates a fresh agent token locally.

After a drill, stop and remove only the disposable recovery project. Verify its
name and volumes first. Keep the source project and archive intact.

```sh
recovery ps -a
recovery down -v
```
