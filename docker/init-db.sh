#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username postgres --dbname asexec <<'SQL'
\set password `cat /run/admin/password`
CREATE ROLE asexec LOGIN PASSWORD :'password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE ALL ON DATABASE asexec FROM PUBLIC;
GRANT CONNECT ON DATABASE asexec TO asexec;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO asexec;
SQL
