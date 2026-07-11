#!/usr/bin/env python
"""One-off: build eval/baseline_emb.npy with a low-memory profile.

run_benchmark.py encodes at batch_size=4 / full 8k context; on a 16 GB
CPU-only box that segfaults (peak eager-attention memory). Same model,
same normalization — batch_size=1 and max_seq_length=4096 (only one of
the 306 units exceeds it, by ~2%). run_benchmark.py picks up the .npy.
"""
import json
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).parent
torch.set_num_threads(max(1, torch.get_num_threads() - 1))

units = json.loads((HERE / "baseline_units.json").read_text(encoding="utf-8"))
from sentence_transformers import SentenceTransformer
model = SentenceTransformer("jinaai/jina-embeddings-v3", trust_remote_code=True)
model.max_seq_length = 4096

out = HERE / "baseline_emb.npy"
tmp = HERE / "_baseline_emb_partial.npy"
done = []
if tmp.exists():
    done = list(np.load(tmp))
    print(f"resuming at {len(done)}/306")

for k, u in enumerate(units):
    if k < len(done):
        continue
    v = model.encode([u["text"]], batch_size=1, normalize_embeddings=True,
                     task="retrieval.passage")[0]
    done.append(np.asarray(v, dtype=np.float32))
    if (k + 1) % 10 == 0 or k == len(units) - 1:
        np.save(tmp, np.asarray(done, dtype=np.float32))
        print(f"{k + 1}/306", flush=True)

mat = np.asarray(done, dtype=np.float32)
assert mat.shape == (306, 1024), mat.shape
np.save(out, mat)
tmp.unlink()
print("saved", out, mat.shape)
