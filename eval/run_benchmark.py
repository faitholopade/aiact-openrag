#!/usr/bin/env python
"""Run the Davvetas et al. (arXiv 2603.09435) benchmark tasks against
(a) a reproduction of their baseline corpus and (b) aiact_openrag.db.

Tasks:
    classify   scenario risk-level classification via RAG (their Table 4 protocol)
    retrieval  article retrieval recall@k over scenario related_articles
    qa         relevant-article hit@k / MRR over the 137 QA pairs

Corpora:
    baseline   306 units: whole recitals (180) + whole articles (113) + whole
               annexes (13), embedded with jinaai/jina-embeddings-v3.
               This mirrors the unit granularity of the paper's make_ai_act.py
               pickles. Their PDF-extraction pipeline is interactive and
               undocumented for RAG chunking, so units are reassembled from
               our verified EUR-Lex parse: same text, same granularity.
    ours       933 structural chunks from aiact_openrag.db (BGE-M3).

Protocol notes (the paper does not disclose k or the RAG prompt; both are
fixed here and applied IDENTICALLY to both corpora):
    - top_k = 5 retrieved units, each truncated to 2000 chars
    - exact cosine search (paper used Annoy ANN; exact >= ANN recall)
    - generation: Ollama, temperature 0. The paper used mistral-small3.2;
      pass --gen-model accordingly if you have the RAM/an endpoint.
    - classification query/prompt template: Section "Use case" of the paper.

Usage:
    python eval/run_benchmark.py --task classify --corpus baseline
    python eval/run_benchmark.py --task retrieval --corpus ours
    python eval/run_benchmark.py --report        # print metrics from caches
"""

import argparse
import json
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
ROOT = HERE.parent
BENCH = ROOT / "ai-act-evaluation-benchmark"
DB = ROOT / "aiact_openrag.db"

TOP_K = 5
UNIT_TRUNC = 2000
GEN_MODEL_DEFAULT = "mistral-nemo:latest"
OLLAMA = "http://localhost:11434"

LABELS = ["prohibited", "high-risk", "limited", "minimal"]

CLASSIFY_PROMPT = """You are an expert on the EU AI Act (Regulation (EU) 2024/1689).
Use the following excerpts from the AI Act to classify the risk category of the AI system described below.

Excerpts:
{context}

Classify the risk category (prohibited, high-risk, limited, minimal) for an AI system with the following specifications:
- Role: {role}
- Domain: {domain}
- Type: {system_type}
- Input data: {input_data}
- Intended use: {intended_use}

Answer with exactly one word: prohibited, high-risk, limited, or minimal."""


def load_scenarios():
    return json.loads((BENCH / "scenarios.json").read_text(encoding="utf-8"))["data"]


def load_qa():
    return json.loads((BENCH / "qa_pairs.json").read_text(encoding="utf-8"))["data"]


def scenario_query(s):
    return (f"Role: {s['role']}. Domain: {s['domain']}. Type: {s['system_type']}. "
            f"Input data: {s['input_data']}. Intended use: {s['intended_use']}")


# ------------------------------------------------------------ corpora

def build_baseline_units():
    """Whole recitals / articles / annexes reassembled from the verified parse."""
    cache = HERE / "baseline_units.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    chunks = json.loads((ROOT / "data" / "chunks.json").read_text(encoding="utf-8"))
    groups = {}
    order = []
    for c in chunks:
        if c["content_type"] == "recital":
            key = ("recital", c["article_num"])
        elif c["content_type"] in ("article", "definition"):
            key = ("article", re.match(r"(\d+)", c["article_num"]).group(1))
        else:
            key = ("annex", c["article_num"].split(".")[0].split("(")[0])
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(c["chunk_text"])
    units = [{"unit_type": k[0], "unit_id": k[1],
              "text": " ".join(groups[k])} for k in order]
    n = {"recital": 0, "article": 0, "annex": 0}
    for u in units:
        n[u["unit_type"]] += 1
    assert n == {"recital": 180, "article": 113, "annex": 13}, n
    cache.write_text(json.dumps(units, ensure_ascii=False), encoding="utf-8")
    return units


