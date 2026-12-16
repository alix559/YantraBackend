"""Evaluator artifact web application for the Neuro-Symbolic HS Tariff paper.

Showcases all implemented components of docs/hs_paper02.md over live
Trealla Prolog (`prolog/engine.pl`, `prolog/store.pl`) and PostgreSQL (`rules`):
  1. End-to-End Unstructured Commercial Text Classifier (D-full, Sec. 3.6 & 4.7)
     with interactive multi-turn clarification and declined-answer escalation.
  2. Direct Symbolic & Kleene Three-Valued Logic Lab (D-oracle, Sec. 3.3-3.4 & 4.1-4.5)
     running at zero LLM cost.
  3. Versioned PostgreSQL Rule Store, Live Statutory Amendments, Draft Isolation,
     Drift Detection, and `status = 'found'` Audit Trail (Sec. 3.1, 3.5 & 4.6).
  4. Automated Section 4 Paper Verification Suite Runner (Sec. 4.1-4.7).
"""

from __future__ import annotations

import asyncio, json, os, re, sys, time, uuid
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import uvicorn
from fasthtml.common import *

for _p in [Path(__file__).resolve().parent, *Path(__file__).resolve().parents]:
    if (_p / 'yantrabackend' / 'hs.py').is_file():
        if str(_p) not in sys.path:
            sys.path.insert(0, str(_p))
        break

from yantrabackend import hs

app, rt = fast_app(pico=False)

_SESSIONS: dict[str, SimpleNamespace] = {}
_COOKIE = 'yantra_sid'

MODEL_PRESETS = [
    ('claude-haiku-4-5', 'Anthropic · claude-haiku-4-5 (Paper default)'),
    ('claude-sonnet-4-5', 'Anthropic · claude-sonnet-4-5'),
    ('gpt-4o-mini', 'OpenAI · gpt-4o-mini'),
    ('gpt-4o', 'OpenAI · gpt-4o'),
    ('models/gemini-2.5-flash', 'Google Gemini · gemini-2.5-flash'),
]

INVOICE_PRESETS = [
    (
        'Sec. 4.7 · Purebred Angus cattle (complete)',
        '12 head live purebred Angus cattle imported for breeding. '
        'Livestock Pedigree Act registration certificates attached. '
        'These are not travelling circus or menagerie animals.',
    ),
    (
        'Sec. 6.2 · Missing LPA certificate trap',
        '8 head live purebred Angus breeding heifers with elite pedigree-quality genetics '
        'for our ranch breeding program. Not travelling circus or menagerie animals.',
    ),
    (
        'Sec. 4.2 · Slaughter cattle (Kleene short-circuit)',
        '20 head live Holstein cattle imported for slaughter at an Alberta abattoir. '
        'Not circus or menagerie animals.',
    ),
    (
        'Sec. 4.4 · Travelling circus elephant (Note 1(c) redirect)',
        'One live African elephant imported as part of a travelling circus and menagerie troupe.',
    ),
    (
        'Sec. 4.4 · Live Atlantic salmon (Note 1(a) exclusion)',
        '500 live Atlantic salmon smolts shipped in oxygenated tanks for aquaculture, not a circus.',
    ),
    (
        'Sec. 4.4 · Fresh/chilled boneless beef (Ch. 2)',
        '1,200 kg fresh chilled boneless beef striploin from cattle, inspected and fit for human consumption.',
    ),
    (
        'Sec. 4.4 · Unfit bovine meat (Ch. 2 exclusion -> 05.11)',
        '800 kg chilled boneless beef trimmings from cattle, condemned as unfit for human consumption.',
    ),
    (
        'Sec. 4.5 · Dairy product (out-of-scope -> unclassified)',
        '400 kg aged cheddar cheese (dairy product, non-live) packed in vacuum blocks.',
    ),
]

ORACLE_SCENARIOS = {
    'sec41_start': {
        'label': 'Sec. 4.1 · Ch. 1 incremental start',
        'note': "Starts with only `species=cattle` and hint `candidates=['01']`. Answer each deterministic question to walk all 5 layers.",
        'attrs': {'species': 'cattle'},
        'candidates': ['01'],
        'declined': [],
        'jurisdiction': 'ca',
    },
    'sec42_shortcircuit': {
        'label': 'Sec. 4.2 · Kleene short-circuit (slaughter)',
        'note': '`purpose=slaughter` makes `all([eq(purpose, breeding), eq(lpa_certified, true)])` immediately `false`, classifying to `0102.29.00` without asking `lpa_certified`.',
        'attrs': {'state': 'live', 'species': 'cattle', 'use': 'other', 'purpose': 'slaughter'},
        'candidates': ['01'],
        'declined': [],
        'jurisdiction': 'ca',
    },
    'sec42_symmetric': {
        'label': 'Sec. 4.2 · Symmetric "Other" guard',
        'note': '`purpose=breeding` without `lpa_certified`: both `0102.21.00` and `not(...)` (`0102.29.00`) evaluate to `unknown([lpa_certified])`, preventing a silent fallback to "Other".',
        'attrs': {'state': 'live', 'species': 'cattle', 'use': 'other', 'purpose': 'breeding'},
        'candidates': ['01'],
        'declined': [],
        'jurisdiction': 'ca',
    },
    'sec43_fallthrough': {
        'label': 'Sec. 4.3 · Wrong hint fall-through ([02, 01])',
        'note': 'Prolog verifies ancestor guards for candidate `02` (`false`), skips it, and classifies under `01` (`0102.21.00`).',
        'attrs': {'state': 'live', 'species': 'cattle', 'use': 'other', 'purpose': 'breeding', 'lpa_certified': True},
        'candidates': ['02', '01'],
        'declined': [],
        'jurisdiction': 'ca',
    },
    'sec43_wrongonly': {
        'label': 'Sec. 4.3 · Wrong hint only ([02] -> unclassified)',
        'note': 'Only candidate `02` is supplied for live cattle; its guard fails and the engine returns `unclassified`.',
        'attrs': {'state': 'live', 'species': 'cattle', 'use': 'other', 'purpose': 'breeding', 'lpa_certified': True},
        'candidates': ['02'],
        'declined': [],
        'jurisdiction': 'ca',
    },
    'sec44_circus': {
        'label': 'Sec. 4.4 · Circus elephant redirect (9508.10.00)',
        'note': 'Ch. 1 Note 1(c) exclusion fires at node `01` and lands inside encoded `redirect_95`, preserving `via_from`, `via_note`, and final code `9508.10.00`.',
        'attrs': {'state': 'live', 'species': 'elephant', 'use': 'circus'},
        'candidates': [],
        'declined': [],
        'jurisdiction': 'ca',
    },
    'sec44_salmon': {
        'label': 'Sec. 4.4 · Live salmon exclusion (-> 03)',
        'note': 'Ch. 1 Note 1(a) excludes aquatic species (`isa(species, aquatic)`) to unencoded chapter `03`.',
        'attrs': {'state': 'live', 'species': 'salmon', 'use': 'other'},
        'candidates': [],
        'declined': [],
        'jurisdiction': 'ca',
    },
    'sec44_unfit_beef': {
        'label': 'Sec. 4.4 · Unfit bovine meat (-> 05.11)',
        'note': 'Ch. 2 exclusion `eq(fit_for_human, no)` redirects meat unfit for human consumption to `05.11`.',
        'attrs': {
            'state': 'dead', 'product_type': 'meat', 'species': 'cattle',
            'temperature': 'fresh_or_chilled', 'cut_type': 'boneless', 'fit_for_human': 'no',
        },
        'candidates': [],
        'declined': [],
        'jurisdiction': 'ca',
    },
    'sec45_invalid': {
        'label': 'Sec. 4.5 · Invalid attribute (species=unicorn)',
        'note': '`invalid_attrs/2` short-circuits before tree walking because `unicorn` violates `attr_domain(species, ...)`.',
        'attrs': {'state': 'live', 'species': 'unicorn', 'use': 'other'},
        'candidates': [],
        'declined': [],
        'jurisdiction': 'ca',
    },
    'sec45_human_review': {
        'label': 'Sec. 4.5 · Declined answers (-> human_review)',
        'note': 'When blocking attributes `purpose` and `lpa_certified` are both recorded in `attr_unknown/2`, the engine escalates to `human_review`.',
        'attrs': {'state': 'live', 'species': 'cattle', 'use': 'other'},
        'candidates': ['01'],
        'declined': ['purpose', 'lpa_certified'],
        'jurisdiction': 'ca',
    },
    'sec45_ambiguous': {
        'label': 'Sec. 4.5 · Ambiguous branches (jurisdiction=test)',
        'note': 'Separate `test` jurisdiction with two always-true chapters `A` and `B` triggers `ambiguous([A, B])`.',
        'attrs': {},
        'candidates': [],
        'declined': [],
        'jurisdiction': 'test',
    },
}

KLEENE_PRESETS = [
    (
        'Short-circuit AND -> false',
        '{"purpose": "slaughter"}',
        'all([eq(purpose, breeding), eq(lpa_certified, true)])',
    ),
    (
        'Missing conjunct -> unknown([lpa_certified])',
        '{"purpose": "breeding"}',
        'all([eq(purpose, breeding), eq(lpa_certified, true)])',
    ),
    (
        'Numeric between -> true',
        '{"weight_kg": 12}',
        'between(weight_kg, 10, 20)',
    ),
    (
        'Numeric missing -> unknown([weight_kg])',
        '{}',
        'between(weight_kg, 10, 20)',
    ),
    (
        'Taxonomic class isa -> true',
        '{"species": "bison"}',
        'isa(species, bovine)',
    ),
]

DISCOVER_PRESETS = [
    (
        'Ch. 04 · Aged cheddar cheese (dairy)',
        '400 kg aged cheddar cheese (dairy product, non-live, made from cow milk, not grated or powdered) packed in vacuum blocks for retail sale in Canada.',
    ),
    (
        'Ch. 03 · Live Atlantic salmon (Ch. 1 Note 1(a) target)',
        '500 live Atlantic salmon (Salmo salar) smolts shipped in oxygenated tanks for aquaculture in Canada.',
    ),
    (
        'Ch. 09 · Roasted arabica coffee beans',
        '250 kg roasted, non-decaffeinated whole Arabica coffee beans in sealed foil bags imported into Canada.',
    ),
    (
        'Ch. 85 · Lithium-ion rechargeable batteries',
        '1,000 rechargeable lithium-ion battery packs (48V, 100Ah) for commercial energy storage imported into Canada.',
    ),
]


# ---------------------------------------------------------------------------
# Session & environment helpers
# ---------------------------------------------------------------------------

