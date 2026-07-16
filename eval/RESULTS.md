# Evaluation results

Evaluated against the **AI Act Evaluation Benchmark** (Davvetas et al., arXiv
2603.09435): 339 risk-classification scenarios (70 prohibited / 86 high-risk /
84 limited / 99 minimal) and 137 QA pairs, each labelled with the relevant
article(s).

Two corpora, identical protocol:

| | units | embedding |
|---|---|---|
| **baseline** | 306 whole units — 180 recitals, 113 articles, 13 annexes (the paper's granularity, reassembled from our verified EUR-Lex parse) | jina-embeddings-v3 |
| **ours** | 933 structural chunks from `aiact_openrag.db` | BGE-M3 |

Protocol notes (the paper does not disclose k or the RAG prompt; both fixed
here and applied identically to both corpora): top-5 retrieved units truncated
to 2000 chars, exact cosine search, generation with `mistral-nemo` (12B, Q4)
at temperature 0 via Ollama. Retrieval metrics rank **distinct articles by
their best-scoring unit**, so paragraph-chunked and whole-article corpora are
directly comparable. Baseline units were embedded at `max_seq_length=4096`
(one unit of 306 exceeds this, by ~2%).

Reproduce:

```bash
python eval/run_benchmark.py --task retrieval --corpus ours    # and: baseline
python eval/run_benchmark.py --task qa        --corpus ours
python eval/run_benchmark.py --task classify  --corpus ours    # needs Ollama
python eval/run_benchmark.py --report
python eval/agreement.py --analyze
```

## Article retrieval (339 scenarios, gold = `related_articles`)

| recall@k | baseline | ours |
|---|---|---|
| @5 | **0.169** | 0.154 |
| @10 | 0.285 | **0.303** |
| @20 | 0.449 | **0.541** |

## QA article retrieval (137 questions, gold = `relevant_article`)

| metric | baseline | ours |
|---|---|---|
| hit@1 | **0.628** | 0.591 |
| hit@5 | 0.876 | **0.891** |
| hit@10 | 0.898 | **0.927** |
| MRR | **0.733** | 0.723 |

The two corpora are close at the very top of the ranking; the structural
corpus pulls ahead as k grows (+9 points recall@20, +3 points hit@10).
Scenario queries name several related articles at once (median 5), so top-5
recall is structurally capped for every system; the k=20 gap is the cleaner
granularity signal.

## Risk classification via RAG (339 scenarios)

`mistral-nemo`, temperature 0, top-5 retrieved units as context, 0 unparsable
answers on either corpus.

| | baseline | ours |
|---|---|---|
| accuracy | **0.70** | 0.68 |
| macro F1 | **0.70** | 0.68 |

Per-tier F1:

| tier | baseline | ours |
|---|---|---|
| prohibited | **0.86** | 0.77 |
| high-risk | 0.77 | 0.77 |
| limited | 0.59 | **0.62** |
| minimal | 0.57 | 0.56 |

The two corpora are within 2 points of each other overall — classification is
dominated by the generator, not the chunking. Both show the same per-tier
shape: strong on prohibited/high-risk, weak on limited/minimal. On both
corpora "minimal" has high precision (0.93–0.95) but ~0.40 recall — the model
pushes borderline minimal scenarios up into "limited" (recall 0.68–0.74 there,
at ~0.52 precision). That is exactly the limited/minimal boundary where
the label-agreement study below finds inter-model agreement collapses —
consistent with ambiguity or noise in the labels there, though shared model
difficulty cannot be excluded — so the limited/minimal per-tier scores
should not be read as a pure retrieval-quality signal.

## Label agreement

Hypothesis under test (exploratory): the published minimal/limited F1 floor
(~0.45) reflects **noise or ambiguity in the benchmark labels** rather than
system failure. If independent models cannot agree with each other on a
tier, a low score on that tier is at least partly measuring the labels, not
only the system.

**Where the labels come from.** The benchmark's scenario/label pairs were
produced through the benchmark's own LLM pipeline: gpt-oss-120b generates
each scenario under a human-authored, tier-specific prompt grounded in the
relevant articles (e.g. "generate scenarios that violate the prohibited
risk-level, based only on the provided Article 5 context"), and the
`risk_level` label is inherited from which prompt produced the scenario.
The labels are generation targets under human-authored tier definitions —
not independently human-validated legal classifications of each scenario.

**Panel.** Three models from three families — **mistral-nemo** (Mistral,
12B, Q4, local), **qwen2.5:14b** (Alibaba, local), **claude-fable-5**
(Anthropic). Each classified all 339 scenarios independently: zero-shot, no
retrieval, no context shared between raters, temperature 0, the paper's own
field template. All 339 items are complete for all three raters.

**Provenance of the rating files** (verified against git history,
predictions compared by content digest): the claude-fable-5 and mistral-nemo
ratings are **reused from the pre-existing agreement run** committed
2026-07-11 (`5438ef7`) — their predictions are unchanged, byte-for-byte,
in every commit since; nothing was regenerated or edited. The qwen2.5:14b
ratings were **generated fresh on 2026-07-14** for this panel (first commit
`d574a98`), replacing mistral-7B from the earlier panel (mistral-nemo and
mistral-7B share a family; qwen restores three-family independence). The
earlier panel's full output is retained in
[`agreement_report.txt`](agreement_report.txt).

**llama3.1:8b was run and excluded — for missingness, not for its result.**
It returned no usable answer on 52/339 scenarios (refusals: "I can't
provide…"). By published tier, the missing items are: prohibited **49 of
70**, high-risk 3 of 86, limited 0, minimal 0. Missingness this non-random
deletes most of one tier from every listwise statistic, which is why the
rater is unusable; its agreement result was never the reason. The rating
file (`ratings_llama3.1_latest.jsonl`) and the sensitivity report including
it (`agreement_report_3local.txt`) are both retained.

Every number below is independently reproduced from the rating files by
[`reproduce_kappa.py`](reproduce_kappa.py) (own Fleiss implementation,
asserts these values):

| | Fleiss κ |
|---|---|
| 3 model raters | 0.489 |
| raters + published label | 0.552 |

Cohen's κ, each rater vs the published label: qwen2.5 0.682,
claude-fable-5 0.595, mistral-nemo 0.570.

Per-tier one-vs-rest κ (raters + published label), alongside the RAG
classification **F1** from the section above (note: F1, not recall):

| tier | Fleiss κ | RAG F1 (baseline / ours) |
|---|---|---|
| prohibited | 0.784 | 0.86 / 0.77 |
| high-risk | 0.738 | 0.77 / 0.77 |
| limited | **0.238** | 0.59 / 0.62 |
| minimal | 0.449 | 0.57 / 0.56 |

**Conclusion.** Agreement was substantially lower for limited and minimal
(κ 0.238, 0.449) than for prohibited and high-risk (κ 0.784, 0.738). This
is consistent with ambiguity or noise at the limited/minimal boundary —
essentially, whether an Article 50 transparency duty makes a system
"limited" rather than "minimal" — and it means the limited/minimal per-tier
F1 scores should not be interpreted as pure retrieval-quality measures, on
this or any system evaluated against these labels. The experiment does
**not** establish that benchmark label noise, rather than shared model
difficulty on a genuinely hard boundary, is the sole cause: the raters are
themselves LLMs, and the two low-agreement tiers are also the two
low-F1 tiers for the RAG systems, so the label-noise hypothesis is
supported only as an exploratory finding with substantial caveats. Note
also that the tier orderings are not identical between the two columns
(by κ, minimal > limited; by F1 they are within noise of each other), so
the correspondence is a coarse two-group pattern, not a rank match.

## Files

| file | what |
|---|---|
| `run_benchmark.py` | task runner (retrieval / qa / classify), per-item cached |
| `agreement.py` | rater runner + κ analysis |
| `baseline_units.json`, `baseline_emb.npy` | reproduced baseline corpus |
| `retrieval_*.json`, `qa_*.json`, `classify_*.jsonl` | task outputs |
| `ratings_*.jsonl` | zero-shot rater outputs (agreement study) |
| `agreement_report_panel.txt` | κ analysis, final 3-family panel |
| `reproduce_kappa.py` | independent recomputation of the panel numbers (asserts them) |
| `agreement_report_3local.txt` | κ analysis incl. llama3.1 (excluded rater, kept for the record) |
| `agreement_report.txt` | κ analysis, earlier panel (mistral-7B) |
