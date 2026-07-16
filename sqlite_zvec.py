#!/usr/bin/env python
"""Stream aiact_openrag.db into a local zvec collection (in-process vector DB).

Reads rows in batches of 1000, skips rows with NULL embeddings.

    python sqlite_zvec.py --path ./zvec_aiact
"""

import argparse
import sqlite3

import numpy as np

BATCH = 1000
DIM = 1024

FIELD_COLS = ["celex_id", "content_type", "chapter", "section", "article_num",
              "heading", "chunk_text", "risk_tier", "regime_bucket", "obligation_on",
              "eli_url", "date_in_force"]


def rows_in_batches(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    cur = con.execute(
        f"SELECT chunk_id, embedding, {', '.join(FIELD_COLS)} "
        "FROM EmbeddingContent WHERE embedding IS NOT NULL ORDER BY chunk_id")
    while True:
        batch = cur.fetchmany(BATCH)
        if not batch:
            break
        yield batch
    con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="aiact_openrag.db")
    ap.add_argument("--path", default="./zvec_aiact")
    args = ap.parse_args()

    import zvec

    schema = zvec.CollectionSchema(
        name="aiact_openrag",
        vectors=zvec.VectorSchema("embedding", zvec.DataType.VECTOR_FP32, DIM),
        fields=[zvec.FieldSchema(c, zvec.DataType.STRING) for c in FIELD_COLS],
    )
    collection = zvec.create_and_open(path=args.path, schema=schema)
    total = 0
    for batch in rows_in_batches(args.db):
        docs = [
            zvec.Doc(
                id=str(r["chunk_id"]),
                vectors={"embedding":
                         np.frombuffer(r["embedding"], dtype=np.float32).tolist()},
                fields={c: (r[c] if r[c] is not None else "") for c in FIELD_COLS},
            )
            for r in batch
        ]
        collection.insert(docs)
        total += len(docs)
        print(f"inserted {total}")
    print(f"done: {total} docs at {args.path}")


if __name__ == "__main__":
    main()