def _env_api_key() -> tuple[str | None, str]:
    hs._load_env()
    model = os.environ.get('YANTRA_MODEL', 'claude-haiku-4-5')
    for var, default_model in [
        ('ANTHROPIC_API_KEY', model),
        ('claude_api_key', model),
        ('OPENAI_API_KEY', 'gpt-4o-mini'),
        ('GEMINI_API_KEY', 'models/gemini-2.5-flash'),
    ]:
        val = (os.environ.get(var) or '').strip()
        if val:
            return val, default_model
    return None, model


def _get_session(request) -> tuple[str, SimpleNamespace, bool]:
    sid = request.cookies.get(_COOKIE)
    is_new = False
    if not sid or sid not in _SESSIONS:
        sid = uuid.uuid4().hex
        is_new = True
        env_key, env_model = _env_api_key()
        _SESSIONS[sid] = SimpleNamespace(
            api_key=env_key,
            key_source='env' if env_key else None,
            model=env_model,
            dismissed_prompt=bool(env_key),
            show_key_modal=False,
            d_full=None,
            d_oracle=None,
            kleene={
                'attrs_json': '{"purpose": "slaughter"}',
                'condition': 'all([eq(purpose, breeding), eq(lpa_certified, true)])',
                'value': None,
                'error': None,
            },
            rule_flash=None,
            rule_error=None,
            edit_rule=None,
            discover=None,
            suite=None,
        )
    return sid, _SESSIONS[sid], is_new


def _with_cookie(resp, sid: str, is_new: bool):
    if is_new:
        resp.set_cookie(_COOKIE, sid, httponly=True, samesite='lax')
    return resp


def _redirect(url: str, sid: str, is_new: bool):
    resp = RedirectResponse(url, status_code=303)
    return _with_cookie(resp, sid, is_new)


def _page_response(content, sid: str, is_new: bool):
    resp = HTMLResponse(to_xml(content))
    return _with_cookie(resp, sid, is_new)


def _mask_key(key: str | None) -> str:
    if not key:
        return 'Not configured'
    if len(key) <= 10:
        return '••••' + key[-2:]
    return key[:6] + '••••' + key[-4:]


def _parse_val(raw: str):
    s = raw.strip()
    if s == 'true':
        return True
    if s == 'false':
        return False
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


def _parse_candidates(text: str) -> list[str] | None:
    if not text or not text.strip():
        return None
    parts = [p.strip() for p in re.split(r'[,\s]+', text.strip()) if p.strip()]
    return hs._chapters(parts) or None


# ---------------------------------------------------------------------------
# Styling & Layout Chrome
# ---------------------------------------------------------------------------

_CSS = """
:root {
  --bg: #f6f7fb;
  --surface: #ffffff;
  --surface-alt: #f1f4f9;
  --border: #dde3ee;
  --text: #182032;
  --muted: #5a657d;
  --accent: #2457d6;
  --accent-soft: #eaf0ff;
  --ok: #137a47;
  --ok-bg: #e7f7ee;
  --warn: #9a5b00;
  --warn-bg: #fff5e0;
  --err: #b42318;
  --err-bg: #fdecec;
  --purple: #6b21a8;
  --purple-bg: #f4ebff;
  --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
}
* { box-sizing: border-box; }
body {
  margin: 0; font-family: var(--sans); color: var(--text); background: var(--bg);
  line-height: 1.5; font-size: 14.5px;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.topbar {
  background: #101828; color: #f8fafc; padding: 14px 24px;
  border-bottom: 1px solid #1e293b;
}
.topbar-inner {
  max-width: 1240px; margin: 0 auto; display: flex; flex-wrap: wrap;
  align-items: center; justify-content: space-between; gap: 12px;
}
.brand h1 { margin: 0; font-size: 17px; font-weight: 700; letter-spacing: -.01em; }
.brand .sub { font-size: 12.5px; color: #94a3b8; margin-top: 2px; }
.status-strip { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.pill {
  display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px;
  border-radius: 999px; font-size: 12px; font-weight: 600;
  background: #1e293b; color: #e2e8f0; border: 1px solid #334155;
}
.pill.ok { background: #0f3d28; color: #86efac; border-color: #166534; }
.pill.warn { background: #452708; color: #fcd34d; border-color: #92400e; }
.pill.btn-pill { cursor: pointer; background: #1d4ed8; color: #fff; border-color: #3b82f6; }
.pill.btn-pill:hover { background: #2563eb; text-decoration: none; }
.navwrap { background: var(--surface); border-bottom: 1px solid var(--border); }
.nav {
  max-width: 1240px; margin: 0 auto; display: flex; flex-wrap: wrap; gap: 4px;
  padding: 0 24px;
}
.nav a {
  padding: 12px 14px; font-weight: 600; font-size: 13.5px; color: var(--muted);
  border-bottom: 2.5px solid transparent; text-decoration: none;
}
.nav a:hover { color: var(--text); }
.nav a.active { color: var(--accent); border-bottom-color: var(--accent); }
.container { max-width: 1240px; margin: 22px auto 60px; padding: 0 24px; }
.card {
  background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
  padding: 18px 20px; margin-bottom: 18px; box-shadow: 0 1px 2px rgba(16,24,40,.04);
}
.card h2 { margin: 0 0 8px; font-size: 16.5px; }
.card h3 { margin: 0 0 8px; font-size: 14.5px; }
.muted { color: var(--muted); font-size: 13px; }
.grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 16px; }
.grid-3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.chips { display: flex; flex-wrap: wrap; gap: 7px; margin: 10px 0 14px; }
.chip {
  background: var(--surface-alt); border: 1px solid var(--border); color: var(--text);
  padding: 6px 10px; border-radius: 7px; font-size: 12.5px; cursor: pointer; font-weight: 500;
}
.chip:hover { background: var(--accent-soft); border-color: #9bb7f7; color: var(--accent); }
textarea, input[type="text"], input[type="password"], select {
  width: 100%; padding: 9px 11px; border: 1px solid #cbd5e1; border-radius: 7px;
  font-family: var(--sans); font-size: 14px; background: #fff; color: var(--text);
}
textarea.mono, input.mono { font-family: var(--mono); font-size: 12.8px; }
label.field { display: block; font-size: 12.5px; font-weight: 600; color: var(--muted); margin-bottom: 4px; }
.btn {
  display: inline-flex; align-items: center; gap: 6px; padding: 8px 14px;
  border-radius: 7px; border: 1px solid var(--border); background: var(--surface);
  color: var(--text); font-weight: 600; font-size: 13.5px; cursor: pointer;
}
.btn:hover { background: var(--surface-alt); text-decoration: none; }
.btn-primary { background: var(--accent); border-color: var(--accent); color: #fff; }
.btn-primary:hover { background: #1d46b3; }
.btn-warn { background: #fff5e0; border-color: #f5c36c; color: #7a4500; }
.btn-warn:hover { background: #ffebc2; }
.btn-danger { background: #fdecec; border-color: #f4b4b4; color: var(--err); }
.btn-danger:hover { background: #fbd5d5; }
.btn-sm { padding: 5px 10px; font-size: 12.5px; }
.row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.badge {
  display: inline-block; padding: 3px 9px; border-radius: 999px;
  font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .03em;
}
.b-classified, .b-active, .b-pass { background: var(--ok-bg); color: var(--ok); }
.b-insufficient_info, .b-draft, .b-skipped { background: var(--warn-bg); color: var(--warn); }
.b-excluded, .b-human_review, .b-ambiguous, .b-invalid, .b-fail { background: var(--err-bg); color: var(--err); }
.b-unclassified, .b-found { background: var(--purple-bg); color: var(--purple); }
.code-hero {
  font-family: var(--mono); font-size: 24px; font-weight: 800; color: var(--ok);
  background: var(--ok-bg); padding: 6px 14px; border-radius: 8px; display: inline-block;
}
.alert {
  padding: 11px 14px; border-radius: 8px; margin: 10px 0; font-size: 13.5px;
  border: 1px solid transparent;
}
.alert-ok { background: var(--ok-bg); border-color: #a6e3c2; color: #0d5932; }
.alert-warn { background: var(--warn-bg); border-color: #f5d08a; color: #7a4700; }
.alert-err { background: var(--err-bg); border-color: #f5b5b5; color: #8c1a11; }
.alert-info { background: var(--accent-soft); border-color: #b7cdfc; color: #193e99; }
pre.codebox {
  background: #0f172a; color: #e2e8f0; padding: 12px 14px; border-radius: 8px;
  overflow-x: auto; font-family: var(--mono); font-size: 12.5px; margin: 6px 0;
  white-space: pre-wrap; word-break: break-word;
}
table.tbl { width: 100%; border-collapse: collapse; font-size: 13.5px; }
table.tbl th, table.tbl td {
  text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); vertical-align: top;
}
table.tbl th { font-size: 12px; text-transform: uppercase; letter-spacing: .04em; color: var(--muted); background: var(--surface-alt); }
.qbox {
  border: 1px solid #f2cf8d; background: #fffdf7; border-radius: 8px;
  padding: 12px 14px; margin: 10px 0;
}
.modal-backdrop {
  position: fixed; inset: 0; background: rgba(15, 23, 42, .62);
  display: flex; align-items: center; justify-content: center; padding: 20px; z-index: 50;
}
.modal-card {
  background: #fff; border-radius: 12px; max-width: 560px; width: 100%;
  padding: 24px 26px; box-shadow: 0 20px 50px rgba(0,0,0,.28);
}
.modal-card h2 { margin: 0 0 6px; font-size: 19px; }
details summary { cursor: pointer; font-weight: 600; padding: 6px 0; }
.meta-kv { display: flex; flex-wrap: wrap; gap: 16px; font-size: 12.5px; color: var(--muted); margin-top: 6px; }
.inline-form { display: inline; }
"""


def _system_stats() -> dict:
    try:
        rows = hs.list_rules_detail('ca')
        active = sum(1 for r in rows if r['status'] == 'active')
        draft = sum(1 for r in rows if r['status'] == 'draft')
        found = sum(1 for r in rows if r['status'] == 'found')
        dr = hs.drift('ca')
        nodes = hs.node_ids('ca')
        return {
            'ok': True, 'active': active, 'draft': draft, 'found': found,
            'drift': dr, 'nodes': len(nodes), 'tpl': hs.tpl_version(), 'error': None,
        }
    except Exception as e:
        return {
            'ok': False, 'active': 0, 'draft': 0, 'found': 0,
            'drift': [], 'nodes': 0, 'tpl': hs.tpl_version(), 'error': str(e),
        }


