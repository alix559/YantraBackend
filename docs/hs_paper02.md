# A Neuro-Symbolic Architecture for Harmonized System (HS) Tariff Classification: Crystallizing LLM Search into Auditable Prolog Rules

## Abstract

Large Language Models (LLMs) equipped with parametric knowledge and live web search are highly capable at researching unfamiliar products and interpreting unstructured commercial text, yet invoking them repeatedly for every shipment is expensive, slow, and non-deterministic—a critical bottleneck in high-stakes customs compliance. Automated Harmonized System (HS) tariff classification is not a one-off text-classification problem; it is a recurring formal legal reasoning problem governed by hierarchical tariff schedules, General Rules of Interpretation (GRIs), and binding section and chapter notes.

This paper investigates a neuro-symbolic **"discover-and-crystallize"** architecture that combines LLM-based discovery with deterministic symbolic execution to achieve two primary operational goals: **cost reduction** and **trackable, auditable classifications**. Using the 2026 Canadian Customs Tariff as a testbed, the system externalizes legal inference into a generic, data-driven **Trealla Prolog** engine operating over three-valued (Kleene) logic, backed by a versioned **PostgreSQL** rule store loaded live via `library(postgres)`. When a product falls outside existing rules, an LLM-based search workflow—combining pretrained knowledge and live web search over official tariff schedules and rulings—discovers the applicable HS code and statutory conditions so they can be crystallized as declarative Prolog rules in PostgreSQL. Once stored and activated, every subsequent classification in that product family executes deterministically in the Prolog engine at near-zero marginal inference cost, with the LLM restricted to lightweight structured attribute extraction (`state_case`) where needed. The symbolic engine validates attributes, evaluates statutory guards, enforces binding legal-note exclusions and redirects, distinguishes *false* conditions from *unknown* facts, emits deterministic follow-up questions, and writes permanent, version-tracked audit records—enabling the system to scale organically across all 99 HS chapters without upfront manual encoding or recurring LLM search costs.

---

## Research Objectives

1. **Discover-and-crystallize division of labour:** Design a hybrid architecture in which LLM knowledge and web search are used to discover HS classifications and encode them as declarative Prolog rules, while a generic symbolic engine handles recurring inference, validation, and question selection deterministically.
2. **Cost reduction through symbolic amortization:** Shift repeated per-shipment LLM and web-search inference costs into one-time rule discovery and crystallization, allowing subsequent shipments of the same product family to be classified by Trealla Prolog at negligible marginal cost.
3. **Trackable, auditable classifications:** Generate machine-checkable proof traces linking each classification decision to the exact tariff hierarchy path (`section` → `chapter` → `heading` → `subheading` → `item`), node descriptions, and legal-note exclusions applied, while recording rule provenance (`version`, `updated_by`, `updated_at`, `status`) and individual classified cases (`status = 'found'`) in PostgreSQL.
4. **Explicit uncertainty representation:** Use three-valued (Kleene) logic to separate *false* statutory conditions from *unknown* attributes—across both node guards and legal-note exclusions—enabling the system to request targeted clarification rather than guessing, and to escalate to human review when required facts cannot be supplied.
5. **Maintainability and organic scalability:** Store tariff hierarchies, guards, exclusions, and vocabularies as status-gated (`draft` / `active`) relational rows so the rule base can grow incrementally across all 99 chapters on demand and adapt immediately when customs legislation changes.

---

## 1. Introduction

Harmonized System (HS) and Harmonized Tariff Schedule (HTS) code classification is a compliance-critical task at the foundation of international trade, governing customs clearance, duty assessment, trade statistics, and regulatory enforcement. Despite its routine appearance in logistics workflows, automated tariff classification is poorly modeled as conventional text classification. As noted in recent industrial work on HS prediction, *"Frequent updates and ambiguous descriptions make accurate classification challenging, and errors can lead to shipment delays and financial losses."* (arXiv:2602.17102v1). Equally important, tariff assignment is a formal legal reasoning problem: *"However, exact HTS classification remains challenging because product descriptions are often short, incomplete, or ambiguous, while correct classification depends on hierarchical tariff structures, legal notes, and jurisdiction-specific rules."* (arXiv:2606.16987v1).

Recent advances in machine learning and Large Language Models (LLMs) have prompted widespread adoption of pattern-recognition approaches for unstructured commercial text. Yet empirical evidence in customs classification reveals clear limits to purely neural methods. In an evaluation of an agentic LLM framework for Canadian 10-digit HTS classification, *"Experimental results show that exact 10-digit classification remains difficult even for advanced LLMs, with performance decreasing from coarse chapter-level prediction to fine-grained tariff and statistical suffix assignment."* (arXiv:2606.16987v1). Consequently, *"These findings demonstrate the need for evidence-grounded, uncertainty-aware, and human-centered classification workflows rather than fully autonomous single-step prediction."* (arXiv:2606.16987v1). Industrial ML deployments reflect a similar operational constraint: *"While generative AI offers flexibility for exploratory tasks, deterministic classification with predictable latency and explainability is prioritized here over generalized models."* (arXiv:2602.17102v1).

This tension reflects a broader architectural question in computational decision-making. As Eicks and Goodenough (2026) observe, *"Rule-based systems treat intelligence as explicit, consistently applied logic."* whereas *"Machine learning locates it in the latent patterns within data, discovered by a variety of learning techniques."* Although LLMs have led many practitioners to assume that symbolic systems are obsolete, *"The rumors of rules' death have been exaggerated, however, in part because acting on patterns can be unexpectedly expensive."* (Eicks & Goodenough, 2026). Rather than defaulting to end-to-end neural models, they argue that *"In the rush toward implementing pattern-recognition systems a fundamental question has been obscured: which approach is economically and functionally rational and feasible for a given task?"* (Eicks & Goodenough, 2026).

In high-stakes statutory compliance, declarative logic programming offers a principled answer to the symbolic half of that question. Unlike procedural code that entangles domain rules with control flow—where *"In traditional programming, one would write different programs for each of these tasks, and the definition of grandparent would not be explicitly encoded in any of these programs."* (*Knowledge is Power*, p. 2)—declarative representation separates knowledge from inference: *"In 'logic programming', the definition would be written just once, and that single definition could be used to accomplish all four tasks."* (*Knowledge is Power*, p. 2). Applied to customs law, encoding tariff hierarchies, statutory guards, and legal-note exclusions as declarative data allows a single generic inference engine to classify products, verify exclusions, detect vocabulary drift, identify missing attributes, and generate auditable proof traces without hand-engineering per-chapter procedural logic.

