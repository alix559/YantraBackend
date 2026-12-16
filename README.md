# Yantra HS — Neuro-Symbolic HS Tariff Classification Artifact

Companion software artifact for the paper:
> **A Neuro-Symbolic Architecture for Harmonized System (HS) Tariff Classification: Crystallizing LLM Search into Auditable Prolog Rules** (`docs/hs_paper02.md`)

This artifact packages the implemented **Trealla Prolog (`v4.1.5`)** three-valued (Kleene) symbolic engine, **PostgreSQL** versioned declarative rule store (`library(postgres)`), **LLM attribute extraction pipeline** (`state_case`), and an interactive **FastHTML evaluator showcase web interface** into a single self-contained Docker container.

---

## Prerequisites

- **Docker** (Docker Desktop on macOS/Windows or Docker Engine + Compose v2 on Linux). The image builds natively on both `linux/amd64` and `linux/arm64` (Apple Silicon).
- **LLM API Key (optional):** Required only for unstructured commercial-invoice extraction (**Tab 1: `D-full`**) and **Test 7 (Sec. 4.7)** of the verification suite. Supported providers:
  - **Anthropic** (`claude-haiku-4-5` — *paper default*, `claude-sonnet-4-5`)
  - **OpenAI** (`gpt-4o-mini`, `gpt-4o`)
  - **Google Gemini** (`models/gemini-2.5-flash`)
  - Any other provider/model string supported by `fastllm` (e.g., `openrouter/...`).
- **No API key is required** to evaluate the pure symbolic Trealla Prolog + PostgreSQL engine (`D-oracle`), Kleene guard evaluator, live statutory amendments, drift detection, or Sections 4.1–4.6 of the verification suite.

---

## Quick Start (Docker — Recommended for Evaluators)

### Option A: Docker Compose

From the repository root (`YantraBackend/`):

```bash
docker compose up --build
```

Then open **`http://localhost:5002`** in your browser.

- On first startup, the container automatically initializes PostgreSQL (port `5433` internal), applies `prolog/schema.sql`, and seeds the 2026 Canadian Customs Tariff research slice (`5 active` + `1 draft` Canadian rule units + the `test` ambiguity fixture).
- On your first visit, the web interface prompts for an LLM API key and model. Your key is kept **in server memory for your browser session only** and is never written to disk or PostgreSQL. You can also click **Skip — Use Symbolic Mode** and enter a key later from the top bar.

To stop the container (preserving PostgreSQL state in the `yantra_pgdata` volume):

```bash
docker compose down
```

To stop and wipe the PostgreSQL volume for a completely fresh database:

```bash
docker compose down -v
```

### Option B: Plain Docker (without Compose)

```bash
docker build -t yantra-hs-artifact .
docker run --rm -p 5002:5002 yantra-hs-artifact
```

To change the host port (e.g., `8080`) or pre-supply an API key via environment variable instead of the web modal:

```bash
docker run --rm -p 8080:5002 \
  -e ANTHROPIC_API_KEY="sk-ant-..." \
  -e YANTRA_MODEL="claude-haiku-4-5" \
  yantra-hs-artifact
```

Supported optional environment variables: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `YANTRA_MODEL`, `PORT`.

---

## Local Installation (Without Docker)

If you prefer to run directly on a Linux host without Docker:

### 1. System Dependencies

