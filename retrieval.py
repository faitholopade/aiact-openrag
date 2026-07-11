#!/usr/bin/env python
"""Query aiact_openrag.db with cosine similarity over the stored embeddings.

Usage:
    python retrieval.py "is emotion recognition at work prohibited?" [-k 8]
    python retrieval.py --tier high "credit scoring"     # filter by risk_tier

The decode path for the embedding BLOB is exactly:
    np.frombuffer(row["embedding"], dtype=np.float32)
"""

import argparse
import sqlite3

import numpy as np

DB = "aiact_openrag.db"
MODEL = "BAAI/bge-m3"


def load_corpus(db_path=DB, tier=None, content_type=None):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    sql = ("SELECT chunk_id, article_num, content_type, heading, chunk_text, "
           "risk_tier, obligation_on, eli_url, embedding FROM EmbeddingContent "
           "WHERE embedding IS NOT NULL")
    args = []
    if tier:
        sql += " AND risk_tier = ?"
        args.append(tier)
    if content_type:
        sql += " AND content_type = ?"
        args.append(content_type)
    rows = con.execute(sql, args).fetchall()
    con.close()
    if not rows:
        raise SystemExit("no rows matched (or embeddings missing)")
    mat = np.vstack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows])
    return rows, mat


def search(query, k=8, tier=None, content_type=None, db_path=DB):
    from sentence_transformers import SentenceTransformer
    rows, mat = load_corpus(db_path, tier, content_type)
    q = SentenceTransformer(MODEL).encode([query], normalize_embeddings=True)[0]
    norms = np.linalg.norm(mat, axis=1) * np.linalg.norm(q)
    sims = (mat @ q) / np.where(norms == 0, 1, norms)
    order = np.argsort(-sims)[:k]
    return [(float(sims[i]), rows[i]) for i in order]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("-k", type=int, default=8)
    ap.add_argument("--tier", choices=["prohibited", "high", "limited", "minimal"])
    ap.add_argument("--type", dest="content_type",
                    choices=["recital", "article", "annex", "definition"])
    ap.add_argument("--db", default=DB)
    args = ap.parse_args()
    for sim, r in search(args.query, args.k, args.tier, args.content_type, args.db):
        print(f"{sim:.3f}  {r['article_num']:<18} [{r['risk_tier'] or '-'}] "
              f"{r['heading']}")
        print(f"       {r['chunk_text'][:180]}")
        print(f"       {r['eli_url']}")


if __name__ == "__main__":
    main()
