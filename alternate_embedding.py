#!/usr/bin/env python
"""Re-embed the corpus with a different sentence-transformers model.

Produces a copy of the DB with the `embedding` column replaced (and the
meta table updated), so downstream loaders work unchanged.

    python alternate_embedding.py --model jinaai/jina-embeddings-v3 \
        --out aiact_openrag_jina.db
"""

import argparse
import shutil
import sqlite3

import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="aiact_openrag.db")
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--trust-remote-code", action="store_true",
                    help="required for e.g. jina-embeddings-v3")
    args = ap.parse_args()

    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(args.model,
                                trust_remote_code=args.trust_remote_code)

    shutil.copyfile(args.db, args.out)
    con = sqlite3.connect(args.out)
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT chunk_id, chunk_text FROM EmbeddingContent "
                       "ORDER BY chunk_id").fetchall()
    dim = None
    for start in range(0, len(rows), args.batch):
        batch = rows[start:start + args.batch]
        vecs = model.encode([r["chunk_text"] for r in batch],
                            normalize_embeddings=True)
        vecs = np.asarray(vecs, dtype=np.float32)
        dim = vecs.shape[1]
        con.executemany(
            "UPDATE EmbeddingContent SET embedding = ? WHERE chunk_id = ?",
            [(vecs[i].tobytes(), batch[i]["chunk_id"]) for i in range(len(batch))])
        print(f"embedded {min(start + args.batch, len(rows))}/{len(rows)}")
    con.execute("UPDATE meta SET value = ? WHERE key = 'embedding_model'",
                (args.model,))
    con.execute("UPDATE meta SET value = ? WHERE key = 'embedding_dim'",
                (str(dim),))
    con.commit()
    con.close()
    print(f"wrote {args.out} (model={args.model}, dim={dim})")


if __name__ == "__main__":
    main()