def _api_key_modal(sess: SimpleNamespace, current_tab: str):
    if not (sess.show_key_modal or (not sess.api_key and not sess.dismissed_prompt)):
        return ''
    preset_values = {m for m, _ in MODEL_PRESETS}
    selected_preset = sess.model if sess.model in preset_values else '__custom__'
    custom_val = '' if sess.model in preset_values else sess.model
    return Div(
        Div(
            H2('Configure LLM API Key'),
            P(
                'Enter an API key to run the end-to-end unstructured text classifier ',
                Code('D-full'), ' (Section 3.6 & 4.7). All symbolic Trealla Prolog + PostgreSQL '
                'features (Tabs 2–4) also run immediately at zero LLM cost without a key.',
                cls='muted',
            ),
            Form(
                Input(type='hidden', name='next_url', value=current_tab),
                Div(
                    Label('LLM Provider & Model', cls='field'),
                    Select(
                        *[
                            Option(label, value=val, selected=(val == selected_preset))
                            for val, label in MODEL_PRESETS
                        ],
                        Option('Custom fastllm model string...', value='__custom__', selected=(selected_preset == '__custom__')),
                        name='model_preset',
                    ),
                    style='margin-top:12px;',
                ),
                Div(
                    Label('Custom Model (optional — used if "Custom" selected)', cls='field'),
                    Input(type='text', name='custom_model', value=custom_val, placeholder='e.g. openrouter/anthropic/claude-haiku-4-5', cls='mono'),
                    style='margin-top:10px;',
                ),
                Div(
                    Label('API Key (stored in memory for this session only — never written to disk)', cls='field'),
                    Input(
                        type='password', name='api_key',
                        placeholder='sk-ant-... (Anthropic) · sk-... (OpenAI) · AIza... (Gemini)',
                        autocomplete='off',
                    ),
                    P(
                        f'Current session key: {_mask_key(sess.api_key)}'
                        + (f' (loaded from environment)' if sess.key_source == 'env' else ''),
                        cls='muted', style='margin:4px 0 0;',
                    ) if sess.api_key else '',
                    style='margin-top:10px;',
                ),
                Div(
                    Button('Save API Key & Continue', type='submit', cls='btn btn-primary'),
                    A('Skip — Use Symbolic Mode', href=f'/settings/skip?next_url={current_tab}', cls='btn'),
                    A('Clear Key', href=f'/settings/clear?next_url={current_tab}', cls='btn btn-danger') if sess.api_key else '',
                    cls='row', style='margin-top:16px;',
                ),
                action='/settings/save', method='post',
            ),
            cls='modal-card',
        ),
        cls='modal-backdrop',
    )


def _layout(active_tab: str, sess: SimpleNamespace, *body):
    stats = _system_stats()
    drift_pill = (
        Span(f"Drift: {', '.join(stats['drift'])}", cls='pill warn')
        if stats['drift'] else Span('Audit & Drift: Clean', cls='pill ok')
    )
    key_label = (
        f"LLM: {sess.model} ({_mask_key(sess.api_key)})"
        if sess.api_key else 'Set LLM API Key'
    )
    tabs = [
        ('/', '1. End-to-End Classifier (D-full)'),
        ('/symbolic', '2. Symbolic & Kleene Lab (D-oracle)'),
        ('/rules', '3. Rule Store & Audit Trail'),
        ('/verify', '4. Paper Verification Suite'),
    ]
    return Html(
        Head(
            Meta(charset='utf-8'),
            Meta(name='viewport', content='width=device-width, initial-scale=1'),
            Title('Yantra HS — Neuro-Symbolic Tariff Classification Artifact'),
            Style(_CSS),
        ),
        Body(
            Div(
                Div(
                    Div(
                        H1('Neuro-Symbolic HS Tariff Classification — Paper Evaluator Artifact'),
                        Div(
                            '2026 Canadian Customs Tariff · Trealla Prolog (Kleene 3-Valued Logic) + PostgreSQL Versioned Rule Store',
                            cls='sub',
                        ),
                        cls='brand',
                    ),
                    Div(
                        Span(stats['tpl'].replace('Trealla Prolog (c) Infradig 2020, ', 'Trealla '), cls='pill'),
                        Span(f"PG Rules: {stats['active']} active · {stats['draft']} draft · {stats['found']} found", cls='pill'),
                        drift_pill if stats['ok'] else Span('DB Error', cls='pill warn'),
                        A(key_label, href=f'/settings/open?next_url={active_tab}', cls='pill btn-pill'),
                        cls='status-strip',
                    ),
                    cls='topbar-inner',
                ),
                cls='topbar',
            ),
            Div(
                Div(
                    *[A(label, href=href, cls=('active' if href == active_tab else '')) for href, label in tabs],
                    cls='nav',
                ),
                cls='navwrap',
            ),
            Div(
                Div(f"Engine / PostgreSQL notice: {stats['error']}", cls='alert alert-err') if not stats['ok'] else '',
                *body,
                cls='container',
            ),
            _api_key_modal(sess, active_tab),
        ),
    )


# ---------------------------------------------------------------------------
# Reusable Result Proof Trace Renderer
# ---------------------------------------------------------------------------

def _render_result_card(result: dict, *, attrs: dict, declined: list, candidates: list | None,
                        answer_action: str, elapsed_ms: float | None = None,
                        llm_calls: int = 0, prolog_calls: int = 1, model: str | None = None,
                        saved_rule: str | None = None, source_description: str | None = None):
    status = result.get('status', 'unknown')
    badge = Span(status.replace('_', ' '), cls=f'badge b-{status}')

    hero = []
    if status == 'classified':
        hero.append(Div(
            Span(result.get('code', ''), cls='code-hero'),
            Span('Deterministic Trealla Prolog proof verified', cls='muted', style='margin-left:10px;'),
            cls='row', style='margin:10px 0;',
        ))
    if result.get('via_note'):
        hero.append(Div(
            B('Legal-Note Redirect Applied: '),
            f"Excluded from node ", Code(result.get('via_from', '')),
            f" → redirected to ", Code(result.get('via_redirect', '')),
            f" citing ", B(result.get('via_note', '')), '.',
            cls='alert alert-info',
        ))
    if status == 'excluded':
        discover_btn = (
            Div(A('Discover & Crystallize Target Rule via LLM + Web Search →', href=f'/rules?discover={quote(source_description)}', cls='btn btn-primary btn-sm'), style='margin-top:8px;')
            if source_description else ''
        )
        hero.append(Div(
            B('Statutory Exclusion Fired: '),
            f"At node ", Code(result.get('node', '')),
            f" → redirected to unencoded target ", Code(result.get('redirect', '')),
            f" citing ", B(result.get('note', '')), '.',
            discover_btn,
            cls='alert alert-warn',
        ))
    if status == 'human_review':
        hero.append(Div(
            B('Escalated to Human Review: '),
            'All blocking statutory attributes were declined (`attr_unknown/2`): ',
            Code(', '.join(result.get('attrs') or [])),
            '. Under Kleene three-valued logic, declined facts remain unknown rather than defaulting to false.',
            cls='alert alert-err',
        ))
    if status == 'ambiguous':
        hero.append(Div(
            B('Ambiguous Rule Branch Detected: '),
            f"At node ", Code(result.get('node', '')),
            f", multiple sibling guards evaluated to `true`: ",
            Code(', '.join(result.get('candidates') or [])), '.',
            cls='alert alert-err',
        ))
    if status == 'invalid':
        hero.append(Div(
            B('Attribute Domain Validation Failed: '),
            'Supplied values violated `attr_domain/2` for: ',
            Code(', '.join(result.get('attrs') or [])), '.',
            cls='alert alert-err',
        ))
    if status == 'unclassified':
        discover_btn = (
            Div(A('Discover & Crystallize Missing Rule via LLM + Web Search →', href=f'/rules?discover={quote(source_description)}', cls='btn btn-primary btn-sm'), style='margin-top:8px;')
            if source_description else ''
        )
        hero.append(Div(
            B('Unclassified (Outside Active Rules): '),
            f"All sibling guards evaluated to `false` at node ", Code(result.get('node', '')),
            '. Trigger the slow path below to research via LLM + web search and crystallize a declarative Prolog rule into PostgreSQL.',
            discover_btn,
            cls='alert alert-warn',
        ))
    if saved_rule:
        hero.append(Div(
            B('Audit Record Persisted (`status = found`): '),
            Code(saved_rule), ' — ',
            A('Inspect in Rule Store & Audit Trail →', href='/rules#audit-trail'),
            cls='alert alert-ok',
        ))

    # Interactive deterministic clarification form for insufficient_info
    q_panel = ''
    if status == 'insufficient_info':
        qs = result.get('questions') or []
        q_items = []
        for q in qs:
            attr = q['attr']
            doc = q.get('doc') or attr
            domain = q.get('domain') or []
            if domain:
                ctrl = Select(
                    Option('-- Select answer --', value=''),
                    *[Option(v, value=v) for v in domain],
                    Option('Decline / Unknown (record attr_unknown/2)', value='__decline__'),
                    name=f'q_{attr}',
                )
            else:
                ctrl = Input(
                    type='text', name=f'q_{attr}',
                    placeholder='Enter value (or type __decline__ to decline)',
                )
            q_items.append(Div(
                Label(f"{doc} ", Code(attr), cls='field'),
                ctrl,
                style='margin-bottom:10px;',
            ))
        q_panel = Div(
            H3('Deterministic Clarification Required (Zero Additional LLM Calls)'),
            P(
                'Trealla Prolog isolated the exact blocking unknown attribute(s) from `eval_cond/3` '
                'and emitted `attr_doc/2` + `attr_domain/2` directly. Answer below or choose "Decline" '
                'to test `attr_unknown/2` escalation.',
                cls='muted',
            ),
            Form(
                *q_items,
                Button('Submit Answers to Trealla Prolog (0 LLM calls)', type='submit', cls='btn btn-primary'),
                action=answer_action, method='post',
            ),
            cls='qbox',
        )

    # Proof path table
    steps = result.get('steps') or []
    path_block = ''
    if steps:
        path_block = Div(
            H3('Statutory Proof Path (`node/4`)'),
            Table(
                Thead(Tr(Th('Node ID'), Th('Level'), Th('Official Tariff Description'))),
                Tbody(*[
                    Tr(Td(Code(s['id'])), Td(s['level']), Td(s['description']))
                    for s in steps
                ]),
                cls='tbl',
            ),
            style='margin-top:12px;',
        )

    # Facts & hints panel
    prolog_facts = hs._facts(attrs, declined).strip() or '% (no attributes supplied)'
    meta = Div(
        Span(f'LLM calls: {llm_calls}'),
        Span(f'Trealla Prolog runs: {prolog_calls}'),
        Span(f'Last run: {elapsed_ms:.1f} ms') if elapsed_ms is not None else '',
        Span(f'Model: {model}') if model else '',
        Span(f"Chapter hints: {', '.join(candidates) if candidates else '(root walk)'}"),
        cls='meta-kv',
    )

    return Div(
        Div(H2('Classification Output ', badge), meta),
        *hero,
        q_panel,
        path_block,
        Div(
            Div(
                H3('Prolog Facts Sent to Trealla (`YANTRA_ATTRS`)'),
                Pre(prolog_facts, cls='codebox'),
            ),
            Div(
                H3('Raw Parsed Engine Payload'),
                Pre(json.dumps(result, indent=2), cls='codebox'),
            ),
            cls='grid-2', style='margin-top:14px;',
        ),
        cls='card',
    )