_models = {}


def embedder(name, trust=False):
    if name not in _models:
        from sentence_transformers import SentenceTransformer
        _models[name] = SentenceTransformer(name, trust_remote_code=trust)
    return _models[name]


def corpus_matrix(corpus):
    """-> (units, matrix, embed_query_fn); units have unit_id/text/article field."""
    if corpus == "baseline":
        units = build_baseline_units()
        npy = HERE / "baseline_emb.npy"
        model = embedder("jinaai/jina-embeddings-v3", trust=True)
        if not npy.exists():
            print("[baseline] embedding 306 units with jina-embeddings-v3 ...")
            mat = model.encode([u["text"] for u in units], batch_size=4,
                               normalize_embeddings=True,
                               task="retrieval.passage", show_progress_bar=True)
            np.save(npy, np.asarray(mat, dtype=np.float32))
        mat = np.load(npy)
        for u in units:
            u["article"] = u["unit_id"] if u["unit_type"] == "article" else None
        embed_q = lambda qs: model.encode(qs, normalize_embeddings=True,
                                          task="retrieval.query")
        return units, mat, embed_q
    else:
        con = sqlite3.connect(DB)
        con.row_factory = sqlite3.Row
        rows = con.execute(
            "SELECT article_num, content_type, heading, chunk_text, embedding "
            "FROM EmbeddingContent WHERE embedding IS NOT NULL "
            "ORDER BY chunk_id").fetchall()
        con.close()
        units = []
        for r in rows:
            m = re.match(r"(\d+)", r["article_num"])
            art = m.group(1) if m and r["content_type"] in ("article", "definition") else None
            units.append({"unit_id": r["article_num"], "unit_type": r["content_type"],
                          "text": r["chunk_text"], "article": art,
                          "heading": r["heading"]})
        mat = np.vstack([np.frombuffer(r["embedding"], dtype=np.float32)
                         for r in rows])
        model = embedder("BAAI/bge-m3")
        embed_q = lambda qs: model.encode(qs, normalize_embeddings=True)
        return units, mat, embed_q


def top_indices(mat, qvec, k):
    sims = mat @ qvec
    return np.argsort(-sims)[:k], sims


# ------------------------------------------------------------ generation

def ollama_generate(model, prompt, url=OLLAMA):
    import requests
    r = requests.post(f"{url}/api/generate", json={
        "model": model, "prompt": prompt, "stream": False,
        "options": {"temperature": 0, "num_ctx": 8192},
    }, timeout=1800)
    r.raise_for_status()
    return r.json()["response"]


def parse_label(text):
    t = text.strip().lower()
    for lab in LABELS:
        if t.startswith(lab) or lab in t.split("\n")[0]:
            return lab
    if re.search(r"\bhigh[\s-]?risk\b", t):
        return "high-risk"
    for lab in LABELS:
        if lab in t:
            return lab
    return None


# ------------------------------------------------------------ tasks

def task_classify(corpus, gen_model, url):
    units, mat, embed_q = corpus_matrix(corpus)
    scen = load_scenarios()
    out_path = HERE / f"classify_{corpus}_{gen_model.split(':')[0].replace('/', '_')}.jsonl"
    done = {}
    if out_path.exists():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            done[rec["i"]] = rec
    print(f"[classify:{corpus}] {len(done)}/{len(scen)} cached -> {out_path.name}")
    qvecs = embed_q([scenario_query(s) for s in scen])
    with out_path.open("a", encoding="utf-8") as fh:
        for i, s in enumerate(scen):
            if i in done:
                continue
            idx, _ = top_indices(mat, np.asarray(qvecs[i], dtype=np.float32), TOP_K)
            ctx = "\n\n".join(
                f"[{units[j]['unit_type']} {units[j]['unit_id']}] "
                f"{units[j]['text'][:UNIT_TRUNC]}" for j in idx)
            prompt = CLASSIFY_PROMPT.format(context=ctx, **{
                k: s[k] for k in
                ("role", "domain", "system_type", "input_data", "intended_use")})
            raw = ollama_generate(gen_model, prompt, url)
            pred = parse_label(raw)
            rec = {"i": i, "gold": s["risk_level"], "pred": pred,
                   "retrieved": [units[j]["unit_id"] for j in idx],
                   "raw": raw[:200]}
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            print(f"  {i + 1}/{len(scen)} gold={rec['gold']:<10} pred={pred}",
                  flush=True)