- **PostgreSQL 15+** (binaries under `/usr/lib/postgresql/<ver>/bin`, plus `libpq5` / `libpq-dev` for Trealla's `library(postgres)` FFI)
- **Trealla Prolog `v4.1.5`** (matching `tools/TPL_VERSION`):
  ```bash
  git clone --depth 1 --branch v4.1.5 https://github.com/trealla-prolog/trealla-prolog.git /tmp/trealla
  make -C /tmp/trealla -j"$(nproc)"
  sudo install -m 0755 /tmp/trealla/tpl /usr/local/bin/tpl
  tpl -q -g "use_module(library(postgres)), halt."
  ```
  *(On `linux/x86_64`, a prebuilt `tools/tpl` binary is also included and auto-detected if `tpl` is not on `PATH`.)*

### 2. Python Package Installation

Using `pip` (Python 3.11+):

```bash
pip install -e ./yantrabackend
```

Or using `pixi`:

```bash
pixi install
```

### 3. Launch the Artifact Showcase

```bash
yantra-artifact
# or:
python -m yantrabackend.artifact
```

Then open **`http://localhost:5002`**.

*(Note: `hs.ensure_db()` uses `runuser -u postgres` to initialize and manage the local PostgreSQL cluster at `YANTRA_PGDATA`, defaulting to `../db` on port `5433`. Set `YANTRA_PGDATA`, `YANTRA_PGPORT`, `YANTRA_PGBIN`, or `YANTRA_TPL` if you need custom paths.)*

---

## Paper-to-Artifact Walkthrough

Each tab in the web interface maps directly to the implemented architecture and verification results in `docs/hs_paper02.md`:

| UI Tab | URL | Paper Sections | Implemented Capabilities Showcased |
|---|---|---|---|
| **1. End-to-End Classifier (`D-full`)** | `/` | Sec. 3.6, 4.7, 6.2 | Unstructured commercial-invoice text → single `state_case` LLM extraction → deterministic Trealla Prolog classification, proof path (`section` → `chapter` → `heading` → `subheading` → `item`), legal-note redirects (`via_note`), multi-turn clarification & declined-answer escalation (`attr_unknown/2` → `human_review`) at **zero extra LLM calls**, and automatic `status = 'found'` audit logging. Includes 8 one-click paper presets. |
| **2. Symbolic & Kleene Lab (`D-oracle`)** | `/symbolic` | Sec. 3.3, 3.4, 4.1–4.5 | Zero-LLM interactive classifier built dynamically from PostgreSQL `vocabulary`, 11 one-click scenarios from Section 4 (incremental 5-step Ch. 1 walk, Kleene short-circuiting on `purpose=slaughter`, symmetric `"Other"` protection, chapter-hint fall-through `[02, 01]`, circus elephant `9508.10.00` redirect, salmon `03` & unfit beef `05.11` exclusions, `species=unicorn` domain validation, `human_review`, and `jurisdiction=test` ambiguity), plus an interactive `eval_cond/3` Kleene evaluator (including numeric `between`/`gte`/`lt`). |
| **3. Rule Store & Audit Trail** | `/rules` | Sec. 3.1, 3.2, 3.5, 4.6, 5 | **LLM Discover & Crystallize (Web Search + Internal Knowledge → Trealla Prolog)** to research new HS rules, merge vocabulary, store into PostgreSQL as `draft` or `active` with automatic `audit_tree/0` rollback protection, and test live in Trealla; live PostgreSQL `rules` table (`active`/`draft`) with provenance (`version`, `updated_by`, `updated_at`), inline Prolog editor (`upsert_rule`), one-click **Sec. 4.6 experiments** (*Amend `chapter_01` with `dam_registered`* → live `drift()` + `insufficient_info`, *Promote `chapter_99` `draft` → `active`* → live `ambiguous(['01', '99'])`, and *Reset via `seed()`*), persisted `status = 'found'` case audit trail, and read-only source viewers for `prolog/engine.pl`, `prolog/store.pl`, and `prolog/schema.sql`. |
| **4. Paper Verification Suite** | `/verify` | Sec. 4.1–4.7 | One-click reproducibility runner executing all 7 verification groups from `yantrabackend/ship/02_hs.ipynb` live against Trealla Prolog + PostgreSQL with pass/fail badges and millisecond timings. Sections 4.1–4.6 run without an API key; Section 4.7 runs automatically when an API key is configured. |

---

## Programmatic JSON API & Health Check

For scripted evaluation against the running container:

- **Health check** (verifies PostgreSQL connectivity, Trealla Prolog, active rules, and drift):
  ```bash
  curl -s http://localhost:5002/health
  ```

- **Symbolic classification (`D-oracle`, zero LLM cost):**
  ```bash
  curl -s -X POST http://localhost:5002/api/classify \
    -H "Content-Type: application/json" \
    -d '{"attrs": {"state": "live", "species": "elephant", "use": "circus"}}'
  ```

- **Unstructured text classification (`D-full`):**
  ```bash
  curl -s -X POST http://localhost:5002/api/classify-text \
    -H "Content-Type: application/json" \
    -H "X-API-Key: sk-ant-..." \
    -d '{
      "model": "claude-haiku-4-5",
      "description": "12 head live purebred Angus cattle imported for breeding. Livestock Pedigree Act registration certificates attached. Not travelling circus or menagerie animals."
    }'
  ```

- **Discover & crystallize a new Prolog rule via LLM (internal knowledge + live web search):**
  ```bash
  curl -s -X POST http://localhost:5002/api/discover-rule \
    -H "Content-Type: application/json" \
    -H "X-API-Key: sk-ant-..." \
    -d '{
      "model": "claude-haiku-4-5",
      "use_web_search": true,
      "auto_activate": false,
      "product_description": "400 kg aged cheddar cheese packed in vacuum blocks."
    }'
  ```

---

## Repository Layout

```text
YantraBackend/
├── Dockerfile                        # Multi-arch image (PostgreSQL + Trealla v4.1.5 + FastHTML)
├── compose.yaml                      # Single-command Docker Compose setup
├── docker-entrypoint.sh              # Initializes/seeds PostgreSQL & launches artifact UI
├── docs/
│   └── hs_paper02.md                 # Paper manuscript
├── prolog/
│   ├── engine.pl                     # Generic Kleene 3-valued evaluator, walker & protocol emitter
│   ├── store.pl                      # PostgreSQL loader (library(postgres)) & audit_tree/0
│   └── schema.sql                    # Versioned `rules` table DDL
├── tools/
│   └── TPL_VERSION                   # Pinned Trealla Prolog release (v4.1.5)
└── yantrabackend/
    ├── pyproject.toml                # Python package definition & `yantra-artifact` entry point
    ├── ship/02_hs.ipynb              # Literate source & verification notebook
    └── yantrabackend/
        ├── hs.py                     # PostgreSQL lifecycle, Trealla bridge & LLM extractor
        ├── artifact.py               # Paper evaluator showcase web UI & JSON API
        └── conversation.py           # Original clikernel-backed FastHTML interface
```
