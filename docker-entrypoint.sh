#!/usr/bin/env bash
set -euo pipefail

export YANTRA_ROOT="${YANTRA_ROOT:-/opt/yantra}"
export YANTRA_PGDATA="${YANTRA_PGDATA:-/var/lib/yantra/pgdata}"
export YANTRA_PGPORT="${YANTRA_PGPORT:-5433}"
export PORT="${PORT:-5002}"

mkdir -p "$(dirname "$YANTRA_PGDATA")"
chmod 755 "$(dirname "$YANTRA_PGDATA")"

echo "[yantra] Initializing PostgreSQL rule store at ${YANTRA_PGDATA} (port ${YANTRA_PGPORT})..."
python -c "from yantrabackend.hs import seed_if_empty, tpl_version; seed_if_empty(); print('[yantra] Ready:', tpl_version())"

APP_PID=""
cleanup() {
    echo "[yantra] Shutting down application and PostgreSQL cleanly..."
    if [ -n "$APP_PID" ] && kill -0 "$APP_PID" 2>/dev/null; then
        kill -TERM "$APP_PID" 2>/dev/null || true
        wait "$APP_PID" 2>/dev/null || true
    fi
    PGBIN="$(python -c 'from yantrabackend.hs import pg_bin; print(pg_bin())')"
    if [ -f "${YANTRA_PGDATA}/postmaster.pid" ]; then
        runuser -u postgres -- "${PGBIN}/pg_ctl" -D "$YANTRA_PGDATA" -m fast stop || true
    fi
}
trap cleanup SIGTERM SIGINT

echo "[yantra] Starting Paper Evaluator Showcase UI on http://0.0.0.0:${PORT}"
python -m yantrabackend.artifact &
APP_PID=$!
wait "$APP_PID"
cleanup