# ---------------------------------------------------------------------------
# Settings / API Key Routes
# ---------------------------------------------------------------------------

@rt('/settings/open')
def settings_open(request, next_url: str = '/'):
    sid, sess, is_new = _get_session(request)
    sess.show_key_modal = True
    return _redirect(next_url or '/', sid, is_new)


@rt('/settings/skip')
def settings_skip(request, next_url: str = '/'):
    sid, sess, is_new = _get_session(request)
    sess.dismissed_prompt = True
    sess.show_key_modal = False
    return _redirect(next_url or '/', sid, is_new)


@rt('/settings/clear')
def settings_clear(request, next_url: str = '/'):
    sid, sess, is_new = _get_session(request)
    sess.api_key = None
    sess.key_source = None
    sess.dismissed_prompt = True
    sess.show_key_modal = False
    return _redirect(next_url or '/', sid, is_new)


@rt('/settings/save', methods=['post'])
def settings_save(request, api_key: str = '', model_preset: str = 'claude-haiku-4-5',
                  custom_model: str = '', next_url: str = '/'):
    sid, sess, is_new = _get_session(request)
    chosen = custom_model.strip() if model_preset == '__custom__' and custom_model.strip() else model_preset
    if chosen and chosen != '__custom__':
        sess.model = chosen
    if api_key.strip():
        sess.api_key = api_key.strip()
        sess.key_source = 'session'
    sess.dismissed_prompt = True
    sess.show_key_modal = False
    return _redirect(next_url or '/', sid, is_new)


# ---------------------------------------------------------------------------
# Tab 1: End-to-End Classifier (D-full — Sec. 3.6 & 4.7)
# ---------------------------------------------------------------------------

@rt('/')
def tab_dfull(request):
    sid, sess, is_new = _get_session(request)
    st = sess.d_full
    current_desc = (st.get('description') if st else None) or INVOICE_PRESETS[0][1]

    preset_buttons = [
        Button(
            label, type='button', cls='chip',
            onclick=f"document.getElementById('desc-box').value = {json.dumps(text)};",
        )
        for label, text in INVOICE_PRESETS
    ]

    key_notice = ''
    if not sess.api_key:
        key_notice = Div(
            B('No LLM API key configured yet. '),
            'Click ', A('Set LLM API Key', href='/settings/open?next_url=/'),
            ' to run unstructured text extraction (', Code('D-full'), '), or switch to ',
            A('Tab 2: Symbolic & Kleene Lab', href='/symbolic'),
            ' to test the Trealla Prolog + PostgreSQL engine at zero LLM cost.',
            cls='alert alert-warn',
        )

    input_card = Div(
        H2('End-to-End Commercial Invoice Classifier (`D-full` — Sections 3.6 & 4.7)'),
        P(
            'A single lightweight LLM tool call (', Code('state_case'),
            ') extracts typed attributes and candidate chapter hints conditioned on the active PostgreSQL ',
            Code('vocabulary'), ' unit. Trealla Prolog owns 100% of statutory validation, exclusion checking, '
            'follow-up questioning, proof generation, and ', Code("status = 'found'"), ' audit persistence.',
            cls='muted',
        ),
        key_notice,
        Div(Label('Paper Example Presets (click to populate):', cls='field'), Div(*preset_buttons, cls='chips')),
        Form(
            Label('Commercial Shipment Description', cls='field'),
            Textarea(current_desc, id='desc-box', name='description', rows=4),
            Div(
                Button('Classify (LLM Extract + Trealla Prolog)', type='submit', cls='btn btn-primary'),
                A('Reset Session Case', href='/d-full/reset', cls='btn') if st else '',
                cls='row', style='margin-top:10px;',
            ),
            action='/d-full/run', method='post',
        ),
        cls='card',
    )

    out_block = ''
    if st:
        if st.get('error'):
            out_block = Div(B('Extraction / Engine Error: '), st['error'], cls='alert alert-err')
        elif st.get('result'):
            out_block = _render_result_card(
                st['result'],
                attrs=st['attrs'],
                declined=st['declined'],
                candidates=st['candidates'],
                answer_action='/d-full/answer',
                elapsed_ms=st.get('elapsed_ms'),
                llm_calls=st.get('llm_calls', 1),
                prolog_calls=st.get('prolog_calls', 1),
                model=st.get('model'),
                saved_rule=st.get('saved_rule'),
                source_description=st.get('description'),
            )

    return _page_response(_layout('/', sess, input_card, out_block), sid, is_new)


@rt('/d-full/reset')
def dfull_reset(request):
    sid, sess, is_new = _get_session(request)
    sess.d_full = None
    return _redirect('/', sid, is_new)


@rt('/d-full/run', methods=['post'])
async def dfull_run(request, description: str = ''):
    sid, sess, is_new = _get_session(request)
    desc = description.strip()
    if not desc:
        sess.d_full = {'description': '', 'error': 'Please enter a shipment description.'}
        return _redirect('/', sid, is_new)
    if not sess.api_key:
        sess.show_key_modal = True
        sess.d_full = {'description': desc, 'error': 'Please enter an LLM API key to run D-full extraction.'}
        return _redirect('/', sid, is_new)
    t0 = time.perf_counter()
    try:
        res = await hs._classify_description(
            desc, 'ca', None, api_key=sess.api_key, model=sess.model,
        )
        dt = (time.perf_counter() - t0) * 1000
        sess.d_full = {
            'description': desc,
            'attrs': dict(res.get('stated') or {}),
            'candidates': list(res.get('hint') or []) or None,
            'declined': [],
            'llm_calls': 1,
            'prolog_calls': 1,
            'model': res.get('model') or sess.model,
            'saved_rule': res.get('rule'),
            'elapsed_ms': dt,
            'result': res,
            'error': None,
        }
    except Exception as e:
        sess.d_full = {'description': desc, 'error': str(e)}
    return _redirect('/', sid, is_new)


@rt('/d-full/answer', methods=['post'])
async def dfull_answer(request):
    sid, sess, is_new = _get_session(request)
    st = sess.d_full
    if not st or not st.get('result'):
        return _redirect('/', sid, is_new)
    form = await request.form()
    vocab = hs.vocabulary('ca')['domains']
    attrs = dict(st['attrs'])
    declined = list(st['declined'])
    for k, v in form.items():
        if not k.startswith('q_'):
            continue
        attr = k[2:]
        val = str(v).strip()
        if not val:
            continue
        if val == '__decline__':
            if attr not in declined:
                declined.append(attr)
        else:
            attrs[attr] = hs._coerce_attr(attr, val, vocab) if attr in vocab else _parse_val(val)
            if attr in declined:
                declined.remove(attr)
    t0 = time.perf_counter()
    try:
        res = hs.classify(attrs, candidates=st['candidates'], declined=declined or None, jurisdiction='ca')
        dt = (time.perf_counter() - t0) * 1000
        saved = hs.write_classification(
            st['description'], attrs, res, jurisdiction='ca', updated_by=st.get('model') or 'web',
        )
        st['attrs'] = attrs
        st['declined'] = declined
        st['prolog_calls'] = st.get('prolog_calls', 1) + 1
        st['elapsed_ms'] = dt
        st['result'] = res
        st['saved_rule'] = saved or st.get('saved_rule')
        st['error'] = None
    except Exception as e:
        st['error'] = str(e)
    return _redirect('/', sid, is_new)


# ---------------------------------------------------------------------------
# Tab 2: Symbolic & Kleene Lab (D-oracle — Zero LLM Cost)
# ---------------------------------------------------------------------------

