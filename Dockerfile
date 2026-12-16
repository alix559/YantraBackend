# Self-contained Paper Evaluator Artifact Container
# Bundles:
#   - PostgreSQL (versioned declarative rule store & `found` audit trail)
#   - Trealla Prolog (compiled from source matching tools/TPL_VERSION, with libpq FFI)
#   - YantraBackend Python package + FastHTML Paper Evaluator Showcase Web UI
#
# Supports both linux/amd64 and linux/arm64 (Apple Silicon) natively.

FROM python:3.13-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    YANTRA_ROOT=/opt/yantra \
    YANTRA_PGDATA=/var/lib/yantra/pgdata \
    YANTRA_PGPORT=5433 \
    YANTRA_PGDATABASE=yantra \
    YANTRA_PGUSER=yantra \
    YANTRA_PGSUPER=postgres \
    PORT=5002

# 1. System packages: PostgreSQL server + libpq (for Trealla FFI) + Trealla build deps
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        curl \
        git \
        libedit-dev \
        libffi-dev \
        libpq-dev \
        libpq5 \
        libssl-dev \
        pkg-config \
        postgresql \
        xxd \
    && rm -rf /var/lib/apt/lists/*

# 2. Build Trealla Prolog pinned to tools/TPL_VERSION (multi-arch: amd64 & arm64)
COPY tools/TPL_VERSION /tmp/TPL_VERSION
RUN TPL_VER="$(tr -d '[:space:]' < /tmp/TPL_VERSION)" \
    && git clone --depth 1 --branch "${TPL_VER}" https://github.com/trealla-prolog/trealla-prolog.git /tmp/trealla \
    && make -C /tmp/trealla -j"$(nproc)" \
    && install -m 0755 /tmp/trealla/tpl /usr/local/bin/tpl \
    && rm -rf /tmp/trealla /tmp/TPL_VERSION \
    && tpl --version \
    && tpl -q -g "use_module(library(postgres)), halt."

# 3. Copy repository into /opt/yantra/YantraBackend (matches hs.yantra_root())
WORKDIR /opt/yantra/YantraBackend
COPY . .

# 4. Install yantrabackend package
RUN pip install --no-cache-dir -e ./yantrabackend \
    && mkdir -p /var/lib/yantra \
    && chmod 755 /var/lib/yantra \
    && chmod +x /opt/yantra/YantraBackend/docker-entrypoint.sh

EXPOSE 5002

HEALTHCHECK --interval=15s --timeout=5s --start-period=25s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/health" || exit 1

ENTRYPOINT ["/opt/yantra/YantraBackend/docker-entrypoint.sh"]
