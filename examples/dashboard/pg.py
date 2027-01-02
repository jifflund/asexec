"""PostgreSQL register and gateway tables share one private database per installation."""

import os
from contextlib import contextmanager
from pathlib import Path

import psycopg

from .storage import SQLRegister, active_connection


def database_url():
    """Keep connection secrets out of storage.json, including on container recreation."""
    direct = os.getenv("ASEXEC_DATABASE_URL")
    path = os.getenv("ASEXEC_DATABASE_URL_FILE")
    if bool(direct) == bool(path):
        raise ValueError("Set exactly one of ASEXEC_DATABASE_URL or ASEXEC_DATABASE_URL_FILE.")
    value = (Path(path).read_text() if path else direct).strip()
    if not value.startswith(("postgresql://", "postgres://")):
        raise ValueError("Supply a PostgreSQL connection URL.")
    return value


class Connection(psycopg.Connection):
    """The gateway's static SQL uses ? placeholders. Bind all values through psycopg."""

    def execute(self, query, params=None, **options):
        if params:
            query = query.replace("%", "%%").replace("?", "%s")
        return super().execute(query, params, **options)

    def executescript(self, schema):
        self.execute(schema)


@contextmanager
def connect(url):
    active = active_connection(url)
    if active is not None:
        yield active
    else:
        with Connection.connect(url, connect_timeout=10) as db:
            yield db


def require_active(db):
    if not db.execute("SELECT id FROM gateway_activation WHERE id=1").fetchone():
        raise ValueError("Restored database is quarantined. Follow docker/restore.md.")


class Postgres(SQLRegister):
    def __init__(self):
        self._url = database_url()
        with connect(self._url) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS head (id INTEGER PRIMARY KEY CHECK(id=1),"
                " version BIGINT NOT NULL, payload BYTEA NOT NULL)"
            )

            # The backup procedure omits this row. A populated register without
            # it must pass offline owner verification before either service opens.
            db.execute(
                "CREATE TABLE IF NOT EXISTS gateway_activation (id INTEGER PRIMARY KEY CHECK(id=1))"
            )
            db.execute(
                "INSERT INTO gateway_activation SELECT 1 WHERE NOT EXISTS "
                "(SELECT 1 FROM head) ON CONFLICT DO NOTHING"
            )
            require_active(db)

    def db(self):
        return connect(self._url)
