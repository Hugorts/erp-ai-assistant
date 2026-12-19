#!/bin/sh
# Runs as postgres in a dedicated Compose container. Never run on an existing cluster.
set -eu
umask 077
DATA=$(mktemp -d /tmp/erp-seed.XXXXXXXX)
SOCKET=/var/run/postgresql
test "$(id -un)" = postgres
test -w "$SOCKET"
initdb -D "$DATA" -U postgres --encoding=UTF8 --locale=C --auth-local=peer --auth-host=reject >/dev/null
# The bootstrap socket is private. The application cannot access it.
pg_ctl -D "$DATA" -o "-h '' -k $DATA -p 5432" -w start >/dev/null
createdb -h "$DATA" -U postgres -p 5432 erp_demo
psql -X -h "$DATA" -p 5432 -U postgres -v ON_ERROR_STOP=1 -d erp_demo -f /opt/erp-seed.sql >/dev/null
pg_ctl -D "$DATA" -m fast -w stop >/dev/null
# Only the read role on the single synthetic database can use the shared socket.
# A peer check requires the postgres OS account for bootstrap administration.
cat >"$DATA/pg_hba.conf" <<'HBA'
local all postgres peer
local erp_demo erp_reader trust
local all all reject
HBA
exec postgres -D "$DATA" -h '' -k "$SOCKET" -p 5432 -c unix_socket_permissions=0777