In this paper, we present a neuro-symbolic HS classification architecture built around a **discover-and-crystallize** paradigm: an LLM-based search workflow—combining its parametric training knowledge with live web search over tariff schedules and customs rulings—discovers HS codes and their legal conditions on demand, and stores the resulting logic as declarative Prolog rules inside a versioned PostgreSQL rule engine. The primary payoff is twofold: **(1) substantial cost reduction**, because expensive LLM reasoning and web-search tokens are spent once to crystallize a rule rather than re-incurred on every commercial invoice line item, and **(2) trackable, auditable classifications**, because every subsequent decision is executed deterministically by **Trealla Prolog** (`engine.pl`, `store.pl`) with machine-checkable proof paths, legal-note citations, rule version histories, and persisted case records. We implement and verify the symbolic rule engine, PostgreSQL lifecycle, and LLM extraction/audit pipeline on a two-chapter research slice of the 2026 Canadian Customs Tariff (live horses and cattle in Chapter 1, fresh or chilled bovine meat in Chapter 2, plus a Chapter 95 redirect target), and define a controlled comparative evaluation protocol measuring accuracy, auditability, uncertainty handling, legal-change adaptability, and amortized cost across streams of shipments.

---

## 2. Background and Related Work

### 2.1 Rules vs. Patterns in High-Stakes Decision-Making

Eicks and Goodenough (2026) (*Balancing Rules and Patterns in Decision-Making*, CodeX Working Papers No. 1) frame computational decision-making along a continuum from explicit, pre-specified rule engines to adaptive pattern-recognition systems, examining the economic and functional criteria that govern hybrid architectures. In statutory domains where errors carry financial, regulatory, or legal liability, delegating binding legal logic solely to latent neural patterns introduces unquantified compliance risk, whereas pure rule systems struggle to parse noisy real-world text.

Recent work on automated HS/HTS classification reflects both halves of this tension:

- **Serverless deep learning for HS prediction (arXiv:2602.17102v1):** *Operationalization of Machine Learning with Serverless Architecture: An Industrial Implementation for Harmonized System Code Prediction* presents a serverless MLOps pipeline using custom text embeddings and deep learning models (with Text CNN reaching 98% accuracy on ground-truth data). Notably, the authors prioritize deterministic classification, predictable latency, auditability, and cost-efficiency over generalized generative AI models, while highlighting frequent tariff updates and ambiguous descriptions as persistent operational challenges.
- **Agentic LLMs for Canadian 10-digit HTS classification (arXiv:2606.16987v1):** *Consensus-based Agentic Large Language Model Framework for Harmonized Tariff Schedule Code Classification* evaluates a multi-agent LLM system (combining semantic retrieval over official tariff documents, evidence-grounded reasoning, element-wise voting, confidence estimation, and human-in-the-loop escalation) on 3,300 expert-labeled Canadian logistics records. Even with retrieval and multi-agent consensus, accuracy degrades sharply from coarse chapter prediction down to 10-digit tariff and statistical suffix assignment, underscoring the need for uncertainty-aware, legally grounded workflows.

### 2.2 Declarative Logic Programming with Prolog

In logic programming, domain knowledge is expressed as declarative relations rather than task-specific procedures. Consider the classic *grandparent* relation, defined simply as the parent of a parent (*Knowledge is Power*, p. 2). In a procedural language, answering four different questions—(1) verifying whether one person is another's grandparent, (2) finding a person's grandparents, (3) finding a person's grandchildren, or (4) enumerating all grandparent–grandchild pairs—typically requires four separate functions, none of which explicitly states the underlying definition. In Prolog, the definition is written once and reused across all four query modes:

```prolog
% Facts
parent(arthur, mary).
parent(mary, alice).
parent(mary, bob).
parent(john, david).
parent(david, carol).

male(arthur).
male(john).
male(bob).
male(david).

% Rules (written once)
grandparent(X, Z) :- parent(X, Y), parent(Y, Z).
grandfather(X, Z) :- male(X), grandparent(X, Z).
```

```prolog
% (1) Check whether arthur is alice's grandfather
?- grandfather(arthur, alice).
% true.

% (2) Find alice's grandfathers
?- grandfather(X, alice).
% X = arthur.

% (3) Find arthur's grandchildren
?- grandfather(arthur, Z).
% Z = alice ;
% Z = bob.

% (4) Compute the full table of grandfathers and grandchildren
?- grandfather(X, Z).
% X = arthur, Z = alice ;
% X = arthur, Z = bob ;
% X = john,   Z = carol.
```

To see how this extends from kinship relations to operational compliance, consider a simplified international logistics problem. Expressing direct routes (`route/4`), port customs-clearance capabilities (`clears_customs/2`), and regulatory mode exclusions (`prohibited/2`) as declarative facts paired with one compliance rule (`valid_shipment/5`) allows a single definition to verify compliance, find alternative modes, list eligible cargo, or enumerate every valid shipment:

```prolog
% Facts: direct routes (Origin, Destination, Mode, TransitDays)
route(shanghai,  vancouver, sea,  14).
route(shanghai,  vancouver, air,   2).
route(rotterdam, montreal,  sea,  10).
route(rotterdam, montreal,  air,   1).
route(vancouver, toronto,   rail,  4).

% Mode restrictions (exclusions)
prohibited(lithium_batteries, air).
prohibited(perishables, sea).

% Port customs clearance capabilities
clears_customs(vancouver, electronics).
clears_customs(vancouver, lithium_batteries).
clears_customs(montreal,  perishables).
clears_customs(montreal,  electronics).

% Rule (written once): a compliant direct shipment
valid_shipment(Cargo, Origin, Dest, Mode, Days) :-
    route(Origin, Dest, Mode, Days),
    clears_customs(Dest, Cargo),
    \+ prohibited(Cargo, Mode).
```

Because `route/4` and `clears_customs/2` ground all variables before `\+ prohibited/2` is checked, the same rule answers all four queries:

