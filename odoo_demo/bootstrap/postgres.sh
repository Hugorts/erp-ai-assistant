#!/bin/bash
set -eu
# Bootstrap needs a password; neither app nor host needs to know it.
umask 077
od -An -N32 -tx1 /dev/urandom | tr -d ' \n' >/tmp/bootstrap
export POSTGRES_PASSWORD_FILE=/tmp/bootstrap
exec docker-entrypoint.sh postgres -c listen_addresses='' -c max_connections=35 -c shared_buffers=64MB -c jit=off -c hba_file=/opt/erp/pg_hba.conf
