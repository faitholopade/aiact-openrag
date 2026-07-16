# aiact_openrag.db

A downloadable, structurally-chunked, pre-embedded SQLite corpus of the
**EU AI Act** — Regulation (EU) 2024/1689 — packaged in the style of EPRI's
`epri-ai-openrag`. **The artifact is the corpus, not a pipeline.**

Every existing AI Act RAG project re-scrapes the PDF and runs a sliding
character window over it, destroying the article hierarchy. This corpus
chunks on **legal structure only**: one chunk per article paragraph, per
recital, per annex point, per Article 3 definition — with the chapter,
section, and article metadata carried in columns, not smeared into the text.

## Contents

- 933 chunks: 180 recitals, 522 article-paragraph chunks, 68 definitions,
  163 annex points
- BGE-M3 dense embeddings (1024-dim float32) for every chunk
- `risk_tier` (direct textual classification only), `regime_bucket`
  (structural regime association), and `obligation_on` (chunk-level
  operative subject) derived **only** where the text is unambiguous — see
  [docs/derivation.md](docs/derivation.md) (every rule cites its provision;
  NULL rather than guess) and the publication audit in
  [docs/label-audit.md](docs/label-audit.md)
- ELI deep links to the exact provision on EUR-Lex
- staged application dates per Article 113 (earliest-application semantics)

Source: EUR-Lex consolidated version **02024R1689-20240712** (English). The
English consolidated text is character-identical to the OJ text
(`32024R1689`): all four corrigenda concern other language versions and no
amending act exists as of the build date. Article numbering is identical in
both; both CELEX ids are recorded (`celex_id` column and `meta` table).
The build verifies, mechanically and fatally: every article 1–113 appears
exactly once; every text node of the normative text is consumed by exactly
one chunk (zero silent drops); no empty chunks; Annex III point counts match
an independent extraction.

**Not included, deliberately:** CEN/CENELEC harmonised standards
(copyrighted), Commission guidance without an explicit reuse notice.

## Schema — table `EmbeddingContent`

| column | type | notes |
|---|---|---|
| `chunk_id` | INTEGER PRIMARY KEY | |
| `celex_id` | TEXT | `02024R1689-20240712` |
| `content_type` | TEXT | `recital` \| `article` \| `annex` \| `definition` |
| `chapter` | TEXT | e.g. `CHAPTER III — HIGH-RISK AI SYSTEMS` |
| `section` | TEXT | e.g. `SECTION 2 — Requirements for high-risk AI systems` |
| `article_num` | TEXT | `6`, `6(2)`, `3(34)`, `recital 44`, `Annex III.4(a)` |
| `heading` | TEXT | e.g. `Article 6 — Classification rules for high-risk AI systems` |
| `heading_level` | INTEGER | 1 recital, 3 article/annex intro, 4 paragraph/point, 5 sub-point |
| `chunk_text` | TEXT | the provision text, nothing else |
| `risk_tier` | TEXT | direct textual classification only: `prohibited` (Art 5(1)) \| `high` (Arts 6(1)/6(2), Annex III — rebuttable per Art 6(3)) \| NULL. `limited`/`minimal` are reserved, never assigned |
| `regime_bucket` | TEXT | regime association: `prohibited-practices` \| `high-risk` \| `transparency` \| `gpai` \| `voluntary-codes` \| NULL (the pre-v2 `risk_tier` population maps onto these) |
| `obligation_on` | TEXT | chunk-level operative subject: `provider` \| `deployer` \| `importer` \| `distributor` \| NULL |
| `eli_url` | TEXT | deep link to the exact provision |
| `date_in_force` | TEXT | EARLIEST date the provision applies, per Art 113 staging (Annex I: NULL) |
| `embedding` | BLOB | 1024 × float32, raw bytes, L2-normalized (BGE-M3) |
| `continued` | INTEGER | 0 normally; 1,2,… for parts of a paragraph split at ~1000 tokens |

A `meta` table records source URL, CELEX ids, embedding model, and license.

## Decode snippet

```python
import sqlite3, numpy as np

con = sqlite3.connect("aiact_openrag.db")
con.row_factory = sqlite3.Row
row = con.execute("SELECT * FROM EmbeddingContent WHERE article_num = '5(1)'").fetchone()
vec = np.frombuffer(row["embedding"], dtype=np.float32)   # shape (1024,)
```

## Getting started

```bash
pip install -r requirements.txt

# query the corpus
python retrieval.py "is emotion recognition at work prohibited?" -k 5
python retrieval.py --tier high "classification rules"     # direct classification
python retrieval.py --bucket high-risk "credit scoring"    # regime association

# run the label regression tests
python tests/test_labels.py

# load into a vector DB (streams in batches of 1000, skips NULL embeddings)
python sqlite_qdrant.py --url http://localhost:6333
python sqlite_zvec.py --path ./zvec_aiact

# re-embed with a different model (same schema, loaders unchanged)
python alternate_embedding.py --model jinaai/jina-embeddings-v3 \
    --trust-remote-code --out aiact_openrag_jina.db

# rebuild from EUR-Lex (idempotent; stages cached; fails loudly on parse drift)
python build.py
```

## Evaluation

Evaluated against the **AI Act Evaluation Benchmark** (Davvetas et al., NCSR
Demokritos) — not a home-grown eval set. See
[eval/RESULTS.md](eval/RESULTS.md) for per-tier F1 on risk classification and
article-retrieval recall@k, alongside a like-for-like reproduction of the
paper's baseline (whole-unit corpus + jina-embeddings-v3), and an
inter-rater agreement study of the benchmark's own labels.

```bash
python eval/run_benchmark.py --task retrieval --corpus ours
python eval/run_benchmark.py --task classify --corpus ours   # needs Ollama
python eval/run_benchmark.py --report
```

## Attribution & license

**No single licence applies to every file** — see [LICENSES.md](LICENSES.md)
for the path-level division (EU legal text under Decision 2011/833/EU reuse,
not relicensed; original corpus structure/metadata/embeddings/docs CC BY
4.0; benchmark data CC BY 4.0; code Apache-2.0) and [NOTICE](NOTICE).

- **Source text**: © European Union, 1998–2026, via
  [EUR-Lex](https://eur-lex.europa.eu/eli/reg/2024/1689/oj). Reuse permitted
  under [Commission Decision 2011/833/EU](https://eur-lex.europa.eu/eli/dec/2011/833/oj);
  reproduction with acknowledgement of the source. The authentic versions of
  EU law are those published in the Official Journal of the European Union.
- **Benchmark**: scenarios and QA pairs from
  [ai-act-evaluation-benchmark](https://github.com/davidath/ai-act-evaluation-benchmark)
  (CC-BY-4.0 data, Apache-2.0 code).

> **This is not legal advice.** This corpus is a retrieval artifact for
> research and engineering. The chunking, tier labels, and metadata are
> derivations with documented rules, not authoritative interpretations.
> Consult the Official Journal text and qualified counsel for compliance
> decisions.

## Citation

If you evaluate against the benchmark used here, cite:

```bibtex
@article{Davvetas2026,
  title   = {AI Act Evaluation Benchmark: An Open, Transparent, and
             Reproducible Evaluation Dataset for NLP and RAG Systems},
  author  = {Athanasios Davvetas and Michael Papademas and Xenia Ziouvelou
             and Vangelis Karkaletsis},
  journal = {arXiv preprint arXiv:2603.09435},
  year    = {2026}
}
```