@rt('/symbolic')
def tab_symbolic(request):
    sid, sess, is_new = _get_session(request)
    vocab = hs.vocabulary('ca')
    domains, docs = vocab['domains'], vocab['docs']
    st = sess.d_oracle or {
        'attrs': {'species': 'cattle'},
        'candidates': ['01'],
        'declined': [],
        'jurisdiction': 'ca',
        'note': None,
        'result': None,
        'error': None,
    }

    scenario_chips = [
        A(sc['label'], href=f'/symbolic/scenario/{key}', cls='chip')
        for key, sc in ORACLE_SCENARIOS.items()
    ]

    # Build dynamic attribute fields from PostgreSQL vocabulary
    cur_attrs = st.get('attrs') or {}
    cur_declined = set(st.get('declined') or [])
    extra_pairs = []
    for k, v in cur_attrs.items():
        v_str = 'true' if v is True else ('false' if v is False else str(v))
        if k not in domains or v_str not in domains[k]:
            extra_pairs.append(f'{k}={v_str}')

    attr_fields = []
    for key, vals in domains.items():
        selected = ''
        if key in cur_declined:
            selected = '__decline__'
        elif key in cur_attrs:
            v = cur_attrs[key]
            v_str = 'true' if v is True else ('false' if v is False else str(v))
            if v_str in vals:
                selected = v_str
        attr_fields.append(Div(
            Label(Code(key), ' — ', Span(docs.get(key, ''), style='font-weight:400;'), cls='field'),
            Select(
                Option('(unknown / omitted)', value='', selected=(selected == '')),
                *[Option(v, value=v, selected=(selected == v)) for v in vals],
                Option('(declined — attr_unknown/2)', value='__decline__', selected=(selected == '__decline__')),
                name=f'attr_{key}',
            ),
        ))

    symbolic_card = Div(
        H2('Direct Symbolic Classifier (`D-oracle` — Zero LLM Cost · Sections 3.3, 3.4 & 4.1–4.5)'),
        P(
            'Executes Trealla Prolog directly against active PostgreSQL rules with zero LLM calls. '
            'Use the paper scenario presets below or build any custom fact set.',
            cls='muted',
        ),
        Div(Label('Paper Section 4 Scenarios (one-click):', cls='field'), Div(*scenario_chips, cls='chips')),
        Div(B('Scenario note: '), st['note'], cls='alert alert-info') if st.get('note') else '',
        Form(
            Div(*attr_fields, cls='grid-3'),
            Div(
                Div(
                    Label('Candidate Chapter Hints (optional, comma-separated, e.g. 02, 01)', cls='field'),
                    Input(
                        type='text', name='candidates',
                        value=', '.join(st.get('candidates') or []),
                        placeholder='Leave blank for full root walk', cls='mono',
                    ),
                ),
                Div(
                    Label('Custom / Out-of-Domain Overrides (key=value, comma-separated)', cls='field'),
                    Input(
                        type='text', name='extra_attrs',
                        value=', '.join(extra_pairs),
                        placeholder='e.g. species=unicorn or dam_registered=true', cls='mono',
                    ),
                ),
                Div(
                    Label('Jurisdiction', cls='field'),
                    Select(
                        Option('ca (2026 Canadian Customs Tariff slice)', value='ca', selected=(st.get('jurisdiction', 'ca') == 'ca')),
                        Option('test (Ambiguous two-branch fixture)', value='test', selected=(st.get('jurisdiction') == 'test')),
                        name='jurisdiction',
                    ),
                ),
                cls='grid-3', style='margin-top:12px;',
            ),
            Div(
                Button('Run Trealla Prolog Classifier', type='submit', cls='btn btn-primary'),
                A('Clear Facts', href='/symbolic/reset', cls='btn'),
                cls='row', style='margin-top:14px;',
            ),
            action='/symbolic/run', method='post',
        ),
        cls='card',
    )

    out_block = ''
    if st.get('error'):
        out_block = Div(B('Engine Error: '), st['error'], cls='alert alert-err')
    elif st.get('result'):
        out_block = _render_result_card(
            st['result'],
            attrs=st['attrs'],
            declined=st['declined'],
            candidates=st['candidates'],
            answer_action='/symbolic/answer',
            elapsed_ms=st.get('elapsed_ms'),
            llm_calls=0,
            prolog_calls=st.get('prolog_calls', 1),
        )

    # Kleene three-valued condition evaluator
    kl = sess.kleene
    kl_chips = [
        Button(
            label, type='button', cls='chip',
            onclick=(
                f"document.getElementById('kl-attrs').value = {json.dumps(aj)};"
                f"document.getElementById('kl-cond').value = {json.dumps(cond)};"
            ),
        )
        for label, aj, cond in KLEENE_PRESETS
    ]
    kl_res = ''
    if kl.get('error'):
        kl_res = Div(B('Evaluation Error: '), kl['error'], cls='alert alert-err')
    elif kl.get('value') is not None:
        kl_res = Div(
            B('Kleene `eval_cond/3` Result: '), Code(kl['value'], style='font-size:15px; font-weight:700;'),
            cls='alert alert-ok',
        )

    kleene_card = Div(
        H2('Three-Valued (Kleene) Guard Evaluator (`eval_cond/3` — Section 3.3)'),
        P(
            'Test boolean constants, ', Code('eq/2'), ', ', Code('in/2'), ', ', Code('isa/2'),
            ', numeric comparisons (', Code('lt'), ', ', Code('lte'), ', ', Code('gt'), ', ', Code('gte'), ', ', Code('between'),
            '), and Kleene connectives (', Code('not/1'), ', ', Code('all/1'), ', ', Code('any/1'),
            ') directly inside Trealla Prolog.',
            cls='muted',
        ),
        Div(*kl_chips, cls='chips'),
        Form(
            Div(
                Div(
                    Label('Item Attributes (JSON object)', cls='field'),
                    Input(type='text', id='kl-attrs', name='attrs_json', value=kl['attrs_json'], cls='mono'),
                ),
                Div(
                    Label('Prolog Guard Term', cls='field'),
                    Input(type='text', id='kl-cond', name='condition', value=kl['condition'], cls='mono'),
                ),
                cls='grid-2',
            ),
            Button('Evaluate Condition in Trealla', type='submit', cls='btn btn-primary', style='margin-top:10px;'),
            action='/symbolic/eval', method='post',
        ),
        kl_res,
        cls='card',
    )

    return _page_response(_layout('/symbolic', sess, symbolic_card, out_block, kleene_card), sid, is_new)


@rt('/symbolic/reset')
def symbolic_reset(request):
    sid, sess, is_new = _get_session(request)
    sess.d_oracle = None
    return _redirect('/symbolic', sid, is_new)


@rt('/symbolic/scenario/{key}')
def symbolic_scenario(request, key: str):
    sid, sess, is_new = _get_session(request)
    sc = ORACLE_SCENARIOS.get(key)
    if not sc:
        return _redirect('/symbolic', sid, is_new)
    t0 = time.perf_counter()
    try:
        res = hs.classify(
            sc['attrs'],
            candidates=sc['candidates'] or None,
            declined=sc['declined'] or None,
            jurisdiction=sc['jurisdiction'],
        )
        dt = (time.perf_counter() - t0) * 1000
        sess.d_oracle = {
            'attrs': dict(sc['attrs']),
            'candidates': list(sc['candidates']) or None,
            'declined': list(sc['declined']),
            'jurisdiction': sc['jurisdiction'],
            'note': sc['note'],
            'elapsed_ms': dt,
            'prolog_calls': 1,
            'result': res,
            'error': None,
        }
    except Exception as e:
        sess.d_oracle = {
            'attrs': dict(sc['attrs']), 'candidates': list(sc['candidates']) or None,
            'declined': list(sc['declined']), 'jurisdiction': sc['jurisdiction'],
            'note': sc['note'], 'result': None, 'error': str(e),
        }
    return _redirect('/symbolic', sid, is_new)


@rt('/symbolic/run', methods=['post'])
async def symbolic_run(request):
    sid, sess, is_new = _get_session(request)
    form = await request.form()
    vocab = hs.vocabulary('ca')['domains']
    attrs, declined = {}, []
    for k, v in form.items():
        if not k.startswith('attr_'):
            continue
        attr = k[5:]
        val = str(v).strip()
        if not val:
            continue
        if val == '__decline__':
            declined.append(attr)
        else:
            attrs[attr] = hs._coerce_attr(attr, val, vocab)
    extra = str(form.get('extra_attrs') or '').strip()
    if extra:
        for pair in extra.split(','):
            if '=' not in pair:
                continue
            ek, ev = pair.split('=', 1)
            ek, ev = ek.strip(), ev.strip()
            if ek:
                attrs[ek] = _parse_val(ev)
    candidates = _parse_candidates(str(form.get('candidates') or ''))
    jurisdiction = str(form.get('jurisdiction') or 'ca').strip() or 'ca'
    t0 = time.perf_counter()
    try:
        res = hs.classify(attrs, candidates=candidates, declined=declined or None, jurisdiction=jurisdiction)
        dt = (time.perf_counter() - t0) * 1000
        sess.d_oracle = {
            'attrs': attrs, 'candidates': candidates, 'declined': declined,
            'jurisdiction': jurisdiction, 'note': None,
            'elapsed_ms': dt, 'prolog_calls': 1, 'result': res, 'error': None,
        }
    except Exception as e:
        sess.d_oracle = {
            'attrs': attrs, 'candidates': candidates, 'declined': declined,
            'jurisdiction': jurisdiction, 'note': None, 'result': None, 'error': str(e),
        }
    return _redirect('/symbolic', sid, is_new)


@rt('/symbolic/answer', methods=['post'])
async def symbolic_answer(request):
    sid, sess, is_new = _get_session(request)
    st = sess.d_oracle
    if not st:
        return _redirect('/symbolic', sid, is_new)
    form = await request.form()
    vocab = hs.vocabulary('ca')['domains']
    attrs = dict(st['attrs'])
    declined = list(st['declined'])
    for k, v in form.items():
        if not k.startswith('q_'):
            continue
        attr = k[2:]
        val = str(v).strip()
        if not val:
            continue
        if val == '__decline__':
            if attr not in declined:
                declined.append(attr)
        else:
            attrs[attr] = hs._coerce_attr(attr, val, vocab) if attr in vocab else _parse_val(val)
            if attr in declined:
                declined.remove(attr)
    t0 = time.perf_counter()
    try:
        res = hs.classify(
            attrs, candidates=st['candidates'],
            declined=declined or None, jurisdiction=st.get('jurisdiction', 'ca'),
        )
        dt = (time.perf_counter() - t0) * 1000
        st['attrs'] = attrs
        st['declined'] = declined
        st['prolog_calls'] = st.get('prolog_calls', 1) + 1
        st['elapsed_ms'] = dt
        st['result'] = res
        st['error'] = None
    except Exception as e:
        st['error'] = str(e)
    return _redirect('/symbolic', sid, is_new)


@rt('/symbolic/eval', methods=['post'])
def symbolic_eval(request, attrs_json: str = '{}', condition: str = 'true'):
    sid, sess, is_new = _get_session(request)
    sess.kleene = {'attrs_json': attrs_json, 'condition': condition, 'value': None, 'error': None}
    try:
        parsed = json.loads(attrs_json or '{}')
        if not isinstance(parsed, dict):
            raise ValueError('Attributes must be a JSON object.')
        val = hs.eval_condition(parsed, condition.strip())
        sess.kleene['value'] = val
    except Exception as e:
        sess.kleene['error'] = str(e)
    return _redirect('/symbolic', sid, is_new)


# ---------------------------------------------------------------------------
# Tab 3: Rule Store, Live Amendments, Drift & Audit Trail (Sec. 3.1, 3.5, 4.6)
# ---------------------------------------------------------------------------

