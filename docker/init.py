"""Private credentials are generated once per Compose project, never in Docker logs."""

import ipaddress
import os
import secrets
from pathlib import Path

if bind := os.getenv("ASEXEC_BIND"):
    ip = ipaddress.IPv4Address(bind)
    if not any(
        ip in ipaddress.ip_network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")
    ):
        raise SystemExit("Bind to one private LAN or VPN IPv4 address.")
os.umask(0o077)
admin = Path("/admin")
private = Path("/app")
for directory, uid in ((admin, 70), (private, 1000)):
    directory.chmod(0o700)
    os.chown(directory, uid, uid)
for path in (admin / "postgres", admin / "password"):
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    os.chown(path, 70, 70)
url = private / "url"
url.write_text(f"postgresql://asexec:{(admin / 'password').read_text()}@db/asexec")
os.chown(url, 1000, 1000)
