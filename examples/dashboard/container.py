"""One Compose project is one private installation."""

import os
import sys
from pathlib import Path
from urllib.parse import urlsplit


def health(origin):
    import http.client
    import ssl

    import psycopg

    from .pg import database_url

    with psycopg.connect(database_url(), connect_timeout=3) as db:
        if not db.execute("SELECT 1 FROM head WHERE id=1").fetchone():
            raise SystemExit(1)
    # A liveness probe on the container's own loopback. Client TLS validation
    # belongs to the browsers and MCP clients using the LAN hostname.
    url = urlsplit(origin)
    if url.scheme == "https":
        client = http.client.HTTPSConnection(
            "127.0.0.1", 8787, timeout=2, context=ssl._create_unverified_context()
        )
    else:
        client = http.client.HTTPConnection("127.0.0.1", 8787, timeout=2)
    client.request("GET", "/", headers={"Host": url.netloc})
    if client.getresponse().status != 200:
        raise SystemExit(1)


def main():
    os.umask(0o077)
    command = sys.argv[1:]
    origin = os.environ["ASEXEC_ORIGIN"]
    if command == ["health"]:
        return health(origin)
    import uvicorn

    from asexec.canonical import serialize_canonical

    from . import storage
    from .board import doc_id
    from .team import Gateway, Server

    root = Path.home() / "register"
    root.mkdir(exist_ok=True, mode=0o700)
    if not (root / "storage.json").exists():
        empty = dict(keys=[], runs=[], revision=0, jobs={}, demoPeople=[])
        storage.initialize(root, {"provider": "postgres"}, serialize_canonical(empty), attach=True)
    docs = []
    if allowlist := os.getenv("ASEXEC_ALLOWLIST"):
        docs = [
            doc_id(line.strip())
            for line in Path(allowlist).read_text().splitlines()
            if line.strip()
        ]
        if not docs or not os.getenv("ASEXEC_REVIEWER"):
            raise SystemExit("Supply a Doc allowlist and select the active reviewer.")
    gateway = Gateway(root, origin, docs=docs)
    if command == ["owner"]:
        try:
            print(origin + "/join#" + gateway.enrollment.bootstrap())
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        return
    if command:
        raise SystemExit("Expected owner, health or no argument.")
    tls = {}
    if gateway.secure:
        tls = dict(ssl_certfile="/run/tls/fullchain.pem", ssl_keyfile="/run/tls/privkey.pem")
    config = uvicorn.Config(
        gateway.app(),
        host="0.0.0.0",
        port=8787,
        proxy_headers=False,
        access_log=False,
        log_level="warning",
        **tls,
    )
    Server(config, gateway).run()


if __name__ == "__main__":
    main()
