#!/usr/bin/env python
"""Stream aiact_openrag.db into a Qdrant collection.

Reads rows in batches of 1000, skips rows with NULL embeddings, and carries
all metadata columns as the point payload.

    python sqlite_qdrant.py                      # local Qdrant on :6333
    python sqlite_qdrant.py --url http://host:6333 --collection aiact
Environment: QDRANT_URL, QDRANT_API_KEY (see .env.example).
"""

import argparse
import os
import sqlite3

import numpy as np

BATCH = 1000
DIM = 1024

PAYLOAD_COLS = ["celex_id", "content_type", "chapter", "section", "article_num",
                "heading", "heading_level", "chunk_text", "risk_tier", "regime_bucket",
                "obligation_on", "eli_url", "date_in_force"]


def rows_in_batches(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    cur = con.execute(
        f"SELECT chunk_id, embedding, {', '.join(PAYLOAD_COLS)} "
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
    ap.add_argument("--url", default=os.environ.get("QDRANT_URL", "http://localhost:6333"))
    ap.add_argument("--api-key", default=os.environ.get("QDRANT_API_KEY"))
    ap.add_argument("--collection", default="aiact_openrag")
    args = ap.parse_args()

    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, PointStruct, VectorParams

    client = QdrantClient(url=args.url, api_key=args.api_key)
    client.recreate_collection(
        collection_name=args.collection,
        vectors_config=VectorParams(size=DIM, distance=Distance.COSINE),
    )
    total = 0
    for batch in rows_in_batches(args.db):
        points = [
            PointStruct(
                id=r["chunk_id"],
                vector=np.frombuffer(r["embedding"], dtype=np.float32).tolist(),
                payload={c: r[c] for c in PAYLOAD_COLS},
            )
            for r in batch
        ]
        client.upsert(collection_name=args.collection, points=points)
        total += len(points)
        print(f"upserted {total}")
    print(f"done: {total} points in '{args.collection}'")


if __name__ == "__main__":
    main()