```prolog
% (1) Verify compliance: can lithium batteries fly from Shanghai to Vancouver?
?- valid_shipment(lithium_batteries, shanghai, vancouver, air, Days).
% false.

% (2) Select a valid transport mode for lithium batteries
?- valid_shipment(lithium_batteries, shanghai, vancouver, Mode, Days).
% Mode = sea, Days = 14.

% (3) Find all cargo types eligible for air freight from Rotterdam to Montreal
?- valid_shipment(Cargo, rotterdam, montreal, air, Days).
% Cargo = perishables, Days = 1 ;
% Cargo = electronics, Days = 1.

% (4) Generate the full table of compliant shipments
?- valid_shipment(Cargo, Origin, Dest, Mode, Days).
% Cargo = electronics,       Origin = shanghai,  Dest = vancouver, Mode = sea, Days = 14 ;
% Cargo = lithium_batteries, Origin = shanghai,  Dest = vancouver, Mode = sea, Days = 14 ;
% Cargo = electronics,       Origin = shanghai,  Dest = vancouver, Mode = air, Days = 2 ;
% Cargo = electronics,       Origin = rotterdam, Dest = montreal,  Mode = sea, Days = 10 ;
% Cargo = perishables,       Origin = rotterdam, Dest = montreal,  Mode = air, Days = 1 ;
% Cargo = electronics,       Origin = rotterdam, Dest = montreal,  Mode = air, Days = 1.
```

Crucially, this example also highlights a limitation of standard Prolog negation-as-failure (`\+`) that our HS engine explicitly resolves: in standard Prolog, an omitted fact is treated as *false*. In customs compliance, however, an unstated product attribute is *unknown*, not *false*. Our HS engine therefore keeps the declarative data-vs-inference separation shown above, but replaces bare Prolog goals with three-valued (Kleene) guard terms.

### 2.3 Production Precedents in Computational Compliance

Logic programming is already deployed in production for high-stakes regulatory compliance:

