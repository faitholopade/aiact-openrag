# Label audit — publication sign-off

Date: 2026-07-14. Branch: `audit/publication-signoff`. Legal source of truth:
EUR-Lex consolidated text CELEX 02024R1689-20240712 as parsed into this
corpus (every operative provision quoted below was read from the parsed
chunk text, not from summaries).

This document records (1) the rule-by-rule audit of the pre-audit `derive()`
labels, (2) the design decision implemented in response, before the database
was edited, (3) the Annex III verification, (4) the application-date
findings.

---

## Part 1 — audit of pre-audit `risk_tier` rules

Classification kinds used below:
- **direct** — the chunk's own operative text classifies AI systems/practices
  into the tier ("shall be prohibited", "shall be considered to be high-risk").
- **structural** — the chunk belongs to the regime's chapter/annex machinery
  but its text does not itself classify anything.
- **conventional** — the label comes from the Commission's four-tier
  presentation (a taxonomy the Act's operative text never uses), not from the
  text.

| rule | chunks | n | textual basis | kind | verdict | correction |
|---|---|---|---|---|---|---|
| Art 5 → `prohibited` | 5(1)×2, 5(2)–5(8) | 9 | 5(1): "The following AI practices **shall be prohibited**" — direct. 5(2)–5(8): conditions, authorisation, notification, reporting machinery for the 5(1)(h) RBI exception; 5(7) binds the Commission; 5(8) is a savings clause | direct only for 5(1) | **FAIL** (7 of 9) | 5(1)×2 keep `prohibited`; 5(2)–5(8) → NULL + `regime_bucket=prohibited-practices` |
| Annex II → `prohibited` | Annex II | 1 | Titled "List of criminal offences referred to in Article 5(1), first subparagraph, point (h)(iii)". It is a scoping list *inside an exception to* a prohibition — it prohibits nothing | structural | **FAIL** | NULL + `regime_bucket=prohibited-practices` |
| Arts 6–49 → `high` | all Ch III chunks | 203 | Only 6(1) and 6(2) classify ("shall be considered to be high-risk"). 6(3) states when a system is **not** high-risk. 6(4)–6(8) and Arts 7–49 are regime machinery (requirements, obligations, notified bodies, procedures) | direct only for 6(1), 6(2) | **FAIL** (201 of 203) | 6(1), 6(2) keep `high`; everything else in Ch III → NULL + `regime_bucket=high-risk` |
| Annex III → `high` | Annex III units | 33 | Titled "High-risk AI systems pursuant to Article 6(2)…"; its intro reads "High-risk AI systems pursuant to Article 6(2) **are** the AI systems listed in any of the following areas". Incorporated by the 6(2) classification. Subject to the 6(3) derogation (rebuttable) | direct (rebuttable) | **PASS** with caveat | keep `high`; document the 6(3) rebuttal in derivation.md |
| Annex I → `high` | Annex I units | 20 | Annex I is a list of Union harmonisation legislation. Art 6(1) makes a system high-risk only where **both** 6(1)(a) (safety component / product covered by Annex I) **and** 6(1)(b) (third-party conformity assessment) hold. Annex I coverage alone classifies nothing | structural | **FAIL** | NULL + `regime_bucket=high-risk` |
| Annexes IV–IX → `high` | 76 units | 76 | Operative content of Chapter III obligations (technical documentation, declaration of conformity, conformity assessment, registration). Association with the regime, not classification | structural | **FAIL** | NULL + `regime_bucket=high-risk` |
| Art 50 → `limited` | 50(1)–(7) | 7 | The Act never says "limited risk". Art 50 duties are cumulative with Chapter III ("Paragraphs 1 to 4 **shall not affect** the requirements and obligations set out in Chapter III", 50(6)) — it is not an exclusive risk class | conventional | **FAIL** | NULL + `regime_bucket=transparency` |
| Art 95 → `minimal` | 95(1)–(4) | 4 | 95(1) concerns "AI systems, **other than high-risk AI systems**" (a negative scope, not a "minimal" classification); 95(2) concerns "**all** AI systems"; both bind the AI Office and Member States. The Act never says "minimal risk" | conventional | **FAIL** | NULL + `regime_bucket=voluntary-codes` |
| everything else → NULL | 580 | 580 | — | — | PASS | unchanged (but GPAI provisions gain a `regime_bucket`, below) |

## Part 2 — design decision (written before the database was edited)

### `risk_tier` (existing column, semantics narrowed, enum unchanged)

`risk_tier` now records **only direct, non-exclusive textual classification**
that the chunk's own operative text can defend:

- `prohibited` — Article 5(1) chunks only (2 chunks; 5(1) is split at the
  size limit). Basis: "The following AI practices shall be prohibited".
- `high` — Article 6(1), Article 6(2) ("shall be considered to be
  high-risk"), and the Annex III units those classifications incorporate
  (intro + 8 areas + lettered points = 33 chunks). All Annex III–route
  assignments are **rebuttable** via the Article 6(3) derogation; Article
  6(3) itself is NULL precisely because its text states when a system is
  *not* high-risk.
- `limited`, `minimal` — **reserved, never assigned.** The Act's operative
  text never classifies a system into these tiers; they exist only in the
  Commission's four-tier presentation. The enum values are kept so existing
  consumers don't break on an unknown value set, and so the semantics are
  explicit rather than silently absent.
- everything else — NULL.

Individual treatments requested by the audit:

- **Article 5 implementation paragraphs (5(2)–5(8))**: NULL. 5(2)–(5) are
  conditions and authorisation machinery for the 5(1)(h) exception; 5(6)–(7)
  are notification/reporting duties on authorities and the Commission; 5(8)
  is a savings clause. None classifies a practice.
- **Article 6**: 6(1) and 6(2) are the Act's two affirmative classification
  rules → `high`. 6(3) is the derogation ("shall not be considered…") →
  NULL. 6(4)–6(8) are documentation, guidance and delegated-act machinery →
  NULL.
- **Annex I**: NULL. Coverage by Annex I legislation is necessary but not
  sufficient (Art 6(1)(b) third-party conformity assessment is also
  required); the annex itself classifies nothing.
- **Annexes II, IV–IX**: NULL. Structural regime content.
- **Annex III**: `high` (direct, rebuttable per 6(3)).
- **Article 50**: NULL for `risk_tier`. Transparency duties coexist with
  high-risk obligations (50(6)); "limited" is a conventional name, recorded
  only as `regime_bucket=transparency`.
- **Article 95**: NULL. 95(1) is scoped to non-high-risk systems, 95(2) to
  all AI systems, and the operative duties in both bind the AI Office and
  Member States. `regime_bucket=voluntary-codes` preserves the conventional
  "minimal risk" association without asserting it as a classification.

### `regime_bucket` (new column)

Structural/conventional association, preserved separately so the useful
metadata is not lost:

| value | chunks |
|---|---|
| `prohibited-practices` | Article 5 (all chunks), Annex II |
| `high-risk` | Articles 6–49 (all chunks), Annexes I, III, IV–IX |
| `transparency` | Article 50 (conventionally "limited risk") |
| `gpai` | Articles 51–56, Annexes XI–XIII (previously untagged; basis: Chapter V title "GENERAL-PURPOSE AI MODELS") |
| `voluntary-codes` | Article 95 (conventionally "minimal risk") |
| NULL | recitals, definitions, Chapter I, Chapters VI–XIII except 95, Annex X |

`regime_bucket` answers "which regulatory regime does this provision belong
to"; `risk_tier` answers "does this text itself classify". The old
`risk_tier` population (prohibited 10 / high 332 / limited 7 / minimal 4) is
recoverable as: `regime_bucket='prohibited-practices'` /
`regime_bucket='high-risk'` / `='transparency'` / `='voluntary-codes'`.

### Schema change & backwards compatibility

- `risk_tier` keeps its name, type, position and enum; only its population
  narrows. Not silently redefined: `meta` table gains
  `risk_tier_semantics`, `regime_bucket_semantics` and `schema_version=2`;
  README, card, EXPLAINER and derivation.md all updated.
- `regime_bucket` appended as a new column with index `idx_bucket`.
- Loaders (`sqlite_qdrant.py`, `sqlite_zvec.py`) carry the new column;
  `retrieval.py` gains `--bucket` alongside `--tier`.

## Part 3 — `obligation_on` redesign

Article-wide title precedence (old Rule A) is **removed** as an automatic
source of paragraph labels — it produced false positives wherever a
paragraph inside a role-titled article binds someone else (21(3), 27(5),
53(5)–(7), 55(3): confidentiality clauses, the AI Office, the Commission).

New rule, chunk-level: a chunk is tagged `provider` / `deployer` /
`importer` / `distributor` **only when a sentence's subject position is that
role followed by an operative modal** (shall/may — "may" included because
provisions like 53(4)/55(2)/27(2) are compliance pathways addressed to the
role). Mechanically: the role noun must open a sentence or follow a comma
(so leading temporal/conditional clauses like 54(1)'s "Prior to placing…"
are stepped over), with an optional determiner (the/a/any/such), and a
modal later in the same sentence. Chunks whose subject-position matches name
**more than one distinct role** (e.g. Article 4 "Providers and deployers…")
are NULL — the enum holds one role. Authority-bound, Commission-bound,
AI-Office-bound, authorised-representative-bound and purely descriptive
chunks get no match and stay NULL.

Two documented per-chunk overrides. **27(4) → deployer**: its grammatical
subject is "the fundamental rights impact assessment", but the provision
exclusively modulates how the deployer's paragraph-1 obligation is
discharged; the deployer is the only candidate legal subject.
**57(7) → NULL**: the paragraph is competent-authority-bound (guidance,
written proof, exit report); its single trailing "Providers may use…"
permission would otherwise satisfy the mechanical rule but does not make
the provider the chunk's obligated subject.

The derivation.md Rule B inconsistency (claimed the text must *begin* with
"Providers" while citing 54(1), which begins with a temporal clause) is
corrected by this design: subject position, not string position.

Regression tests: `tests/test_labels.py` encodes the full expected list
(21(1)/(2), 50(1)/(2), 53(1), 54(1)/(2), 55(1)/(2) → provider; 27(1)–(4),
50(3)/(4) → deployer; 21(3), 27(5), 53(5)–(7), 54(3)–(5), 55(3) → NULL) and
fails the build on drift. Before/after distributions and every changed
chunk_id are reported in the audit summary.

## Part 4 — Annex III verification

Expected structure (from the consolidated text): 1(a)–(c), 2 (no lettered
points), 3(a)–(d), 4(a)–(b), 5(a)–(d), 6(a)–(e), 7(a)–(d), 8(a)–(b).
Verified two ways:

1. **Visually** — every heading/point in `docs/annex_iii_headings.txt`
   compared against the consolidated source text (biometrics; critical
   infrastructure; education; employment; essential services; law
   enforcement; migration/asylum/border; justice/democratic processes).
2. **Mechanically** — a fixture assertion (`ANNEX_III_FIXTURE` in
   `build.py`, verify assertion 6) now requires the parsed unit-id set to
   equal the expected set exactly; any parser drift fails the build. The
   zero-dropped-chars assertion (5) independently guarantees the point text
   is source-verbatim.

**Status: PASS.**

## Part 5 — application dates (`date_in_force`)

- The column is (and was) documented as the **application date** per
  Article 113, not the entry-into-force date (1 August 2024). Confirmed.
- Semantics sharpened to **earliest application**: a single date cannot
  represent universal application, because obligations attaching via the
  Article 6(1) route apply from 2027-08-02 (Art 113(c)) while the same
  provisions apply via the 6(2) route from 2026-08-02. Annexes IV–IX serve
  both routes; their date (2026-08-02) is the earliest date on which the
  provision applies to any in-scope case.
- **Annex I → NULL** (was 2026-08-02). Annex I's operative role is the
  Art 6(1) route, which applies from 2027-08-02, but Art 113(c) extends to
  "the corresponding obligations" whose scope is interpretive, and Annex I
  is also referenced outside Chapter III (e.g. Art 2(2) scope). No single
  date is unambiguous → NULL, per the NULL-over-guess principle.
- No other date rule changed.
