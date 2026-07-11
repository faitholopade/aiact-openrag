# Derivation rules for `risk_tier`, `obligation_on`, `date_in_force`

Every non-NULL value in these three columns is produced by one of the rules
below. Each rule cites the provision it comes from. The governing principle,
per the corpus design: **derive only where the text is unambiguous; NULL
rather than guess.** Implemented in `derive()` in `build.py`.

Source text: Regulation (EU) 2024/1689, consolidated version
02024R1689-20240712 (English text identical to OJ 32024R1689 — all four
corrigenda R(01)–R(04) concern other language versions; no amending acts as
of the build date).

---

## 1. `risk_tier`

Values: `prohibited` | `high` | `limited` | `minimal` | NULL.

A note on nomenclature: the Regulation's operative text never uses the words
"limited risk" or "minimal risk". The four-tier pyramid is the Commission's
presentation of the Act's structure, and it is the taxonomy used by the
Davvetas et al. benchmark. The mapping of provisions to tier names below is
therefore a *labelling convention*, but the membership of each provision in
its bucket is textual, not interpretive.

| Rule | Provision it comes from |
|---|---|
| Article 5 chunks (all paragraphs) → `prohibited` | Article 5 is titled "Prohibited AI practices"; Chapter II is titled "PROHIBITED AI PRACTICES". |
| Annex II chunks → `prohibited` | Annex II ("List of criminal offences") exists solely to serve Article 5(1)(h)(iii) (real-time remote biometric identification targeting). Its own title says "referred to in Article 5(1), first subparagraph, point (h)(iii)". |
| Articles 6–49 chunks → `high` | Chapter III is titled "HIGH-RISK AI SYSTEMS" and comprises exactly Articles 6–49. Membership is structural, not inferred. |
| Annex III chunks → `high` | Annex III is titled "High-risk AI systems referred to in Article 6(2)". |
| Annex I chunks → `high` | Annex I (Union harmonisation legislation) is the trigger list for the Article 6(1) high-risk route. |
| Annexes IV, V, VI, VII, VIII, IX → `high` | Each is the operative content of a Chapter III obligation: Annex IV ↔ Art 11(1) (technical documentation), V ↔ Art 47 (EU declaration of conformity), VI & VII ↔ Art 43 (conformity assessment), VIII ↔ Art 49/71 (registration; title says "high-risk"), IX ↔ Art 60 (real-world testing registration; title says "high-risk"). |
| Article 50 chunks → `limited` | Article 50 (Chapter IV) carries the transparency obligations conventionally labelled "limited risk". This is the only tier assignment that rests on the Commission taxonomy rather than a heading containing the tier word. |
| Article 95 chunks → `minimal` | Article 95 (codes of conduct) is the only operative provision addressed to "AI systems other than high-risk AI systems" — the residual category. Minimal risk is defined by absence of applicable provisions, so almost nothing carries this tag. That is correct, not a gap. |
| Everything else → NULL | Includes: all recitals (not operative), all Article 3 definitions (tier-neutral vocabulary), Chapter I (Arts 1–4), Chapter V / GPAI (Arts 51–56, Annexes XI–XIII — the GPAI regime is orthogonal to the four-tier pyramid), Chapters VI–XIII except Arts 50/95, Annex X (large-scale IT systems, Art 111 legacy provision), Annex II is the exception noted above. |

Deliberately **not** tagged, and why:

- **GPAI provisions (Ch V, Annexes XI–XIII)**: "general-purpose AI model with
  systemic risk" is a separate classification axis, not one of the four tiers.
- **Article 6(3) derogation text**: it is *about* escaping high-risk status,
  but it sits in Chapter III and describes the high-risk boundary; it keeps
  `high` from the chapter rule. Users who need the carve-out semantics should
  read the text, which the chunk carries in full.
- **Recitals that discuss prohibitions (e.g. recitals 28–39)**: recitals
  explain, they do not classify. All recitals are NULL.

## 2. `obligation_on`

Values: `provider` | `deployer` | `importer` | `distributor` | NULL.
Applied to article chunks only (never recitals, definitions, or annexes —
Annex VIII's per-section addressees are noted in its `section` metadata
instead).

**Rule A — article title** (takes precedence). Articles whose titles name the
obligated role:

| Article | Title (abridged) | Tag |
|---|---|---|
| 16 | Obligations of providers of high-risk AI systems | provider |
| 21 | Cooperation with competent authorities (obligations on providers) | provider |
| 23 | Obligations of importers | importer |
| 24 | Obligations of distributors | distributor |
| 26 | Obligations of deployers of high-risk AI systems | deployer |
| 27 | Fundamental rights impact assessment for deployers | deployer |
| 53 | Obligations for providers of general-purpose AI models | provider |
| 55 | Obligations for providers of GPAI models with systemic risk | provider |

**Rule B — paragraph lead-in.** For articles not covered by Rule A, a chunk is
tagged when its text (after the paragraph number) *begins* with "Providers",
"Deployers", "Importers", or "Distributors" — i.e. the sentence's grammatical
subject is the obligated role. Examples this catches: Art 50(1)/(2) →
provider, Art 50(3)/(4) → deployer, Art 54(1) → provider.

Everything else is NULL, including Article 22 (authorised representatives —
not one of the four enum values) and provisions binding Member States, the
Commission, the AI Office, or notified bodies.

## 3. `date_in_force`

Semantics: **the date from which the provision applies**, per Article 113.
The Regulation *entered into force* 1 August 2024 (Art 113 first sentence);
application is staged:

| Rule | Provision |
|---|---|
| Default for articles → `2026-08-02` | Art 113 second sentence. |
| Articles 1–5 (Chapters I–II) → `2025-02-02` | Art 113(a). |
| Articles 28–39 (Ch III s.4), 51–56 (Ch V), 64–70 (Ch VII), 78, 99, 100 (Ch XII except Art 101) → `2025-08-02` | Art 113(b). |
| Article 101 → `2026-08-02` | Art 113(b), exception clause. |
| Article 6(1) chunk → `2027-08-02` | Art 113(c). Note: Art 113(c) extends to "the corresponding obligations in this Regulation"; *which* obligations correspond is interpretive, so only 6(1) itself is tagged. |
| Annexes: II → `2025-02-02`; XI, XII, XIII → `2025-08-02`; all others → `2026-08-02` | An annex has no operative force independent of its governing article: II serves Art 5 (Ch II); XI–XIII serve Ch V. Annexes I, III–X serve Chapter III / Art 111 provisions that apply from the general date. |
| Recitals → NULL | Recitals are not operative and have no application date. |

## 4. Known consequences of these rules (read before filing a bug)

- Roughly half the corpus has `risk_tier` NULL. Correct: most of the Act is
  governance machinery, not tier classification.
- `minimal` appears on Article 95's four paragraph chunks only. Correct:
  minimal risk is a residual category defined by the absence of applicable
  provisions.
- Procedural articles inside Chapter III (e.g. Art 31, notified-body
  requirements) carry `high` because chapter membership is textual. If you
  need "provisions that classify systems as high-risk" rather than
  "provisions of the high-risk regime", filter on Article 6 + Annex III.