#### Symbium: Computational Law for Building and Zoning Compliance
**Symbium** (launched in 2019 out of Stanford University's CodeX Center for Legal Informatics and Stanford AI Lab by Leila Banijamali, Abhijeet Mohapatra, and Michael Genesereth) automates regulatory compliance and instant permitting for residential construction and decarbonization projects (ADUs, solar panels, energy storage, heat pumps, electrical panel upgrades) across municipal and county jurisdictions in California, Colorado, and Maryland. At the core of Symbium's **Complaw®** platform, planning codes, zoning ordinances, building codes, and rebate rules are codified declaratively in **Epilog**, a logic programming language closely related to Prolog (Genesereth, 2022). Finalist for the 2022 ALP Alain Colmerauer Prolog Heritage Prize, Symbium demonstrates three principles directly mirrored in our HS architecture: jurisdiction-specific rules stored as declarative data, deterministic compliance checks in high-stakes workflows, and rapid maintainability under regulatory amendments.

*References:*
- Genesereth, M. (2022). *Symbium – The Computational Law Company*. Complaw Corner, CodeX: The Stanford Center for Legal Informatics. `http://complaw.stanford.edu/blog/symbium.html`
- Symbium Corp. *Our Story* and *Instant Permitting*. `https://symbium.com/about/our-story`

#### Gateless: Logic Programming and Forward-Chaining Rules for Mortgage Underwriting Compliance
**Gateless** (launched in March 2021 in Chicago) automates residential mortgage underwriting and income verification through **VeriClear™** and **Smart Underwrite®**, integrating with Fannie Mae, Freddie Mac, and Equifax. Its compliance engine runs on **Clara Rules**, a forward-chaining rules engine in Clojure (`gateless/clara-rules`), operating in production at scale since 2021 (Glauser & Gomez, Clojure/Conj 2026). Like our HS classifier, Gateless separates unstructured document extraction and LLM assistance from deterministic rule evaluation under financial liability, using declarative rules and automated QA to prevent regressions as GSE guidelines evolve.

*References:*
- Glauser, D., & Gomez, J. (2026). *Applied Logic Programming*. Clojure/Conj 2026. `https://www.youtube.com/watch?v=AlHXC7LYisc`
- Gateless, Inc. *VeriClear™, Smart Underwrite®, and About Us*. `https://gateless.com/`
- Gateless, Inc. *clara-rules* (GitHub repository). `https://github.com/gateless/clara-rules`

### 2.4 Why Tool-Calling LLM Agents Alone Are Insufficient

A natural question is why a tool-enabled LLM agent cannot simply solve HS classification by calling search or database tools. In practice, the distinction depends on **what the tool does** and **who owns the reasoning loop**. When tools merely retrieve tariff text or legal notes while the LLM performs the legal inference, four structural failure modes remain:

1. **Unreliable control flow:** The LLM decides which notes to retrieve, which GRIs to apply, and when to stop; it can silently skip a binding chapter exclusion without any structural mechanism catching the omission.
2. **No formal uncertainty semantics:** Tool calling does not give an LLM three-valued logic. It continues to conflate *false* ("not pure-bred certified") with *unknown* ("no certificate mentioned"), prompting confident guesses instead of isolating the exact missing guard attributes.
3. **Non-determinism and post-hoc explanations:** Even when retrieved passages are accurate, synthesis occurs inside neural weights. Run-to-run consistency is not guaranteed, and generated prose explanations are not machine-checkable proof traces.
4. **Parametric interference under legal change:** Even with amended text in context, LLMs can revert to memorized tariff rules from training data (e.g., prior-year schedules or US HTSUS provisions instead of the 2026 Canadian tariff).
5. **Unbounded recurring inference cost:** Every shipment re-runs multi-step LLM reasoning and web/RAG retrieval from scratch—even when the same product category has already been researched hundreds of times—making pure agentic classification economically unattractive at commercial trade volumes (echoing Eicks & Goodenough, 2026, and arXiv:2602.17102v1).

Conversely, when LLM + web search is used to *populate and update* a deterministic Prolog rule store—while the symbolic engine owns recurring inference and audit logging—expensive neural search is amortized across all future shipments and legal reasoning becomes permanently verifiable.

---

## 3. System Architecture

Our architecture is structured around a **two-path (fast symbolic / slow discovery) lifecycle** implemented over three layers:

- **Fast Path — Deterministic Symbolic Classification (Implemented):** Incoming shipments are evaluated by a generic **Trealla Prolog** engine (`engine.pl`, `store.pl`) over active rule units loaded live from PostgreSQL. When attributes are already structured (e.g., from an ERP or catalog), classification runs at **zero LLM cost**; for unstructured commercial invoice text, a single lightweight extraction call (`state_case` via `claude-haiku-4-5`) extracts typed attributes while Prolog performs 100% of the legal inference, exclusion checking, and proof generation. Every successful classification is recorded as a trackable `found` audit row.
- **Slow Path — LLM + Web-Search Discovery and Rule Crystallization (Target Loop; Storage & Gating Implemented):** When a product falls outside currently encoded rules (`unclassified` or an unencoded legal-note redirect), an LLM-based research agent combines its parametric knowledge with live web search (e.g., over the CBSA Customs Tariff, explanatory notes, and advance rulings) to determine the HS code and statutory conditions, and **crystallizes the resulting logic into declarative Prolog rules** (`node/4`, `guard/2`, `exclusion/4`, `vocabulary`) via `upsert_rule`. Newly synthesized rules enter PostgreSQL as `status = 'draft'`, pass structural validation (`audit_tree/0`, `drift/1`) and optional customs-broker sign-off, and are promoted to `status = 'active'`—after which every future shipment of that product family takes the fast symbolic path.

The implemented codebase realizes the durable runtime and storage foundation across three layers:

1. **Stable Core Engine (`YantraBackend/prolog/engine.pl` and `store.pl`):** Executed on **Trealla Prolog** (`tpl`, v4.1.5). `engine.pl` contains the three-valued condition evaluator, tree walker, exclusion/redirect handler, attribute validator, drift detector, and structured line-protocol emitter. `store.pl` connects to PostgreSQL via Trealla's `library(postgres)` (`pg_connect/2`, `pg_query/4`), loads active rules for a jurisdiction, runs structural tree audits, and executes the requested query. The engine contains zero tariff-specific chapters or rules.
2. **Versioned Declarative Rule Store (`YantraBackend/prolog/schema.sql` + PostgreSQL):** All tariff knowledge—vocabulary, hierarchy nodes, guards, exclusions, and class tables—as well as trackable case audit records (`status = 'found'`) live in a PostgreSQL `rules` table (data cluster in `db/`, port `5433`).
3. **Python Orchestration & Serving Layer (`hs.py`, `kernels.py`, `connection.py`, `conversation.py`):** Manages PostgreSQL bootstrapping and versioned rule upserts (`upsert_rule`), invokes the LLM for structured attribute/hint extraction (`fastllm` / `claude-haiku-4-5`), spawns a fresh Trealla process per classification so newly crystallized or amended rules take effect immediately, persists classified cases as `found` audit rows (`write_classification`), and exposes a FastHTML web interface and JSON REST API backed by a `tariff` Jupyter kernel via `clikernel-mcp`.

### 3.1 PostgreSQL Rule Store and Multi-User Lifecycle

Unlike single-writer embedded stores (e.g., DuckDB), PostgreSQL supports concurrent multi-user rule editing, transactional versioning, and status gating while Trealla Prolog remains 100% of the inference engine (`schema.sql`):

```sql
CREATE TABLE IF NOT EXISTS rules (
    id            SERIAL PRIMARY KEY,
    jurisdiction  TEXT NOT NULL,
    name          TEXT NOT NULL,
    prolog_code   TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'draft',
    version       INT  NOT NULL DEFAULT 1,
    updated_by    TEXT NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (jurisdiction, name)
);

CREATE INDEX IF NOT EXISTS idx_rules_active_jurisdiction
    ON rules (jurisdiction)
    WHERE status = 'active';
```

Rule units follow a strict lifecycle via `status`, directly supporting both safe rule crystallization and full classification auditability:
- **`active`**: Loaded by `store.pl` (`WHERE jurisdiction = $1 AND status = 'active' ORDER BY id`) on every classification call. Editing or promoting a rule's `prolog_code` or `status` via `upsert_rule` automatically increments `version` and records `updated_by` and `updated_at`.
- **`draft`**: Staging state for newly discovered or LLM-synthesized rules (and unapproved edits such as `chapter_99` in our seeded testbed). Draft rules are persisted and versioned in PostgreSQL but excluded from live inference until verified by `audit_tree/0` and `drift/1` and promoted to `active`.
- **`found`**: Written automatically by `write_classification` whenever `classify_description` returns `status = 'classified'`. Each `found` row stores the original commercial description, assigned HS code, full proof path, legal-note citation, extracted `attr(item, K, V)` facts, and the model identifier (`updated_by`) as a permanent, queryable audit trail—without ever being loaded by Trealla as active statutory law.

### 3.2 Declarative Tariff Data Model (Research Slice)

The seeded Canadian (`jurisdiction = 'ca'`) testbed comprises five active units plus one draft unit (`hs.py`):

| Rule Unit | Status | Contents |
|---|---|---|
| `vocabulary` | `active` | 9 `attr_domain/2` and `attr_doc/2` declarations (`state`, `species`, `product_type`, `purpose`, `lpa_certified`, `use`, `cut_type`, `temperature`, `fit_for_human`) and `class_member/2` tables (`bovine`, `equine`, `aquatic`) |
| `section_I` | `active` | Section `'I'` (*Live animals; animal products*) with `guard('I', true)` |
| `chapter_01` | `active` | Chapter `'01'` (*Live animals*), headings `'01.01'` (horses) and `'01.02'` (bovine → `'0102.2'` cattle → `'0102.21.00'` pure-bred / `'0102.29.00'` other), plus exclusions for Ch. 1 Note 1(a) (aquatic → `'03'`) and Ch. 1 Note 1(c) (circus → `'95.08'`) |
| `chapter_02` | `active` | Chapter `'02'` (*Meat and edible meat offal*), heading `'02.01'` (fresh/chilled bovine meat), items `'0201.10.00'` (carcass), `'0201.20.00'` (bone-in), `'0201.30.00'` (boneless), plus exclusion for meat unfit for human consumption → `'05.11'` |
| `redirect_95` | `active` | Landing pad for Ch. 1 Note 1(c): Section `'XX'` (`guard('XX', false)` so the main walk never enters it directly) → `'95'` → `'95.08'` → `'9508.10.00'` (*Travelling circuses and travelling menageries*) |
| `chapter_99` | `draft` | Reserved draft chapter under Section `'I'` with `guard('99', true)` (verifies draft isolation and ambiguity detection when activated) |

An excerpt of the actual `chapter_01` and `chapter_02` declarative data illustrates how guards stay positive and mutually exclusive:

```prolog
% Chapter 1 slice (cattle and horses)
node('01',         'I',      chapter,    'Live animals').
node('01.01',      '01',     heading,    'Live horses, asses, mules and hinnies').
node('0101.21.00', '01.01',  item,       'Pure-bred breeding horses').
node('0101.29.00', '01.01',  item,       'Other horses').
node('01.02',      '01',     heading,    'Live bovine animals').
node('0102.2',     '01.02',  subheading, 'Cattle').
node('0102.21.00', '0102.2', item,       'Pure-bred breeding animals').
node('0102.29.00', '0102.2', item,       'Other').

guard('01',         eq(state, live)).
guard('01.01',      eq(species, horse)).
guard('0101.21.00', all([eq(purpose, breeding), eq(lpa_certified, true)])).
guard('0101.29.00', not(all([eq(purpose, breeding), eq(lpa_certified, true)]))).
guard('01.02',      isa(species, bovine)).
guard('0102.2',     eq(species, cattle)).
guard('0102.21.00', all([eq(purpose, breeding), eq(lpa_certified, true)])).
guard('0102.29.00', not(all([eq(purpose, breeding), eq(lpa_certified, true)]))).

exclusion('01', isa(species, aquatic), '03',    'Ch. 1 Note 1(a)').
exclusion('01', eq(use, circus),       '95.08', 'Ch. 1 Note 1(c)').

% Chapter 2 positive guard (prevents non-live non-meat items like dairy from entering Ch. 2)
guard('02',   all([not(eq(state, live)), in(product_type, [meat, offal])])).
guard('02.01', all([eq(product_type, meat), isa(species, bovine), eq(temperature, fresh_or_chilled)])).
exclusion('02', eq(fit_for_human, no), '05.11', 'Ch. 2 unfit for human consumption').
```

### 3.3 Three-Valued (Kleene) Condition Evaluator

Rather than executing guards as raw Prolog goals (which collapse missing facts into `false`), guards and exclusions are plain Prolog *terms* interpreted by `eval_cond/3` (`engine.pl`) to return `true`, `false`, or `unknown(Attrs)`. The engine supports boolean constants, symbolic equality/membership/class lookups, full numeric comparisons, and Kleene boolean connectives:

```prolog
eval_cond(Item, Cond, R) :-
    eval_cond_(Item, Cond, R0),
    !,
    R = R0.
eval_cond(_, Cond, _) :-
    throw(error(unknown_condition(Cond), eval_cond/3)).

eval_cond_(_, true, true).
eval_cond_(_, false, false).
eval_cond_(Item, eq(K, V), R)           :- leaf(Item, K, X, X == V, R).
eval_cond_(Item, in(K, Vs), R)          :- leaf(Item, K, X, memberchk(X, Vs), R).
eval_cond_(Item, isa(K, C), R)          :- leaf(Item, K, X, class_member(C, X), R).
eval_cond_(Item, lt(K, N), R)           :- leaf(Item, K, X, X < N, R).
eval_cond_(Item, lte(K, N), R)          :- leaf(Item, K, X, X =< N, R).
eval_cond_(Item, gt(K, N), R)           :- leaf(Item, K, X, X > N, R).
eval_cond_(Item, gte(K, N), R)          :- leaf(Item, K, X, X >= N, R).
eval_cond_(Item, between(K, Lo, Hi), R) :- leaf(Item, K, X, (X >= Lo, X =< Hi), R).
eval_cond_(Item, not(C), R)             :- eval_cond(Item, C, R0), k_not(R0, R).
eval_cond_(Item, all(Cs), R)            :- maplist(eval_cond(Item), Cs, Rs), k_and(Rs, R).
eval_cond_(Item, any(Cs), R)            :- maplist(eval_cond(Item), Cs, Rs), k_or(Rs, R).

leaf(Item, K, X, Test, R) :-
    (   attr(Item, K, X)
    ->  ( call(Test) -> R = true ; R = false )
    ;   R = unknown([K])
    ).

k_not(true, false).
k_not(false, true).
k_not(unknown(A), unknown(A)).

k_and(Rs, false) :- memberchk(false, Rs), !.
k_and(Rs, R) :- unknown_attrs(Rs, As), ( As == [] -> R = true  ; R = unknown(As) ).

k_or(Rs, true)   :- memberchk(true, Rs), !.
k_or(Rs, R)  :- unknown_attrs(Rs, As), ( As == [] -> R = false ; R = unknown(As) ).
```

This single mechanism delivers four important properties for free:
1. **Automatic missing-attribute discovery:** The engine extracts blocking attributes directly from `unknown(Attrs)` without hand-maintained per-chapter missing-attribute lists.
2. **Short-circuit irrelevance suppression:** Under Kleene `k_and`, a single `false` conjunct makes `all/1` immediately `false` even when other attributes are unknown. Thus a slaughter cow (`purpose = slaughter`) evaluates `all([eq(purpose, breeding), eq(lpa_certified, true)])` to `false` and `not(...)` to `true`, classifying into `0102.29.00` without ever asking about `lpa_certified`.
3. **Symmetric "Other" protection:** When `purpose = breeding` and `lpa_certified` is omitted, both `0102.21.00` and its negation `0102.29.00` evaluate to `unknown([lpa_certified])`, preventing the engine from silently falling into "Other."
4. **Refused-answer handling (`attr_unknown/2`):** When a user declines to answer an attribute, `attr_unknown(Item, K)` suppresses re-asking without turning the condition `false`. `finish_unknown/5` filters out declined attributes; if none remain askable, it escalates to `human_review(Node, As, Path)`.

### 3.4 Tree Walker, Exclusions, Redirects, and Chapter Scoping

At every node, `walk/5` (`engine.pl`) enforces three invariants in strict order:

1. **Cycle guard:** If `Node` is already in `Seen`, return `excluded(Node, Node, 'redirect loop')`.
2. **Legal-note exclusions first (`exclusion_result/5`):** Evaluate every `exclusion(Node, Cond, Redirect, Note)` attached to `Node`:
   - If any exclusion is **`true`**, invoke `land/6`:
     - If `Redirect` is not encoded in the active tree (e.g., `'03'` for live salmon or `'05.11'` for unfit meat), return `excluded(From, Redirect, Note)`.
     - If `Redirect` *is* encoded (e.g., `'95.08'` in `REDIRECT_95`), evaluate `guard(Redirect, G)` and restart `walk/5` at `Redirect`, wrapping the downstream result in `via(From, Note, Redirect, Inner)` so the proof trace preserves both the originating exclusion note and the final tariff code (`9508.10.00`).
   - If none is `true` and any is **`unknown(As)`**, stop and call `finish_unknown/5` before evaluating children—ensuring an unverified exclusion is never silently treated as `false`.
3. **Child-guard branching (`walk_children/5`):** Evaluate all child guards of `Node`:
   - **Exactly one `true`** → descend into that child (or terminate with `classified(Child, Path)` at a leaf).
   - **More than one `true`** → return `ambiguous(Node, Candidates, Path)`.
   - **None `true`, some `unknown`** → call `finish_unknown/5` (`insufficient_info` or `human_review`).
   - **All `false`** → return `unclassified(Node, Path)`.

#### Focusing the Search Across 99 Chapters (`classify_candidates/3`)

With two chapters, walking from `root` is cheap. Across 21 sections and 99 chapters, checking every top-level guard would collect dozens of unrelated unknown gateway attributes. To scale without giving the LLM decision authority, `classify_candidates/3` implements a three-step **propose → verify → fall-through** mechanism:

1. **LLM proposes:** From the product description, the LLM returns a ranked list of candidate chapters (e.g., `['02', '01']`). This list is strictly a search hint.
2. **Prolog verifies the ancestor chain (`scoped/3`, `chain_to/2`, `walk_chain/5`):** For each candidate chapter, the engine reconstructs the path from `root` down to that chapter (e.g., `['I', '01']`), checking every ancestor guard and exclusion along the way, and then walks only that subtree. A wrong chapter hint whose guard evaluates to `false` simply fails and is skipped; an `unknown` guard stops and asks for the gateway attribute.
3. **Fall through:** If a candidate fails or yields `unclassified`, the engine tries the next candidate; if none remain, it returns `unclassified(root, [])`.

```prolog
classify_candidates(_, [], unclassified(root, [])) :- !.
classify_candidates(Item, [Ch|Rest], Result) :-
    (   scoped(Item, Ch, Result0)
    ->  (   Result0 = unclassified(_, _)
        ->  classify_candidates(Item, Rest, Result)
        ;   Result = Result0
        )
    ;   classify_candidates(Item, Rest, Result)
    ).
```

### 3.5 Load-Time Auditing, Attribute Validation, and Drift Detection

Every Trealla invocation executes two built-in integrity checks before classifying:

- **Structural tree audit (`audit_tree/0` in `store.pl`):** Verifies `unique_nodes`, `unique_guards`, `parents_exist`, and `guards_cover_nodes` (1-to-1 correspondence between `node/4` and `guard/2`). Any malformed rule row in PostgreSQL immediately raises a structured error rather than producing silent wrong classifications.
- **Attribute validation (`invalid_attrs/2` in `engine.pl`):** Checks every supplied `attr(item, K, V)` against `attr_domain(K, Domain)` (supporting both enumerated lists and `number`). Invalid values short-circuit before tree walking and return `status = 'invalid'` together with the offending attribute metadata.
- **Vocabulary drift (`drift/1` in `engine.pl`):** Available as a dedicated side query (`YANTRA_DRIFT=1`), `drift/1` recursively inspects all terms in active `guard/2` and `exclusion/4` predicates via `cond_attr/2` and reports any attribute name missing from `attr_domain/2`.

### 3.6 End-to-End Application Pipeline and Decision Loop

The full runtime loop across Python (`hs.py`, `conversation.py`), `clikernel-mcp` (`connection.py`, `kernels.py`), and Trealla Prolog (`engine.pl`, `store.pl`) operates as follows:

- **Prolog decides:** It validates facts, verifies candidate chapters, applies exclusions and redirects, detects missing information, escalates refused attributes, and assigns codes.
- **The LLM only extracts:** In `_facts_from_llm` (`hs.py`), a single structured tool call (`state_case(candidates, attrs)`) is issued via `fastllm.acomplete` (defaulting to `claude-haiku-4-5`, configurable via `YANTRA_MODEL`), conditioned on the active `vocabulary` unit read from PostgreSQL. The LLM returns both ranked chapter hints and only the attributes explicitly stated in the description. Unknown keys outside `attr_domain` are discarded, chapter tokens are normalized (`_chapters`), and enum values are case-folded (`_coerce_attr`).
- **Fresh symbolic execution:** `classify()` writes `attr(item, K, V)` and `attr_unknown(item, K)` facts to a temporary `.pl` file and spawns `tpl -q -f engine.pl store.pl` with environment variables (`YANTRA_PG`, `YANTRA_JURISDICTION`, `YANTRA_ATTRS`, `YANTRA_CANDIDATES`). Trealla loads the active PostgreSQL rows, audits the tree, runs `invalid_attrs/2` then `classify_candidates/3` (or `classify/2`), and emits a line-oriented protocol (`status`, `code`, `path`, `step`, `attrs`, `question`, `redirect`, `note`, `via_from`, `via_redirect`, `via_note`).
- **Deterministic question rendering:** Rather than making a second LLM call to phrase questions, `engine.pl` emits the declarative `attr_doc/2` prompt and allowed `attr_domain/2` values for each missing attribute, which `conversation.py` formats directly for the user.
- **Audit persistence:** When `status == 'classified'`, `write_classification` saves the case facts and proof summary to PostgreSQL as a `status = 'found'` row.
- **Web and API serving:** `conversation.py` exposes a FastHTML web UI (`/`, `/load`, `/say`) and JSON endpoints (`POST /api/conversations`, `POST /api/conversations/{cid}/messages`, `GET /api/conversations/{cid}/prolog`) that execute `classify_text(message)` inside a `tariff` Jupyter kernel managed via `clikernel-mcp`.

| Engine Status | Trigger | Output Payload |
|---|---|---|
| `classified` | Exactly one true path reaches a leaf (optionally after `via` redirect) | `code`, `path`, `steps` (`id`, `level`, `description`), optional `via_from`/`via_redirect`/`via_note` |
| `insufficient_info` | Guard or exclusion is `unknown(As)` with at least one un-declined attribute | `node`, `attrs`, `path`, `steps`, `questions` (`attr`, `doc`, `domain`) |
| `human_review` | Blocking attributes are all recorded in `attr_unknown/2` (declined) | `node`, `attrs`, `path`, `steps` |
| `excluded` | True exclusion redirects to an unencoded node (or guard false / redirect loop) | `node`, `redirect`, `note` |
| `ambiguous` | Two or more sibling guards evaluate to `true` | `node`, `candidates`, `path`, `steps` |
| `unclassified` | All sibling guards evaluate to `false` (and no remaining candidate chapters) | `node`, `path`, `steps` |
| `invalid` | One or more `attr/3` values violate `attr_domain/2` | `attrs`, `questions` |

---

## 4. Verification of Implemented System

The verification suite in `YantraBackend/yantrabackend/ship/02_hs.ipynb` validates every core capability against the live Trealla + PostgreSQL stack:

1. **Incremental interactive questioning (focused on Chapter 1):** Starting from `{'species': 'cattle'}` with `candidates=['01']`, successive calls isolate exactly one blocking layer at a time:
   - Step 1 → `insufficient_info(['state'])` (gateway guard on `'01'`)
   - Step 2 (after `state='live'`) → `insufficient_info(['use'])` (Ch. 1 Note 1(c) exclusion checked before children)
   - Step 3 (after `use='other'`) → `insufficient_info(['lpa_certified', 'purpose'])` (leaf guards under `'0102.2'`)
   - Step 4 (after `purpose='breeding'`) → `insufficient_info(['lpa_certified'])` (cannot fall into `"Other"` without certification status)
   - Step 5 (after `lpa_certified=True`) → `classified('0102.21.00', ['I', '01', '01.02', '0102.2', '0102.21.00'])` with full node descriptions.
2. **Kleene short-circuiting:** Supplying `purpose='slaughter'` (with `state='live'`, `species='cattle'`, `use='other'`) classifies immediately to `0102.29.00` without ever asking for `lpa_certified`.
3. **Candidate-chapter hint verification & fall-through:** Passing an incorrect hint `candidates=['02']` for live cattle returns `unclassified`; passing `candidates=['02', '01']` skips `'02'` (false guard) and classifies under `'01'` (`0102.21.00`). Without hints, `{'species': 'cattle'}` asks for both `state` and `product_type` (gateway attributes of Ch. 1 and Ch. 2) while never asking for downstream `cut_type`.
4. **Legal-note exclusions and redirects:**
   - Live salmon → `excluded` to `'03'` citing `'Ch. 1 Note 1(a)'`.
   - Live circus elephant → redirected from `'01'` into encoded `REDIRECT_95` and classified as `9508.10.00` with `via_from='01'` and `via_note='Ch. 1 Note 1(c)'`.
   - Live non-circus elephant (`use='other'`) → `unclassified` at node `'01'` (not encoded under headings `01.01`/`01.02`).
   - Fresh/chilled boneless bovine meat (`fit_for_human='yes'`) → `0201.30.00`; `fit_for_human='no'` → `excluded` to `'05.11'`; omitted `fit_for_human` → `insufficient_info(['fit_for_human'])`.
5. **Out-of-scope, invalid, declined, numeric, and ambiguous cases:**
   - Dairy (`product_type='dairy'`, `state='dead'`) → `unclassified` (never asked about `cut_type`).
   - `species='unicorn'` → `invalid`.
   - Declining `['purpose', 'lpa_certified']` → `human_review`; declining only `['purpose']` → `insufficient_info(['lpa_certified'])`.
   - Numeric primitives (`lt`, `lte`, `gt`, `gte`, `between`) evaluate accurately to `true`, `false`, and `unknown([weight_kg])`.
   - Separate `jurisdiction='test'` with two always-true chapters returns `ambiguous(['A', 'B'])`.
6. **Live statutory amendment & draft isolation (Objective 5):** Amending `chapter_01` in PostgreSQL to add `eq(dam_registered, true)` to `0102.21.00` (and its negation to `0102.29.00`) increments `version`, causes the very next Trealla query on previously classified cattle to pause with `insufficient_info(['dam_registered'])`, and causes `drift()` to immediately flag `['dam_registered']`. Promoting `chapter_99` from `draft` to `active` immediately triggers `ambiguous(['01', '99'])`, confirming both live reload and draft isolation.
7. **End-to-end LLM pipeline (`D-full`):** Passing the unstructured commercial invoice line *"12 head live purebred Angus cattle imported for breeding. Livestock Pedigree Act registration certificates attached. These are not travelling circus or menagerie animals."* to `classify_description()` extracts the typed facts via `claude-haiku-4-5`, returns `classified` with code `0102.21.00`, and persists a `case_*` row with `status = 'found'` without affecting subsequent classifications.

---

## 5. Scalability and Economics: Demand-Driven Rule Crystallization Across 99 Chapters

The 2026 Canadian Customs Tariff contains **21 sections, 98 active chapters** (Chapter 77 is reserved), approximately **1,220 headings**, **5,600 subheadings**, and **8,000–10,000 8-digit tariff items**, plus hundreds of binding Section, Chapter, Subheading, and Supplementary Canadian Notes.

If an organization attempted to hand-encode the entire schedule upfront before handling real shipments, the engineering bottleneck would be severe: while parsing CBSA's machine-readable tariff tables into `node/4` facts takes only **1–2 days**, manually authoring verified guards (`guard/2`), exclusions (`exclusion/4`), and a canonical attribute vocabulary across all 98 chapters would require roughly **600–1,000+ hours** (6–12 person-months), or **3–6 months** even with batch LLM drafting plus customs-reviewer QA—concentrated in dense chapters such as **Chemicals/Plastics (Ch. 28–39)**, **Textiles (Ch. 50–63)**, **Machinery/Electronics (Ch. 84–90)**, and **Canadian Special Provisions (Ch. 98–99)**.

### Avoiding the Upfront Bottleneck via On-Demand Crystallization

Our architecture resolves this scalability–cost dilemma by **lazily compiling rules driven by actual trade volume**:

1. **Cold start via LLM + web search:** When an importer or logistics platform encounters a product whose tariff subtree is not yet encoded (`unclassified` or an unencoded redirect), the slow path invokes an LLM with parametric knowledge and live web search over official tariff schedules and CBSA/CBP rulings to resolve the classification and propose declarative Prolog rules (`node/4`, `guard/2`, `exclusion/4`, and vocabulary additions) into PostgreSQL under `status = 'draft'`.
2. **Automated gating and activation:** Before a synthesized rule enters production, `store.pl`'s `audit_tree/0` and `drift/1` verify structural integrity (unique IDs, valid parent links, complete guard coverage, no undeclared attributes), and a human reviewer or automated test suite approves promotion from `draft` to `active`.
3. **Compounding cost reduction (Pareto trade economics):** Commercial importers and freight forwarders do not ship uniformly across all 10,000 tariff items—real shipment streams are heavily skewed toward recurring SKUs and product families. Each time an LLM+web-search discovery is crystallized into an active Prolog rule, **every future shipment matching that rule bypasses web search and multi-step LLM reasoning entirely**. Over a stream of $N$ shipments covering $K \ll N$ distinct tariff rules, total discovery cost scales with $O(K)$ rather than $O(N)$, driving marginal inference cost toward zero while simultaneously building a permanently auditable, jurisdiction-versioned compliance asset.

---

## 6. Comparative Evaluation Protocol (Planned Benchmark)

While Section 4 verifies functional correctness of the implemented symbolic engine and `D-full` extraction pipeline, rigorously measuring **cost reduction**, **auditability**, and **legal accuracy** requires a controlled comparative study across four systems using the **same underlying LLM** and the **same 2026 Canadian tariff text**:

| System | Capabilities & Architecture |
|---|---|
| **A. LLM only** | Product description only, explicitly prompted to classify under the 2026 Canadian Customs Tariff and permitted to respond *"insufficient information: need X"* |
| **B. LLM + RAG** | Official tariff text, legal notes, and GRIs retrieved into context |
| **C. LLM agent + web search** | LLM with live web search and tariff-lookup tools, able to research codes and ask clarifying questions on every shipment |
| **D. Hybrid (Ours)** | Trealla + PostgreSQL engine with LLM attribute extraction (and LLM + web-search crystallization on rule misses); reported as **D-oracle** (structured/gold facts, zero LLM cost), **D-full** (LLM-extracted facts on active rules), and **D-crystallize** (end-to-end stream with rule creation on first encounter and Prolog reuse thereafter) |

### Test Suite Design
Items should be drawn from CBSA advance rulings, US CBP CROSS rulings, and realistic commercial invoices across six dimensions:
1. **Complete cases:** All statutory facts present (baseline parity check).
2. **Incomplete / distracting-wording cases:** Missing a legally required fact (e.g., live Angus breeding heifers with *"elite pedigree-quality genetics"* but no LPA certificate) where the only valid response is `insufficient_info([lpa_certified])`.
3. **Legal-note exclusion traps:** Live salmon (Ch. 1 Note 1(a) → Ch. 3), travelling circus elephants (Ch. 1 Note 1(c) → `9508.10.00`), beef unfit for human consumption (Ch. 2 → `05.11`).
4. **Out-of-scope / cold-miss items:** Products outside initially seeded chapters to test fallback discovery and rule crystallization.
5. **Repeated / paraphrased shipment streams:** $N$ commercial invoice variations across $K$ product families to measure amortized API cost, web-search calls, latency, and rule-cache hit rate over time.
6. **Changed-law (statutory amendment) cases:** Introducing a synthetic amendment (such as the `dam_registered` requirement verified in Section 4) in both the LLM prompt/RAG corpus and PostgreSQL to test resistance to parametric memory interference.

### Evaluation Metrics
- **Amortized cost & latency:** Total LLM tokens, web-search API calls, dollar cost, and wall-clock latency across a stream of $N$ shipments (comparing $O(N)$ repeated agent search in C vs. $O(K)$ crystallization + Prolog execution in D).
- **Auditability & traceability:** Whether every classification produces a reproducible, machine-checkable proof path, versioned rule ID (`rules.version`), legal-note citation, and persisted case record (`status = 'found'`).
- **Hierarchical accuracy:** Exact match at chapter, heading, subheading, and 8-digit tariff item levels.
- **Legal-constraint violation (hallucination) rate:** Frequency of assigning a code that violates an encoded statutory guard, exclusion, or code existence constraint.
- **Uncertainty calibration:** Precision/recall of requesting clarification on incomplete items instead of guessing.
- **Run-to-run and paraphrase consistency:** Stability across repeated runs and reworded descriptions (and number of follow-up questions asked in interactive mode using a simulated user holding a hidden fact sheet).

---

## 7. Engineering Findings, Limitations, and Future Work

Building and running the current application exposed concrete trade-offs and clearly separates what is already implemented from the remaining steps needed for the full discover-and-crystallize system:

1. **Automating the LLM + web-search rule-crystallization loop (primary next step):** The PostgreSQL schema (`status = 'draft' | 'active' | 'found'`, `version`, `updated_by`), versioned `upsert_rule`, live Trealla reload, `audit_tree/0` + `drift/1` safety checks, and `write_classification` (`status = 'found'`) audit logger are all implemented. However, `hs.py` currently stops at `unclassified` or `excluded` when a product falls outside seeded chapters rather than automatically invoking a web-search LLM researcher to synthesize *new* `node/4`, `guard/2`, `exclusion/4`, and `vocabulary` Prolog clauses into a `draft` row. Implementing that synthesizer—paired with strict `draft`-to-`active` verification (automated unit tests, `audit_tree`/`drift` checks, and human/customs-broker sign-off) so an inaccurate web search can never silently corrupt active tariff law—is the central next milestone.
2. **The "circus animal" friction of strict three-valued exclusions:** Because an unknown legal-note exclusion evaluates to `insufficient_info` rather than `false`, *every* live-animal commercial invoice that does not explicitly state *"not a travelling circus or menagerie"* pauses to ask about `use`. This is visible in the application's own test cases and UI placeholder text. While strictly sound under Kleene logic, real-world commercial invoices rarely negate rare exceptions (circuses, diplomatic goods, laboratory specimens). Future work should explore **defeasible defaults with explicit confirmation** (e.g., classifying provisionally while surfacing assumed default exclusions for user sign-off).
3. **Boundary between extractor prompt and Prolog ontology:** In `_facts_from_llm` (`hs.py`), certain lexical mappings currently reside in the LLM system prompt (e.g., mapping cattle breeds like Angus, Hereford, and Holstein to `species = cattle`, and equating breed-association certificates with `lpa_certified = true`), whereas taxonomic groupings (`bovine`, `equine`, `aquatic`) reside in Prolog `class_member/2` facts. Moving lexical synonyms into declarative tables—and updating `hs.py`'s `vocabulary()` parser, which currently extracts list-valued `attr_domain(K, [...])` entries via regex and does not yet expose `attr_domain(K, number)` to the LLM tool schema—will tighten the neural–symbolic boundary and keep auto-crystallized rules consistent across chapters.
4. **Stateless web conversation vs. stateful engine:** Although `hs.py`'s `classify(attrs, candidates, declined)` and `engine.pl` fully support multi-turn Q&A and declined attributes, `conversation.py` currently invokes `classify_text(message)` statelessly per turn without accumulating previously extracted `attrs` or `declined` answers across messages in a conversation. Wiring conversation state into the FastHTML/API loop is the immediate next engineering step for interactive user trials.
5. **Unimplemented tariff-law features:** Several components of full customs classification remain out of scope for the current prototype:
   - **Duty resolution:** `tariff_schedule` and `resolve_duty` are not yet implemented.
   - **GRI 3 tie-breaking:** `ambiguous(Node, Candidates, Path)` currently halts and reports candidate nodes without automated GRI 3(a)/(b)/(c) resolution.
   - **Legal-note normalisations:** Declarative normalisation rules (e.g., Section I Note 1 mapping young animals to their parent species) are not yet modeled as a separate engine phase.
   - **Special classification provisions (Chapters 98–99):** Canadian conditional/import-context provisions require a parallel classification tree evaluated alongside the goods-based hierarchy.
   - **Extraction ceiling & rule quality governance:** Even after rules are crystallized, `D-full` on unstructured text still depends on lightweight attribute extraction accuracy (hence benchmarking `D-oracle` vs. `D-full`), and web-sourced rules require periodic re-verification against annual CBSA tariff amendments.
