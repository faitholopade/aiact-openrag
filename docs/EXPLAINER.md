# AI Act RAG — full project explainer

Self-contained context document. Written 2026-07-14. Assumes the reader has
no access to the repo; all key numbers and decisions are inlined.

## 1. What this project is

A RAG corpus of the **EU AI Act** (Regulation (EU) 2024/1689) plus a rigorous
evaluation against a published benchmark. The deliverable is a single-file,
pre-embedded SQLite corpus — `aiact_openrag.db` — not a pipeline. Owner:
Faith Olopade. Local path: `/Users/faitholopade/Downloads/AI Act RAG`
(git repo, no remote configured).

The thesis: every existing AI Act RAG project re-scrapes the PDF and runs a
sliding character window over it, destroying the legal hierarchy. This corpus
chunks on **legal structure only** — one chunk per article paragraph, per
recital, per annex point, per Article 3 definition — with chapter/section/
article metadata in columns, not smeared into the text.

## 2. Source text and parsing

- Source: EUR-Lex consolidated version **CELEX 02024R1689-20240712**
  (English), fetched as HTML. The English consolidated text is
  character-identical to the OJ text (32024R1689): all four corrigenda
  concern other language versions; no amending act exists as of the build.
- Parser: `build.py`, staged CLI (`--stage fetch|parse|report|embed|db`,
  `--force` to rebuild a stage). Idempotent; stages cached.
- Output: **933 chunks** = 180 recitals + 522 article-paragraph chunks +
  68 Article 3 definitions + 163 annex points. Written to `data/chunks.json`,
  embedded into `aiact_openrag.db`.
- Chunks over ~4000 chars are split at part boundaries (`continued` column:
  0 normally, 0,1,2… for split parts). Only 3 provisions split: Art 5(1),
  Art 60(4), Art 66.

### Parse-integrity assertions (all fatal, run during `--stage parse`)

1. Every article 1–113 appears exactly once, cross-checked against a raw
   count of `oj-ti-art` headings in the source HTML.
2. No empty chunks.
3. Annex III point count matches an independent regex extraction of lettered
   cells from the raw HTML.
4. Full coverage: every text node in every recital/enacting-terms/annex scope
   is consumed by exactly one chunk (a `Coverage` tracker marks node ids;
   double consumption and unconsumed leftovers both kill the build).
5. **Zero dropped chars** (added 2026-07-13): every consumed text node must
   survive verbatim (post whitespace/NFC normalization) into an emitted field
   (chunk_text / heading / article_num / chapter / section). Documented
   exclusions, each a relocation not a drop: footnote reference markers
   (removed by explicit rule), bare enumeration markers like "(a)" (re-emitted
   as inline prefixes or unit ids), and "ANNEX N" → "Annex N" case transform.
   This assertion caught the 13 annex-label case transforms on first run —
   evidence it bites.

Current status: `VERIFY OK — 933 chunks, all assertions passed`.

`build.py --stage report` prints structure stats and writes
`docs/annex_iii_headings.txt` — every Annex III unit with leading text, for
human review of the 8 high-risk areas and their lettered points.

## 3. The database

`aiact_openrag.db`, table `EmbeddingContent` (933 rows, all embedded):

| column | notes |
|---|---|
| `chunk_id` | INTEGER PK |
| `celex_id` | `02024R1689-20240712` |
| `content_type` | `recital` \| `article` \| `annex` \| `definition` |
| `chapter`, `section` | e.g. `CHAPTER III — HIGH-RISK AI SYSTEMS` |
| `article_num` | `6`, `6(2)`, `3(34)`, `recital 44`, `Annex III.4(a)` |
| `heading` | e.g. `Article 6 — Classification rules for high-risk AI systems` |
| `heading_level` | 1 recital, 3 article/annex intro, 4 paragraph/point, 5 sub-point |
| `chunk_text` | provision text, nothing else |
| `risk_tier` | **direct textual classification only** (schema v2, 2026-07-14 audit): `prohibited`(2 — Art 5(1)) \| `high`(35 — Arts 6(1)/6(2) + Annex III, rebuttable per Art 6(3)) \| NULL(896). `limited`/`minimal` are reserved enum values, never assigned — the Act's operative text never classifies into those tiers |
| `regime_bucket` | structural regime association: `prohibited-practices`(10) \| `high-risk`(332) \| `transparency`(7, Art 50) \| `gpai`(51) \| `voluntary-codes`(4, Art 95) \| NULL(529). The pre-v2 `risk_tier` population maps exactly onto these buckets |
| `obligation_on` | chunk-level operative subject: `provider`(56) \| `deployer`(17) \| `importer`(7) \| `distributor`(6) \| NULL(847). No article-title rule — each chunk judged on its own sentences |
| `eli_url` | deep link to the provision on EUR-Lex |
| `date_in_force` | EARLIEST application date per Art 113: 2025-02-02, 2025-08-02, 2026-08-02, or 2027-08-02; Annex I is NULL (its Art 6(1)-route timing is interpretive) |
| `embedding` | BLOB, 1024 × float32 raw bytes, L2-normalized, **BAAI/bge-m3** |
| `continued` | split-part index |