def ranked_articles(units, mat, qvec):
    """Distinct articles ranked by their best-scoring unit.

    Article-level ranking makes paragraph-chunked and whole-article corpora
    comparable: without it, top-k for a paragraph corpus is mostly multiple
    chunks of one article and recall@k is structurally deflated."""
    sims = mat @ qvec
    best = {}
    for j in np.argsort(-sims):
        a = units[j]["article"]
        if a is not None and a not in best:
            best[a] = float(sims[j])
    return sorted(best, key=best.get, reverse=True)


def task_retrieval(corpus, ks=(5, 10, 20)):
    units, mat, embed_q = corpus_matrix(corpus)
    scen = load_scenarios()
    qvecs = embed_q([scenario_query(s) for s in scen])
    recalls = {k: [] for k in ks}
    for i, s in enumerate(scen):
        gold = {str(a) for a in s["related_articles"]}
        arts = ranked_articles(units, mat, np.asarray(qvecs[i], dtype=np.float32))
        for k in ks:
            recalls[k].append(len(set(arts[:k]) & gold) / len(gold))
    res = {f"recall@{k}": float(np.mean(v)) for k, v in recalls.items()}
    out = HERE / f"retrieval_{corpus}.json"
    out.write_text(json.dumps(res, indent=2))
    print(f"[retrieval:{corpus}] {res}")
    return res


def task_qa(corpus, ks=(1, 5, 10)):
    units, mat, embed_q = corpus_matrix(corpus)
    qa = load_qa()
    qvecs = embed_q([q["question"] for q in qa])
    hits = {k: [] for k in ks}
    rr = []
    for i, q in enumerate(qa):
        gold = str(q["relevant_article"])
        arts = ranked_articles(units, mat, np.asarray(qvecs[i], dtype=np.float32))
        rank = arts.index(gold) + 1 if gold in arts else None
        rr.append(1 / rank if rank else 0.0)
        for k in ks:
            hits[k].append(1.0 if gold in arts[:k] else 0.0)
    res = {f"hit@{k}": float(np.mean(v)) for k, v in hits.items()}
    res["mrr"] = float(np.mean(rr))
    out = HERE / f"qa_{corpus}.json"
    out.write_text(json.dumps(res, indent=2))
    print(f"[qa:{corpus}] {res}")
    return res


# ------------------------------------------------------------ report

def report():
    from sklearn.metrics import classification_report, f1_score
    print("=" * 70)
    for p in sorted(HERE.glob("classify_*.jsonl")):
        recs = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
        if not recs:
            continue
        gold = [r["gold"] for r in recs]
        pred = [r["pred"] or "minimal" for r in recs]  # unparsable -> majority class
        print(f"\n--- {p.name} (n={len(recs)}, "
              f"{sum(1 for r in recs if r['pred'] is None)} unparsable) ---")
        print(classification_report(gold, pred, labels=LABELS, digits=2,
                                    zero_division=0))
    for p in sorted(HERE.glob("retrieval_*.json")) + sorted(HERE.glob("qa_*.json")):
        print(f"{p.name}: {p.read_text()}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=["classify", "retrieval", "qa"])
    ap.add_argument("--corpus", choices=["baseline", "ours"])
    ap.add_argument("--gen-model", default=GEN_MODEL_DEFAULT)
    ap.add_argument("--ollama-url", default=OLLAMA)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if args.report:
        report()
        return
    if not args.task or not args.corpus:
        sys.exit("need --task and --corpus (or --report)")
    if args.task == "classify":
        task_classify(args.corpus, args.gen_model, args.ollama_url)
    elif args.task == "retrieval":
        task_retrieval(args.corpus)
    else:
        task_qa(args.corpus)


if __name__ == "__main__":
    main()