@rt('/rules')
def tab_rules(request, edit: str = '', discover: str = ''):
    sid, sess, is_new = _get_session(request)
    rows = hs.list_rules_detail('ca')
    law_rows = [r for r in rows if r['status'] in ('active', 'draft')]
    found_rows = [r for r in rows if r['status'] == 'found']

    try:
        loaded_nodes = hs.node_ids('ca')
        drift_missing = hs.drift('ca')
        audit_ok, audit_err = True, None
    except Exception as e:
        loaded_nodes, drift_missing = [], []
        audit_ok, audit_err = False, str(e)

    flash_blocks = []
    if sess.rule_flash:
        flash_blocks.append(Div(sess.rule_flash, cls='alert alert-ok'))
        sess.rule_flash = None
    if sess.rule_error:
        flash_blocks.append(Div(sess.rule_error, cls='alert alert-err'))
        sess.rule_error = None

    # --- LLM Discover & Crystallize Card (Web Search + Internal Knowledge -> Prolog Rule) ---
    disc = sess.discover
    default_disc_text = discover.strip() or (disc.get('prompt') if disc else None) or DISCOVER_PRESETS[0][1]
    disc_chips = [
        Button(
            label, type='button', cls='chip',
            onclick=f"document.getElementById('discover-box').value = {json.dumps(text)};",
        )
        for label, text in DISCOVER_PRESETS
    ]
    disc_key_notice = ''
    if not sess.api_key:
        disc_key_notice = Div(
            B('LLM API key required for rule discovery. '),
            A('Set LLM API Key', href='/settings/open?next_url=/rules'),
            ' to research tariff rules using internal knowledge + live web search and store them into PostgreSQL.',
            cls='alert alert-warn',
        )

    disc_result_block = ''
    if disc:
        if disc.get('error'):
            disc_result_block = Div(B('Discovery Error: '), disc['error'], cls='alert alert-err')
        elif disc.get('data'):
            d = disc['data']
            src_items = [
                Li(A(s['title'], href=s['url'], target='_blank', rel='noopener noreferrer'))
                for s in (d.get('sources') or [])
            ]
            search_badge = (
                Span(f"Web Search ({d['search_queries']} queries) + Internal", cls='badge b-pass')
                if d.get('web_search_used') else Span('Internal Knowledge Only', cls='badge b-draft')
            )
            audit_badge = (
                Span('audit_tree/0 PASS', cls='badge b-pass')
                if d.get('audit_ok') else Span('audit_tree/0 FAIL (rolled back to draft)', cls='badge b-fail')
            )
            ver_block = ''
            if d.get('verification_result'):
                vr = d['verification_result']
                ver_block = Div(
                    B('Immediate Trealla Prolog Test on Newly Stored Rule: '),
                    Span(vr.get('status', ''), cls=f"badge b-{vr.get('status', 'unclassified')}"), ' ',
                    Code(vr.get('code') or ', '.join(vr.get('attrs') or []) or vr.get('node', '')),
                    cls='alert alert-ok' if vr.get('status') == 'classified' else 'alert alert-info',
                )
            activate_btn = (
                Form(
                    Input(type='hidden', name='name', value=d['rule_name']),
                    Button('Promote to Active & Verify in Trealla', type='submit', cls='btn btn-primary btn-sm'),
                    action='/rules/activate', method='post', cls='inline-form',
                )
                if d.get('status') == 'draft' else ''
            )
            disc_result_block = Div(
                Div(
                    H3('Crystallized Rule Stored in PostgreSQL: ', Code(d['rule_name']), ' ',
                       Span(d['status'], cls=f"badge b-{d['status']}"), ' ',
                       Span(f"v{d['version']}", cls='muted')),
                    Div(search_badge, ' ', audit_badge, ' ', Span(f"Model: {d['model']} · {disc.get('elapsed_ms', 0):.0f} ms", cls='muted'), cls='row', style='margin:6px 0 10px;'),
                ),
                Div(B('Web search fallback note: '), 'Provider rejected hosted web search; completed using internal LLM knowledge.', cls='alert alert-warn') if d.get('web_search_fallback') else '',
                Div(B('Trealla Audit Rollback Error: '), d['audit_error'], cls='alert alert-err') if d.get('audit_error') else '',
                P(B('Summary: '), d.get('summary') or '(none)'),
                ver_block,
                Div(
                    activate_btn,
                    A('Open in Prolog Editor', href=f"/rules?edit={d['rule_name']}", cls='btn btn-sm'),
                    cls='row', style='margin:10px 0;',
                ),
                Div(
                    Div(
                        H3('Stored Prolog Rule Unit (`rules.prolog_code`)'),
                        Pre(d['prolog_code'].strip(), cls='codebox'),
                    ),
                    Div(
                        H3('Vocabulary Additions Merged into `vocabulary`'),
                        Pre('\n'.join(d['vocab_applied']) if d.get('vocab_applied') else '% (reused existing vocabulary attributes)', cls='codebox'),
                        H3('Web Sources Cited', style='margin-top:10px;') if src_items else '',
                        Ul(*src_items, style='margin:4px 0; padding-left:18px; font-size:13px;') if src_items else '',
                    ),
                    cls='grid-2',
                ),
                Details(Summary('Full LLM Research Notes'), Pre(d.get('research_text') or '(none)', cls='codebox')),
                style='border-top:1px solid var(--border); padding-top:14px; margin-top:14px;',
            )

    discover_card = Div(
        H2('Discover & Crystallize New Rule via LLM (Web Search + Internal Knowledge → Trealla Prolog)'),
        P(
            'Enter a product description or tariff scenario not yet in the active rule base. The LLM researches '
            'the 2026 Canadian Customs Tariff using ', B('both live web search and internal knowledge'),
            ', crystallizes declarative ', Code('node/4'), ', ', Code('guard/2'), ', ', Code('exclusion/4'),
            ', and ', Code('vocabulary'), ' clauses, and stores them directly into PostgreSQL for Trealla Prolog.',
            cls='muted',
        ),
        disc_key_notice,
        Div(Label('Out-of-Scope Product Presets (click to populate):', cls='field'), Div(*disc_chips, cls='chips')),
        Form(
            Label('Product Description / Tariff Rule to Discover', cls='field'),
            Textarea(default_disc_text, id='discover-box', name='product_description', rows=3),
            Div(
                Label(Input(type='checkbox', name='use_web_search', value='1', checked=True, style='width:auto; margin-right:6px;'), 'Enable Live Web Search + Internal Knowledge', style='display:inline-flex; align-items:center; font-size:13.5px;'),
                Label(Input(type='checkbox', name='auto_activate', value='1', style='width:auto; margin-right:6px;'), 'Auto-activate after `audit_tree/0` verification (auto-rolls back to `draft` on error)', style='display:inline-flex; align-items:center; font-size:13.5px;'),
                cls='row', style='margin:10px 0;',
            ),
            Div(
                Button('Discover & Store Prolog Rule in PostgreSQL', type='submit', cls='btn btn-primary'),
                A('Clear Result', href='/rules/discover-clear', cls='btn') if disc else '',
                cls='row',
            ),
            action='/rules/discover', method='post',
        ),
        disc_result_block,
        cls='card',
    )

    experiments_card = Div(
        H2('Live Statutory Amendments, Draft Isolation & Drift Detection (Section 4.6)'),
        P(
            'Every Trealla Prolog invocation loads ', Code("status = 'active'"),
            ' rows fresh from PostgreSQL and executes ', Code('audit_tree/0'),
            '. Try the Section 4.6 experiments below and observe immediate effect with zero server restart:',
            cls='muted',
        ),
        Div(
            Form(Button('1. Amend chapter_01 (+ dam_registered)', type='submit', cls='btn btn-warn'), action='/rules/demo-amend', method='post', cls='inline-form'),
            Form(Button('2. Promote chapter_99 (draft -> active)', type='submit', cls='btn btn-warn'), action='/rules/demo-promote', method='post', cls='inline-form'),
            Form(Button('Reset / Re-seed Testbed (seed())', type='submit', cls='btn btn-primary'), action='/rules/seed', method='post', cls='inline-form'),
            cls='row', style='margin:10px 0 12px;',
        ),
        Div(
            Div(
                B('Structural Audit (`audit_tree/0`): '),
                Span('PASS', cls='badge b-pass') if audit_ok else Span(f'FAIL: {audit_err}', cls='badge b-fail'),
            ),
            Div(
                B('Vocabulary Drift (`drift/1`): '),
                Span('None (0 undeclared attributes)', cls='badge b-pass')
                if not drift_missing else Span('Undeclared: ' + ', '.join(drift_missing), cls='badge b-fail'),
            ),
            Div(
                B('Loaded Active Node IDs: '),
                Code(', '.join(loaded_nodes) if loaded_nodes else '(none)'),
            ),
            cls='meta-kv',
        ),
        cls='card',
    )

    # Rule editor drawer if ?edit=<name>
    edit_card = ''
    edit_name = edit.strip()
    if edit_name:
        try:
            src = hs.rule_text(edit_name, 'ca')
            cur_meta = next((r for r in rows if r['name'] == edit_name), {'status': 'active', 'version': 1})
            edit_card = Div(
                H2(f'Editing Rule Unit: {edit_name} (v{cur_meta["version"]})'),
                Form(
                    Input(type='hidden', name='name', value=edit_name),
                    Div(
                        Div(
                            Label('Status', cls='field'),
                            Select(
                                Option('active', value='active', selected=(cur_meta['status'] == 'active')),
                                Option('draft', value='draft', selected=(cur_meta['status'] == 'draft')),
                                name='status',
                            ),
                        ),
                        Div(
                            Label('Updated By (provenance)', cls='field'),
                            Input(type='text', name='updated_by', value='evaluator'),
                        ),
                        cls='grid-2',
                    ),
                    Div(
                        Label('Prolog Clauses (`node/4`, `guard/2`, `exclusion/4`, `attr_domain/2`, ...)', cls='field'),
                        Textarea(src, name='prolog_code', rows=14, cls='mono'),
                        style='margin-top:10px;',
                    ),
                    Div(
                        Button('Save & Bump Version (upsert_rule)', type='submit', cls='btn btn-primary'),
                        A('Cancel', href='/rules', cls='btn'),
                        cls='row', style='margin-top:10px;',
                    ),
                    action='/rules/save', method='post',
                ),
                cls='card',
            )
        except KeyError:
            pass

    law_table = Div(
        H2('PostgreSQL Declarative Rule Units (`jurisdiction = ca`)'),
        Table(
            Thead(Tr(Th('Rule Unit'), Th('Status'), Th('Version'), Th('Updated By'), Th('Updated At (UTC)'), Th('Action'))),
            Tbody(*[
                Tr(
                    Td(Code(r['name'])),
                    Td(Span(r['status'], cls=f"badge b-{r['status']}")),
                    Td(f"v{r['version']}"),
                    Td(r['updated_by']),
                    Td(r['updated_at']),
                    Td(A('Inspect / Edit', href=f"/rules?edit={r['name']}", cls='btn btn-sm')),
                )
                for r in law_rows
            ]),
            cls='tbl',
        ),
        cls='card',
    )

    # Persisted `found` audit records
    found_items = []
    for r in reversed(found_rows):
        text = hs.rule_text(r['name'], 'ca')
        found_items.append(
            Div(
                Div(
                    Div(
                        Code(r['name']), ' ', Span('found', cls='badge b-found'), ' ',
                        Span(f"v{r['version']} · model/author: {r['updated_by']} · {r['updated_at']}", cls='muted'),
                    ),
                    Form(
                        Input(type='hidden', name='name', value=r['name']),
                        Button('Delete', type='submit', cls='btn btn-danger btn-sm'),
                        action='/rules/delete', method='post', cls='inline-form',
                    ),
                    cls='row', style='justify-content:space-between;',
                ),
                Pre(text.strip(), cls='codebox'),
                style='border-top:1px solid var(--border); padding-top:10px; margin-top:10px;',
            )
        )

    audit_card = Div(
        H2('Persisted Classification Audit Trail (`status = found`)', id='audit-trail'),
        P(
            'Written automatically by ', Code('write_classification'),
            ' whenever an end-to-end classification succeeds. Trealla loads ', Code("status = 'active'"),
            ' rows only, so audit records remain permanently queryable without affecting active statutory law.',
            cls='muted',
        ),
        *(found_items if found_items else [P('No classified cases persisted yet. Run a complete case in Tab 1 (`D-full`) to see its audit record appear here.', cls='muted')]),
        cls='card',
    )

    # Read-only core engine viewer
    pdir = hs.prolog_dir()
    engine_card = Div(
        H2('Core Engine Source Verification (Zero Hardcoded Tariff Rules)'),
        P('Inspect the immutable core Prolog engine and PostgreSQL schema directly:', cls='muted'),
        Details(Summary('prolog/engine.pl — Three-valued Kleene evaluator, walker & protocol emitter'), Pre((pdir / 'engine.pl').read_text(), cls='codebox')),
        Details(Summary('prolog/store.pl — PostgreSQL loader (`library(postgres)`) & `audit_tree/0`'), Pre((pdir / 'store.pl').read_text(), cls='codebox')),
        Details(Summary('prolog/schema.sql — Versioned `rules` table DDL'), Pre((pdir / 'schema.sql').read_text(), cls='codebox')),
        cls='card',
    )

    return _page_response(
        _layout('/rules', sess, *flash_blocks, discover_card, experiments_card, edit_card, law_table, audit_card, engine_card),
        sid, is_new,
    )