Decode: `np.frombuffer(row["embedding"], dtype=np.float32)`.
The `meta` table records source URL, both CELEX ids, embedding model, licence
notice, `schema_version=2`, and semantics notes for all four derived columns.

All four derived columns are **operator-derived by rules, not legal
determinations**. Governing principle: derive only where the text is
unambiguous; NULL rather than guess. The publication audit
(`docs/label-audit.md`, 2026-07-14) narrowed `risk_tier` to direct
classification (5(1) "shall be prohibited"; 6(1)/6(2) "shall be considered
to be high-risk"; the Annex III list those incorporate) and moved the old
structural/conventional assignments (Arts 7–49, Annexes I/II/IV–IX, Art 50
"limited", Art 95 "minimal") into `regime_bucket`. `obligation_on` lost the
old article-title precedence (it mislabelled authority-bound paragraphs like
21(3)/27(5)/53(5)–(7)/55(3)) and is now detected per chunk from
subject-position + modal, with two documented overrides (27(4)→deployer,
57(7)→NULL). Every rule cites its provision in `docs/derivation.md`;
regression tests in `tests/test_labels.py` (202 assertions).

Deliberately excluded content: CEN/CENELEC harmonised standards (copyright),
Commission guidance without explicit reuse notice.

## 4. Evaluation (eval/RESULTS.md — complete)

Benchmark: **AI Act Evaluation Benchmark**, Davvetas et al., arXiv
2603.09435 (NCSR Demokritos). 339 risk-classification scenarios
(70 prohibited / 86 high-risk / 84 limited / 99 minimal, labels generated by
gpt-oss-120b) and 137 QA pairs, each labelled with relevant article(s).
Vendored at `ai-act-evaluation-benchmark/`.

Two corpora, identical protocol (`eval/run_benchmark.py`, per-item cached):

- **baseline**: reproduction of the paper's granularity — 306 whole units
  (180 recitals, 113 articles, 13 annexes) reassembled from our verified
  parse, embedded with jinaai/jina-embeddings-v3.
- **ours**: the 933 structural chunks, BGE-M3.

Protocol (paper does not disclose k or prompt; fixed identically for both):
top-5 units truncated to 2000 chars, exact cosine, generation with
mistral-nemo (12B, Q4) at temperature 0 via Ollama. Retrieval metrics rank
distinct articles by best-scoring unit so paragraph- and whole-article
corpora are comparable.

### Article retrieval (339 scenarios)
recall@5: baseline **0.169** vs ours 0.154; @10: 0.285 vs **0.303**;
@20: 0.449 vs **0.541**. Structural corpus pulls ahead as k grows.

### QA article retrieval (137 questions)
hit@1: baseline **0.628** vs ours 0.591; hit@5: 0.876 vs **0.891**;
hit@10: 0.898 vs **0.927**; MRR: **0.733** vs 0.723.

### Risk classification via RAG (339 scenarios, 0 unparsable)
accuracy/macro-F1: baseline **0.70/0.70**, ours 0.68/0.68 — within 2 points;
classification is generator-dominated, chunking doesn't move it.
Per-tier F1 (baseline/ours): prohibited 0.86/0.77, high-risk 0.77/0.77,
limited 0.59/0.62, minimal 0.57/0.56. Both corpora: minimal has ~0.94
precision but ~0.40 recall — borderline minimal collapses into limited.

### Label agreement (the actual contribution)

Hypothesis: the published minimal/limited F1 floor (~0.45) is **label noise,
not system failure** — the benchmark labels are themselves LLM-generated.

Method: three models from three families each classified all 339 scenarios
independently — zero-shot, no retrieval, no shared context, temperature 0,
the paper's own field template. Panel: **mistral-nemo** (Mistral 12B, local),
**qwen2.5:14b** (Alibaba, local), **claude-fable-5** (Anthropic). All 339
complete for all three. A fourth rater, llama3.1:8b, was run and **excluded**:
it refused 52/339 scenarios ("I can't provide…"), refusals concentrated on
prohibited-type scenarios (surveillance, social scoring), which would bias
every listwise statistic non-randomly. Its output is kept
(`eval/ratings_llama3.1_latest.jsonl`, `eval/agreement_report_3local.txt`).

Results (`eval/agreement_report_panel.txt`): Fleiss κ = 0.489 (3 raters),
0.552 (raters + published label). Cohen's κ vs published label: qwen 0.682,
claude 0.595, mistral-nemo 0.570. Per-tier one-vs-rest Fleiss κ vs RAG F1:

| tier | κ | RAG F1 (baseline/ours) |
|---|---|---|
| prohibited | 0.784 | 0.86 / 0.77 |
| high-risk | 0.738 | 0.77 / 0.77 |
| limited | **0.238** | 0.59 / 0.62 |
| minimal | 0.449 | 0.57 / 0.56 |

**Finding (as corrected in the 2026-07-14 audit):** agreement was
substantially lower for limited and minimal than for prohibited and
high-risk. This is consistent with ambiguity or noise at the
limited/minimal boundary and means those per-tier F1 scores should not be
interpreted as pure retrieval-quality measures. The experiment does NOT
establish that label noise, rather than shared model difficulty, is the
sole cause — the raters are also LLMs. The hypothesis stands only as an
exploratory finding with substantial caveats. Label provenance, precisely:
the benchmark's scenario/label pairs come from gpt-oss-120b generating
scenarios under human-authored tier-specific prompts (label = which prompt
produced it), not from independent human validation. Every panel number is
independently reproduced and asserted by `eval/reproduce_kappa.py`; rating
file provenance is disclosed in RESULTS.md (claude & mistral-nemo ratings
reused unchanged from the 2026-07-11 run, qwen generated 2026-07-14;
llama3.1 excluded for non-random missingness — 49/70 prohibited refusals —
not for its result).

## 5. Repo map

| path | what |
|---|---|
| `build.py` | fetch → parse (+5 fatal assertions) → report → embed → db |
| `data/chunks.json` | 933 parsed chunks |
| `aiact_openrag.db` | the deliverable |
| `docs/derivation.md` | rule-by-rule provenance of risk_tier/obligation_on/date_in_force |
| `docs/annex_iii_headings.txt` | Annex III units for human eyeball |
| `retrieval.py`, `sqlite_qdrant.py`, `sqlite_zvec.py`, `alternate_embedding.py` | query / loaders / re-embed |
| `eval/run_benchmark.py` | retrieval / qa / classify tasks, per-item cached |
| `eval/agreement.py` | rater runner (`--rate ollama:<model>`) + κ analysis (`--analyze`, `--raters a,b,c` filter) |
| `eval/RESULTS.md` | the complete write-up |
| `eval/ratings_*.jsonl` | zero-shot rater outputs |
| `ai-act-evaluation-benchmark/` | vendored benchmark (CC-BY-4.0 data) |
| `README.md` | project readme on `main`; HF dataset card on `hf-card` branch |

## 6. Environment (this machine, post-move 2026-07)

- Python: `.venv` in repo root (uv, Python 3.12). Run everything with
  `.venv/bin/python`.
- **Pin that matters**: `transformers<5` + `sentence-transformers<5`
  (installed 4.57.6 / 4.1.0) — jina-embeddings-v3's custom remote code
  (XLMRobertaLoRA) crashes on transformers 5.x (`all_tied_weights_keys`
  AttributeError). Pinned in `requirements.txt` with a comment.
- Ollama models installed: mistral-nemo:latest (7.1 GB), qwen2.5:14b,
  llama3.1:latest, nomic-embed-text.
- No API keys in the environment; no HF cache issues after the pins.

## 7. Git state (as of 2026-07-16)

- `main`: `d574a98` (label-agreement panel + parse assertion), on top of
  `01b7e34` (classification results) and `5438ef7` (original checkpoint).
- `audit/publication-signoff` branch (from `d574a98`): the publication
  audit — risk_tier/regime_bucket redesign, chunk-level obligation_on,
  Annex III fixture, mixed licensing (LICENSES.md/NOTICE), corrected
  agreement reporting, docs sync. This is where current work lives.
- `hf-card` branch: `8801044` — the drafted dataset card (superseded by the
  audit's card update; licence now `other` / mixed, see LICENSES.md).
- Repo-local git identity configured (Faith Olopade / olopadef@tcd.ie).

## 8. Hard constraints / pending human sign-off

**Nothing is published. Do not upload to Hugging Face, do not run
huggingface-cli, do not create or tag a release.** The publication audit
(docs/label-audit.md) implemented Faith's sign-off directives; her review of
the audit outcome is still the gate before any upload.

Other standing rules from the corpus design: the artifact is the corpus, not
a pipeline; NULL rather than guess on derived labels; parse must fail loudly,
never drop text silently; this is not legal advice and risk_tier is a
labelling convention, not an authoritative determination.
