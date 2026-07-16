# Derivation rules for `risk_tier`, `regime_bucket`, `obligation_on`, `date_in_force`

Every non-NULL value in these four columns is produced by one of the rules
below. Each rule cites the provision it comes from. The governing principle,
per the corpus design: **derive only where the text is unambiguous; NULL
rather than guess.** Implemented in `derive()` in `build.py`; regression
tests in `tests/test_labels.py`; the audit that produced this design (with
per-rule verdicts on the previous design) in [label-audit.md](label-audit.md).

Source text: Regulation (EU) 2024/1689, consolidated version
02024R1689-20240712 (English text identical to OJ 32024R1689 — all four
corrigenda R(01)–R(04) concern other language versions; no amending acts as
of the build date).

---

## 1. `risk_tier` — direct textual classification only

Values: `prohibited` | `high` | NULL. (`limited` and `minimal` are **reserved
enum values, never assigned** — see below.)

`risk_tier` is non-NULL only where the chunk's own operative text classifies
AI systems or practices:

| Rule | Provision it comes from |
|---|---|
| Article 5(1) chunks → `prohibited` | "The following AI practices **shall be prohibited**" — 5(1) itself, including its points (a)–(h). Two chunks (5(1) splits at the size limit). |
| Articles 6(1), 6(2) → `high` | Both say "…**shall be considered to be high-risk**". These are the Act's only affirmative classification rules. |
| Annex III chunks → `high` | Titled "High-risk AI systems referred to in Article 6(2)"; its intro reads "High-risk AI systems pursuant to Article 6(2) **are** the AI systems listed…". These are the systems the 6(2) classification incorporates. **Rebuttable**: Article 6(3) lets a listed system escape high-risk status where it poses no significant risk of harm. |
| Everything else → NULL | See individual treatments below. |

Individual treatments (the reasoning is in label-audit.md Part 2):

- **Article 5(2)–(8)** → NULL. Conditions, judicial-authorisation,
  notification and reporting machinery around the 5(1)(h) real-time-RBI
  exception, plus a savings clause. None classifies a practice.
- **Article 6(3)** → NULL. It states when an Annex III system is **not**
  high-risk; labelling it `high` would invert its meaning.
- **Articles 6(4)–6(8), 7–49** → NULL. Regime machinery (requirements,
  provider/deployer obligations, notified bodies, conformity assessment),
  not classification.
- **Annex I** → NULL. Coverage by Annex I legislation is necessary but not
  sufficient for the Article 6(1) route — 6(1)(b) also requires third-party
  conformity assessment. The annex itself classifies nothing.
- **Annex II** → NULL. A list of criminal offences scoping the Article
  5(1)(h)(iii) exception; it prohibits nothing.
- **Annexes IV–IX** → NULL. Operative content of Chapter III obligations.
- **Article 50** → NULL. Its transparency duties are cumulative with the
  high-risk regime (50(6): "shall not affect the requirements and
  obligations set out in Chapter III") — not an exclusive risk class.
- **Article 95** → NULL. 95(1) is scoped to "AI systems, other than
  high-risk AI systems" (a negative scope), 95(2) to "all AI systems", and
  the operative duties bind the AI Office and Member States.

**Why `limited`/`minimal` never occur:** the Regulation's operative text
never uses those words and never classifies a system into those tiers. The
four-tier pyramid is the Commission's presentation of the Act (and the
taxonomy used by the Davvetas et al. benchmark), not the Act's own
vocabulary. The enum values are kept so downstream consumers have explicit,
documented semantics rather than a silently missing category. The
conventional associations live in `regime_bucket`.

## 2. `regime_bucket` — structural/conventional regime association

Values: `prohibited-practices` | `high-risk` | `transparency` | `gpai` |
`voluntary-codes` | NULL. Answers "which regulatory regime does this
provision belong to" — deliberately separate from "does this text classify".

| Rule | Basis |
|---|---|
| Article 5 (all chunks), Annex II → `prohibited-practices` | Chapter II title "PROHIBITED AI PRACTICES"; Annex II serves Art 5(1)(h)(iii). |
| Articles 6–49 (all chunks), Annexes I, III, IV–IX → `high-risk` | Chapter III title "HIGH-RISK AI SYSTEMS" (comprising exactly Arts 6–49). The annexes are associated by structure and subject matter, not by chapter membership: Annexes I and III are the Art 6(1)/6(2) trigger lists; Annexes IV–VIII are documentation, conformity-assessment and registration material of the Chapter III regime (IV ↔ 11(1); V ↔ 47; VI/VII ↔ 43; VIII ↔ the Art 49 registration obligation, implemented through the Art 71 EU database — Art 71 itself sits in Chapter VIII); Annex IX concerns registration of Annex III high-risk systems tested in real-world conditions under Art 60, which sits in Chapter VI. `regime_bucket` records this structural/subject-matter association — it does not claim strict Chapter III membership for every annex. |
| Article 50 → `transparency` | Chapter IV. Conventionally called "limited risk" — a Commission-taxonomy name, recorded here, not in `risk_tier`. |
| Articles 51–56, Annexes XI–XIII → `gpai` | Chapter V title "GENERAL-PURPOSE AI MODELS"; the annexes are its operative content. |
| Article 95 → `voluntary-codes` | Codes of conduct. Conventionally called "minimal risk"; same treatment as Art 50. |
| Everything else → NULL | Recitals (not operative), Article 3 definitions (regime-neutral vocabulary), Chapter I, Chapters VI–XIII except Art 95, Annex X (Art 111 legacy provision). |

The pre-v2 `risk_tier` population maps exactly onto these buckets
(prohibited→prohibited-practices, high→high-risk, limited→transparency,
minimal→voluntary-codes); `gpai` is new coverage.