@rt('/rules/discover-clear')
def rules_discover_clear(request):
    sid, sess, is_new = _get_session(request)
    sess.discover = None
    return _redirect('/rules', sid, is_new)


@rt('/rules/discover', methods=['post'])
async def rules_discover(request, product_description: str = '', use_web_search: str = '', auto_activate: str = ''):
    sid, sess, is_new = _get_session(request)
    desc = product_description.strip()
    if not desc:
        sess.discover = {'prompt': '', 'error': 'Enter a product description to discover and crystallize.'}
        return _redirect('/rules', sid, is_new)
    if not sess.api_key:
        sess.show_key_modal = True
        sess.discover = {'prompt': desc, 'error': 'Configure an LLM API key to run rule discovery.'}
        return _redirect('/rules', sid, is_new)
    t0 = time.perf_counter()
    try:
        data = await hs._discover_and_crystallize_rule(
            desc,
            jurisdiction='ca',
            use_web_search=bool(use_web_search),
            auto_activate=bool(auto_activate),
            api_key=sess.api_key,
            model=sess.model,
        )
        dt = (time.perf_counter() - t0) * 1000
        sess.discover = {'prompt': desc, 'data': data, 'elapsed_ms': dt, 'error': None}
    except Exception as e:
        sess.discover = {'prompt': desc, 'data': None, 'error': str(e)}
    return _redirect('/rules', sid, is_new)


@rt('/rules/activate', methods=['post'])
def rules_activate(request, name: str = ''):
    sid, sess, is_new = _get_session(request)
    if not name:
        return _redirect('/rules', sid, is_new)
    code = hs.rule_text(name, 'ca')
    try:
        hs.upsert_rule(name, code, jurisdiction='ca', status='active', updated_by='evaluator:activate')
        _ = hs.node_ids('ca')
        dr = hs.drift('ca')
        msg = f"Activated `{name}` (v{hs.rule_version(name, 'ca')}). Trealla `audit_tree/0` passed."
        if dr:
            msg += f" Drift warning: {', '.join(dr)}."
        if sess.discover and sess.discover.get('data') and sess.discover['data'].get('rule_name') == name:
            d = sess.discover['data']
            d['status'] = 'active'
            d['version'] = hs.rule_version(name, 'ca')
            d['audit_ok'] = True
            d['audit_error'] = None
            d['drift'] = dr
            if d.get('sample_attrs'):
                d['verification_result'] = hs.classify(
                    d['sample_attrs'], candidates=d.get('candidate_chapters') or None, jurisdiction='ca',
                )
        sess.rule_flash = msg
    except Exception as e:
        hs.upsert_rule(name, code, jurisdiction='ca', status='draft', updated_by='evaluator:rollback')
        sess.rule_error = f"Activation of `{name}` failed `audit_tree/0` and was rolled back to `draft`: {e}"
    return _redirect('/rules', sid, is_new)


@rt('/rules/save', methods=['post'])
def rules_save(request, name: str = '', status: str = 'active', updated_by: str = 'evaluator', prolog_code: str = ''):
    sid, sess, is_new = _get_session(request)
    try:
        hs.upsert_rule(name, prolog_code.strip() + '\n', jurisdiction='ca', status=status, updated_by=updated_by or 'evaluator')
        ver = hs.rule_version(name, 'ca')
        dr = hs.drift('ca')
        msg = f"Saved `{name}` (status={status}, v{ver}). `audit_tree/0` passed."
        if dr:
            msg += f" Drift detected: {', '.join(dr)}."
        sess.rule_flash = msg
    except Exception as e:
        sess.rule_error = f'Rule saved or rejected with audit error: {e}'
    return _redirect('/rules', sid, is_new)


@rt('/rules/delete', methods=['post'])
def rules_delete(request, name: str = ''):
    sid, sess, is_new = _get_session(request)
    if name:
        hs.delete_rule(name, 'ca')
        sess.rule_flash = f'Deleted audit row `{name}`.'
    return _redirect('/rules', sid, is_new)


@rt('/rules/seed', methods=['post'])
def rules_seed(request):
    sid, sess, is_new = _get_session(request)
    hs.seed()
    sess.rule_flash = 'Restored the clean seeded 2026 Canadian tariff research slice (5 active + 1 draft + test jurisdiction).'
    return _redirect('/rules', sid, is_new)


@rt('/rules/demo-amend', methods=['post'])
def rules_demo_amend(request):
    sid, sess, is_new = _get_session(request)
    try:
        txt = hs.rule_text('chapter_01', 'ca')
        if 'dam_registered' not in txt:
            txt = txt.replace(
                "guard('0102.21.00', all([eq(purpose, breeding), eq(lpa_certified, true)])).",
                "guard('0102.21.00', all([eq(purpose, breeding), eq(lpa_certified, true), eq(dam_registered, true)])).",
            ).replace(
                "guard('0102.29.00', not(all([eq(purpose, breeding), eq(lpa_certified, true)]))).",
                "guard('0102.29.00', not(all([eq(purpose, breeding), eq(lpa_certified, true), eq(dam_registered, true)]))).",
            )
            hs.upsert_rule('chapter_01', txt, jurisdiction='ca', status='active', updated_by='sec46_amendment')
        ver = hs.rule_version('chapter_01', 'ca')
        facts = {'state': 'live', 'species': 'cattle', 'use': 'other', 'purpose': 'breeding', 'lpa_certified': True}
        held = hs.classify(facts)
        dr = hs.drift('ca')
        sess.rule_flash = (
            f"Amended `chapter_01` to v{ver} requiring `eq(dam_registered, true)`. "
            f"Immediate Trealla query on previously classified cattle returned "
            f"`{held['status']}` asking for `{held.get('attrs')}`; `drift()` flagged `{dr}`."
        )
    except Exception as e:
        sess.rule_error = str(e)
    return _redirect('/rules', sid, is_new)


@rt('/rules/demo-promote', methods=['post'])
def rules_demo_promote(request):
    sid, sess, is_new = _get_session(request)
    try:
        hs.upsert_rule('chapter_99', hs.rule_text('chapter_99', 'ca'), jurisdiction='ca', status='active', updated_by='sec46_promote')
        ver = hs.rule_version('chapter_99', 'ca')
        facts = {'state': 'live', 'species': 'cattle', 'use': 'other', 'purpose': 'breeding', 'lpa_certified': True}
        clash = hs.classify(facts)
        sess.rule_flash = (
            f"Promoted `chapter_99` from `draft` to `active` (v{ver}). "
            f"Node `'99'` is now live in Trealla, and classifying live cattle immediately returned "
            f"`{clash['status']}` with candidates `{clash.get('candidates')}`."
        )
    except Exception as e:
        sess.rule_error = str(e)
    return _redirect('/rules', sid, is_new)


# ---------------------------------------------------------------------------
# Tab 4: Automated Paper Verification Suite (Section 4.1–4.7)
# ---------------------------------------------------------------------------

