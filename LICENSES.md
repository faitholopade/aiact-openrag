# Licences

**No single licence applies indiscriminately to every file in this
repository.** The material divides into four classes; each file falls into
exactly one. When in doubt, the narrower, more restrictive reading applies.

## 1. EU legal text (not relicensed by this repository)

Applies to: the text of Regulation (EU) 2024/1689 wherever it appears —
`data/aiact_oj.html`, `data/aiact_consolidated*.html`, the `chunk_text`,
`heading`, `chapter`, and `section` contents of `data/chunks.json` and of
the `EmbeddingContent` table in `aiact_openrag.db`, and quotations of the
Regulation in documentation.

- © European Union, 1998–2026, via [EUR-Lex](https://eur-lex.europa.eu/eli/reg/2024/1689/oj).
- Reused under the EUR-Lex / European Commission document-reuse policy and
  [Commission Decision 2011/833/EU](https://eur-lex.europa.eu/eli/dec/2011/833/oj)
  of 12 December 2011 on the reuse of Commission documents, which permits
  reproduction with **acknowledgement of the source**.
- **This repository does not and cannot relicense the EU legal text.** It is
  not covered by the CC BY 4.0 grant in section 2.
- Only the versions of EU law published in the Official Journal of the
  European Union are authentic.

## 2. Original corpus structure, metadata, embeddings, and documentation

Applies to: the chunking scheme and structural arrangement; the derived
metadata columns (`risk_tier`, `regime_bucket`, `obligation_on`,
`date_in_force`, unit identifiers); the BGE-M3 embedding vectors; the
database arrangement of `aiact_openrag.db`; and the dataset documentation
(`README.md`, `docs/`, `eval/RESULTS.md`).

- Licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
- The grant covers the original selection, arrangement, and derived
  annotations — **not** the underlying EU legal text (section 1 controls
  that wherever the two coexist in one file).

## 3. Benchmark data (adapted)

Applies to: `ai-act-evaluation-benchmark/` (scenarios and QA pairs) and
files directly derived from it under `eval/` (task outputs, rating files).

- [AI Act Evaluation Benchmark](https://github.com/davidath/ai-act-evaluation-benchmark),
  Davvetas et al. — data under **CC BY 4.0**, code under Apache-2.0.
- Attribution: Athanasios Davvetas, Michael Papademas, Xenia Ziouvelou,
  Vangelis Karkaletsis, *AI Act Evaluation Benchmark: An Open, Transparent,
  and Reproducible Evaluation Dataset for NLP and RAG Systems*, arXiv
  2603.09435 (2026). Full BibTeX in `README.md`.

## 4. Repository software/code

Applies to: all Python source (`build.py`, `retrieval.py`,
`sqlite_qdrant.py`, `sqlite_zvec.py`, `alternate_embedding.py`, `eval/*.py`,
`tests/*.py`) and build configuration.

- Licensed under the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