## 3. `obligation_on` — chunk-level operative subject

Values: `provider` | `deployer` | `importer` | `distributor` | NULL.
Article chunks only (never recitals, definitions, or annexes — Annex VIII's
per-section addressees are noted in its `section` metadata instead).

**There is no article-title rule.** The previous design let a role-titled
article (e.g. Art 21 "…(obligations on providers)") label every paragraph,
which mislabelled paragraphs binding someone else (21(3), 27(5), 53(5)–(7),
55(3) bind authorities, the Commission, the AI Office). Labels are now
decided per chunk, from the chunk's own sentences:

A chunk is tagged with a role iff some sentence's **operative subject** is
that role — the role noun occurs before the sentence's first modal
(shall/may) and is either the sentence-initial subject head or the last
comma-anchored subject head before the modal (so leading temporal or
conditional clauses are stepped over: Art 54(1) "Prior to placing…,
**providers** established in third countries **shall**… " tags provider).
"May" counts because provisions like 53(4)/55(2) ("Providers … may rely on
codes of practice…") and 52(5) ("Providers may request reassessment…") are
compliance pathways and entitlements expressly addressed to the role.

NULL when:
- no enum role is the operative subject (authority-, Commission-,
  AI-Office-, notified-body-, Member-State-bound, and descriptive/savings
  provisions — e.g. 21(3), 26(3), 27(5), 53(2), 53(5)–(7), 55(3));
- the obligated party is the **authorised representative** (54(3)–(5) — its
  own mandate tasks; not one of the four enum values; Art 22's
  representative-bound paragraphs likewise);
- **multiple enum roles** share the subject (Art 4 "Providers and deployers
  … shall"; Art 25(1) "Any distributor, importer, deployer or other
  third-party shall be considered a provider…");
- the role is a passive beneficiary ("providers shall be directed to…",
  58(3)) or sits in a leading clause whose operative subject is someone else
  ("Where … the provider …, **the Commission** may…", 93(3); "…, **it** may
  require…", 76(3); "…, **they** shall cooperate…" where "they" are the
  authorities, 75(2)).

A role co-obligated with a **non-enum** party still tags the role: 25(4)
(provider + supplying third party), 82(2) ("provider or other relevant
operator"), 91(5)/92(5) ("provider … or its representative" supplying
information the Commission demands of the provider side).

Documented per-chunk overrides (both in `OBL_OVERRIDES`, both tested):

| chunk | override | why |
|---|---|---|
| 27(4) | `deployer` | Grammatical subject is "the fundamental rights impact assessment", but the provision exclusively modulates how the deployer's 27(1) duty is discharged. |
| 57(7) | NULL | Authority-bound paragraph (guidance, written proof, exit report); a single trailing "Providers may use…" permission does not make the provider the chunk's obligated subject. |

Split chunks are judged on their own text: 60(4)'s first part carries
`provider`; its continuation (mid-list) carries NULL.

## 4. `date_in_force` — EARLIEST application date, per Article 113

Semantics: **the earliest date from which the provision applies** (Art 113).
Not the entry-into-force date (that is 1 August 2024, Art 113 first
sentence), and **not universal application**: obligations attaching via the
Article 6(1) route apply from 2 August 2027 (Art 113(c)), while the same
Chapter III provisions apply via the 6(2) route from 2 August 2026. A single
date column cannot carry both; it carries the earliest.

| Rule | Provision |
|---|---|
| Default for articles → `2026-08-02` | Art 113 second sentence. |
| Articles 1–5 (Chapters I–II) → `2025-02-02` | Art 113(a). |
| Articles 28–39 (Ch III s.4), 51–56 (Ch V), 64–70 (Ch VII), 78, 99, 100 (Ch XII except Art 101) → `2025-08-02` | Art 113(b). |
| Article 101 → `2026-08-02` | Art 113(b), exception clause. |
| Article 6(1) chunk → `2027-08-02` | Art 113(c). Note: Art 113(c) extends to "the corresponding obligations in this Regulation"; *which* obligations correspond is interpretive, so only 6(1) itself is tagged. |
| **Annex I → NULL** | Annex I's operative role is the Art 6(1) route (applies 2027-08-02), but the scope of Art 113(c)'s "corresponding obligations" is interpretive and Annex I is also referenced outside Chapter III (e.g. Art 2(2) scope). No single date is unambiguous. |
| Other annexes: II → `2025-02-02`; XI, XII, XIII → `2025-08-02`; III–X → `2026-08-02` | An annex has no operative force independent of its governing article: II serves Art 5 (Ch II); XI–XIII serve Ch V. Annexes III–VIII serve provisions of the Chapter III high-risk regime; Annex IX serves the Art 60 real-world-testing framework (Chapter VI). All of those governing provisions apply generally from the default date, so `2026-08-02` remains correct under the earliest-application semantics (the 6(1)-route cases attach later). |
| Recitals → NULL | Recitals are not operative and have no application date. |

## 5. Known consequences of these rules (read before filing a bug)

- `risk_tier` is non-NULL on only 37 of 933 chunks (2 prohibited + 35 high).
  Correct: almost none of the Act's text directly classifies. Use
  `regime_bucket` for "provisions of the prohibited/high-risk/transparency/
  GPAI/codes regimes" (404 chunks).
- `limited` and `minimal` never appear in the data. Correct by design — see
  section 1. Filtering `risk_tier='minimal'` returning nothing is not
  missing data.
- `obligation_on` reflects each chunk's own operative subject, so paragraphs
  of "Obligations of providers…" articles that bind authorities are NULL.
- Annex III `high` assignments are rebuttable via Art 6(3); the chunk text
  carries the full derogation language for readers who need it.