async def _run_verification_suite(api_key: str | None, model: str) -> list[dict]:
    results = []

    def check(title: str, sec: str, fn):
        t0 = time.perf_counter()
        try:
            detail = fn()
            results.append({
                'sec': sec, 'title': title, 'status': 'pass',
                'ms': (time.perf_counter() - t0) * 1000, 'detail': detail,
            })
        except Exception as e:
            results.append({
                'sec': sec, 'title': title, 'status': 'fail',
                'ms': (time.perf_counter() - t0) * 1000, 'detail': str(e),
            })

    hs.seed()
    facts = {'state': 'live', 'species': 'cattle', 'use': 'other', 'purpose': 'breeding', 'lpa_certified': True}

    def t1():
        r1 = hs.classify({'species': 'cattle'}, candidates=['01'])
        assert r1['status'] == 'insufficient_info' and r1['attrs'] == ['state']
        r2 = hs.classify({'species': 'cattle', 'state': 'live'}, candidates=['01'])
        assert r2['status'] == 'insufficient_info' and r2['attrs'] == ['use']
        r3 = hs.classify({'species': 'cattle', 'state': 'live', 'use': 'other'}, candidates=['01'])
        assert r3['status'] == 'insufficient_info' and r3['attrs'] == ['lpa_certified', 'purpose']
        r4 = hs.classify({'species': 'cattle', 'state': 'live', 'use': 'other', 'purpose': 'breeding'}, candidates=['01'])
        assert r4['status'] == 'insufficient_info' and r4['attrs'] == ['lpa_certified']
        r5 = hs.classify(facts, candidates=['01'])
        assert r5['status'] == 'classified' and r5['code'] == '0102.21.00'
        assert r5['path'] == ['I', '01', '01.02', '0102.2', '0102.21.00']
        return '5-step walk verified: state -> use -> [lpa_certified, purpose] -> lpa_certified -> 0102.21.00'

    def t2():
        r = hs.classify({'state': 'live', 'species': 'cattle', 'use': 'other', 'purpose': 'slaughter'}, candidates=['01'])
        assert r['status'] == 'classified' and r['code'] == '0102.29.00'
        return 'purpose=slaughter short-circuited all(...) to false -> 0102.29.00 without asking lpa_certified'

    def t3():
        wrong = hs.classify(facts, candidates=['02'])
        assert wrong['status'] == 'unclassified'
        fall = hs.classify(facts, candidates=['02', '01'])
        assert fall['status'] == 'classified' and fall['code'] == '0102.21.00'
        open_top = hs.classify({'species': 'cattle'})
        assert open_top['status'] == 'insufficient_info'
        assert 'state' in open_top['attrs'] and 'product_type' in open_top['attrs'] and 'cut_type' not in open_top['attrs']
        return 'Wrong hint [02] -> unclassified; [02, 01] -> 0102.21.00; unscoped asks only gateway attrs'

    def t4():
        salmon = hs.classify({'state': 'live', 'species': 'salmon', 'use': 'other'})
        assert salmon['status'] == 'excluded' and salmon['redirect'] == '03' and salmon['note'] == 'Ch. 1 Note 1(a)'
        circus = hs.classify({'state': 'live', 'species': 'elephant', 'use': 'circus'})
        assert circus['status'] == 'classified' and circus['code'] == '9508.10.00' and circus['via_from'] == '01'
        zoo = hs.classify({'state': 'live', 'species': 'elephant', 'use': 'other'})
        assert zoo['status'] == 'unclassified' and zoo['node'] == '01'
        beef = {
            'state': 'dead', 'product_type': 'meat', 'species': 'cattle',
            'temperature': 'fresh_or_chilled', 'cut_type': 'boneless', 'fit_for_human': 'yes',
        }
        assert hs.classify(beef)['code'] == '0201.30.00'
        unfit = hs.classify(dict(beef, fit_for_human='no'))
        assert unfit['status'] == 'excluded' and unfit['redirect'] == '05.11'
        no_fit = dict(beef); del no_fit['fit_for_human']
        held = hs.classify(no_fit)
        assert held['status'] == 'insufficient_info' and held['attrs'] == ['fit_for_human']
        return 'Salmon->03, Circus elephant->9508.10.00 (via Ch.1 Note 1(c)), Zoo->unclassified, Beef->0201.30.00 / 05.11'

    def t5():
        assert hs.classify({'product_type': 'dairy', 'state': 'dead'})['status'] == 'unclassified'
        assert hs.classify({'species': 'unicorn', 'state': 'live', 'use': 'other'})['status'] == 'invalid'
        assert hs.classify({'state': 'live', 'species': 'cattle', 'use': 'other'}, declined=['purpose', 'lpa_certified'])['status'] == 'human_review'
        still = hs.classify({'state': 'live', 'species': 'cattle', 'use': 'other'}, declined=['purpose'])
        assert still['status'] == 'insufficient_info' and still['attrs'] == ['lpa_certified']
        assert hs.eval_condition({'weight_kg': 12}, 'between(weight_kg, 10, 20)') == 'true'
        assert hs.eval_condition({'weight_kg': 12}, 'between(weight_kg, 0, 5)') == 'false'
        assert hs.eval_condition({}, 'between(weight_kg, 10, 20)').replace(' ', '') == 'unknown([weight_kg])'
        amb = hs.classify({}, jurisdiction='test')
        assert amb['status'] == 'ambiguous' and amb['candidates'] == ['A', 'B']
        return 'Dairy->unclassified, unicorn->invalid, declined->human_review, numeric Kleene OK, test->ambiguous([A, B])'

    def t6():
        try:
            before = hs.rule_version('chapter_01')
            amended = hs.rule_text('chapter_01').replace(
                "guard('0102.21.00', all([eq(purpose, breeding), eq(lpa_certified, true)])).",
                "guard('0102.21.00', all([eq(purpose, breeding), eq(lpa_certified, true), eq(dam_registered, true)])).",
            ).replace(
                "guard('0102.29.00', not(all([eq(purpose, breeding), eq(lpa_certified, true)]))).",
                "guard('0102.29.00', not(all([eq(purpose, breeding), eq(lpa_certified, true), eq(dam_registered, true)]))).",
            )
            hs.upsert_rule('chapter_01', amended, updated_by='verify_suite')
            assert hs.rule_version('chapter_01') == before + 1
            held = hs.classify(facts)
            assert held['status'] == 'insufficient_info' and held['attrs'] == ['dam_registered']
            assert hs.drift() == ['dam_registered']
            hs.upsert_rule('chapter_99', hs.rule_text('chapter_99'), status='active', updated_by='verify_suite')
            assert '99' in hs.node_ids()
            clash = hs.classify(facts)
            assert clash['status'] == 'ambiguous' and '99' in clash['candidates']
        finally:
            hs.seed()
        assert hs.classify(facts)['code'] == '0102.21.00' and hs.drift() == []
        return 'Live amendment bumped version, paused cattle on dam_registered, caught by drift(); chapter_99 promotion triggered ambiguity; cleanly restored via seed()'

    check('Incremental interactive questioning (Ch. 1)', 'Sec. 4.1', t1)
    check('Kleene short-circuiting (`purpose=slaughter`)', 'Sec. 4.2', t2)
    check('Candidate-chapter hint verification & fall-through', 'Sec. 4.3', t3)
    check('Legal-note exclusions & redirects (Ch. 1 & Ch. 2)', 'Sec. 4.4', t4)
    check('Out-of-scope, invalid, declined, numeric & ambiguous', 'Sec. 4.5', t5)
    check('Live statutory amendment, drift() & draft isolation', 'Sec. 4.6', t6)

    # Test 7: End-to-end LLM pipeline (D-full)
    if not api_key:
        results.append({
            'sec': 'Sec. 4.7',
            'title': 'End-to-end LLM pipeline (`D-full`) + `found` persistence',
            'status': 'skipped',
            'ms': 0.0,
            'detail': 'Configure an LLM API key in the top bar to execute this end-to-end neural-symbolic test.',
        })
    else:
        t0 = time.perf_counter()
        rule_to_clean = None
        try:
            res = await hs._classify_description(
                '12 head live purebred Angus cattle imported for breeding. '
                'Livestock Pedigree Act registration certificates attached. '
                'These are not travelling circus or menagerie animals.',
                'ca', None, api_key=api_key, model=model,
            )
            rule_to_clean = res.get('rule')
            assert res['status'] == 'classified' and res['code'] == '0102.21.00', res
            assert rule_to_clean and any(r['name'] == rule_to_clean and r['status'] == 'found' for r in hs.list_rules())
            stored = hs.rule_text(rule_to_clean)
            assert 'attr(item, state, live).' in stored
            results.append({
                'sec': 'Sec. 4.7',
                'title': f'End-to-end LLM pipeline (`D-full` via {model}) + `found` persistence',
                'status': 'pass',
                'ms': (time.perf_counter() - t0) * 1000,
                'detail': f"Extracted {res['stated']} -> classified 0102.21.00 and verified persisted `found` row `{rule_to_clean}`.",
            })
        except Exception as e:
            results.append({
                'sec': 'Sec. 4.7',
                'title': f'End-to-end LLM pipeline (`D-full` via {model}) + `found` persistence',
                'status': 'fail',
                'ms': (time.perf_counter() - t0) * 1000,
                'detail': str(e),
            })
        finally:
            if rule_to_clean:
                hs.delete_rule(rule_to_clean)

    return results


@rt('/verify')
def tab_verify(request):
    sid, sess, is_new = _get_session(request)
    suite = sess.suite

    header_card = Div(
        H2('Automated Paper Verification Suite (Section 4.1–4.7)'),
        P(
            'Reproduces the full verification suite from ', Code('yantrabackend/ship/02_hs.ipynb'),
            ' and Section 4 of ', Code('docs/hs_paper02.md'),
            ' live against this container’s Trealla Prolog + PostgreSQL stack.',
            cls='muted',
        ),
        Div(
            Form(
                Button('Run Full Verification Suite', type='submit', cls='btn btn-primary'),
                action='/verify/run', method='post', cls='inline-form',
            ),
            Span(
                f'LLM test (Sec. 4.7) enabled with {sess.model}'
                if sess.api_key else 'Sec. 4.1–4.6 run without API key; configure key to also run Sec. 4.7.',
                cls='muted',
            ),
            cls='row', style='margin-top:10px;',
        ),
        cls='card',
    )

    res_card = ''
    if suite:
        passed = sum(1 for r in suite if r['status'] == 'pass')
        failed = sum(1 for r in suite if r['status'] == 'fail')
        skipped = sum(1 for r in suite if r['status'] == 'skipped')
        total_ms = sum(r['ms'] for r in suite)
        summary_cls = 'alert-ok' if failed == 0 else 'alert-err'
        res_card = Div(
            Div(
                B(f'Suite Summary: {passed} passed · {failed} failed · {skipped} skipped '),
                f'(total runtime: {total_ms:.0f} ms)',
                cls=f'alert {summary_cls}',
            ),
            Table(
                Thead(Tr(Th('Section'), Th('Verification Group'), Th('Status'), Th('Time'), Th('Verified Output'))),
                Tbody(*[
                    Tr(
                        Td(B(r['sec'])),
                        Td(r['title']),
                        Td(Span(r['status'], cls=f"badge b-{r['status']}")),
                        Td(f"{r['ms']:.0f} ms" if r['ms'] else '—'),
                        Td(r['detail']),
                    )
                    for r in suite
                ]),
                cls='tbl',
            ),
            cls='card',
        )

    return _page_response(_layout('/verify', sess, header_card, res_card), sid, is_new)


@rt('/verify/run', methods=['post'])
async def verify_run(request):
    sid, sess, is_new = _get_session(request)
    sess.suite = await _run_verification_suite(sess.api_key, sess.model)
    return _redirect('/verify', sid, is_new)


# ---------------------------------------------------------------------------
# Health & Programmatic JSON API (for evaluator scripts / Docker HEALTHCHECK)
# ---------------------------------------------------------------------------

@rt('/health')
def health():
    stats = _system_stats()
    return JSONResponse(stats, status_code=200 if stats['ok'] else 503)


@rt('/api/classify', methods=['post'])
async def api_classify(request):
    try:
        body = await request.json()
        res = hs.classify(
            body.get('attrs') or {},
            candidates=body.get('candidates'),
            declined=body.get('declined'),
            jurisdiction=body.get('jurisdiction', 'ca'),
        )
        return JSONResponse(res)
    except Exception as e:
        return JSONResponse({'error': str(e)}, status_code=400)


@rt('/api/classify-text', methods=['post'])
async def api_classify_text(request):
    sid, sess, _ = _get_session(request)
    try:
        body = await request.json()
        api_key = request.headers.get('x-api-key') or body.get('api_key') or sess.api_key
        model = body.get('model') or sess.model
        res = await hs._classify_description(
            body.get('description', ''),
            body.get('jurisdiction', 'ca'),
            body.get('declined'),
            api_key=api_key,
            model=model,
        )
        return JSONResponse(res)
    except Exception as e:
        return JSONResponse({'error': str(e)}, status_code=400)


@rt('/api/discover-rule', methods=['post'])
async def api_discover_rule(request):
    sid, sess, _ = _get_session(request)
    try:
        body = await request.json()
        api_key = request.headers.get('x-api-key') or body.get('api_key') or sess.api_key
        model = body.get('model') or sess.model
        res = await hs._discover_and_crystallize_rule(
            body.get('product_description') or body.get('description', ''),
            jurisdiction=body.get('jurisdiction', 'ca'),
            use_web_search=bool(body.get('use_web_search', True)),
            auto_activate=bool(body.get('auto_activate', False)),
            api_key=api_key,
            model=model,
        )
        return JSONResponse(res)
    except Exception as e:
        return JSONResponse({'error': str(e)}, status_code=400)


def main():
    hs.seed_if_empty()
    port = int(os.environ.get('PORT', '5002'))
    uvicorn.run(app, host='0.0.0.0', port=port)


if __name__ == '__main__':
    main()
