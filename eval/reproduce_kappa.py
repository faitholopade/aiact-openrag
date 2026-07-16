#!/usr/bin/env python
"""Independent reproduction of the final-panel agreement numbers.

Recomputes every headline statistic in eval/RESULTS.md § Label agreement
directly from the rating files + published benchmark labels, with its own
Fleiss implementation (not agreement.py's), and asserts the published
values. Also reports llama3.1's missing/unparsable counts by published tier.

Run:  .venv/bin/python eval/reproduce_kappa.py
"""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.metrics import cohen_kappa_score

HERE = Path(__file__).parent
BENCH = HERE.parent / "ai-act-evaluation-benchmark"
LABELS = ["prohibited", "high-risk", "limited", "minimal"]
PANEL = ["claude-fable-5", "mistral-nemo_latest", "qwen2.5_14b"]

EXPECT = {
    "fleiss_3": 0.489, "fleiss_4": 0.552,
    "tier": {"prohibited": 0.784, "high-risk": 0.738,
             "limited": 0.238, "minimal": 0.449},
}


def fleiss(mat):
    n, _ = mat.shape
    r = mat.sum(axis=1)
    assert (r == r[0]).all()
    r = r[0]
    p_bar = (((mat ** 2).sum(axis=1) - r) / (r * (r - 1))).mean()
    p_e = ((mat.sum(axis=0) / (n * r)) ** 2).sum()
    return (p_bar - p_e) / (1 - p_e)


def main():
    scen = json.loads((BENCH / "scenarios.json").read_text(encoding="utf-8"))["data"]
    gold = [s["risk_level"] for s in scen]
    raters = {}
    for name in PANEL:
        preds = {}
        for line in (HERE / f"ratings_{name}.jsonl").read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            preds[rec["i"]] = rec["pred"]
        assert len(preds) == len(scen) and all(preds.get(i) for i in range(len(scen))), \
            f"{name}: incomplete ratings"
        raters[name] = [preds[i] for i in range(len(scen))]

    cols = list(raters.values())
    def matrix(series):
        m = np.zeros((len(scen), len(LABELS)), dtype=int)
        for s in series:
            for i, lab in enumerate(s):
                m[i, LABELS.index(lab)] += 1
        return m

    k3 = fleiss(matrix(cols))
    k4 = fleiss(matrix(cols + [gold]))
    print(f"Fleiss 3 raters:        {k3:.3f} (expect {EXPECT['fleiss_3']})")
    print(f"Fleiss raters + label:  {k4:.3f} (expect {EXPECT['fleiss_4']})")
    assert abs(k3 - EXPECT["fleiss_3"]) < 0.0015 and abs(k4 - EXPECT["fleiss_4"]) < 0.0015

    print("\npairwise Cohen (rater x published label):")
    for name, s in raters.items():
        print(f"  {name:<22} {cohen_kappa_score(s, gold):.3f}")

    print("\nper-tier one-vs-rest Fleiss (raters + published label):")
    for lab in LABELS:
        bins = [[x == lab for x in s] for s in cols + [gold]]
        m = np.zeros((len(scen), 2), dtype=int)
        for s in bins:
            for i, v in enumerate(s):
                m[i, 0 if v else 1] += 1
        kf = fleiss(m)
        print(f"  {lab:<12} {kf:.3f} (expect {EXPECT['tier'][lab]})")
        assert abs(kf - EXPECT["tier"][lab]) < 0.0015, lab

    # llama3.1 missingness by published tier
    nulls = Counter()
    for line in (HERE / "ratings_llama3.1_latest.jsonl").read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["pred"] is None:
            nulls[gold[rec["i"]]] += 1
    total = sum(nulls.values())
    support = Counter(gold)
    print(f"\nllama3.1 missing/unparsable: {total}/339, by published tier:")
    for lab in LABELS:
        print(f"  {lab:<12} {nulls[lab]:>3} of {support[lab]}")

    print("\nREPRODUCED — all published agreement numbers verified")


if __name__ == "__main__":
    main()
