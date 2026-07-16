#!/usr/bin/env python
"""Regression tests for derived labels (docs/label-audit.md).

Run:  .venv/bin/python tests/test_labels.py
Exit code 0 and a PASS line on success; first failing assertion otherwise.
Tests run against data/chunks.json + derive(), i.e. what stage_db would
write — no DB or embeddings needed.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import build  # noqa: E402

CHECKS = 0


def check(cond, msg):
    global CHECKS
    CHECKS += 1
    assert cond, msg


def by_num(chunks):
    out = {}
    for c in chunks:
        out.setdefault(c["article_num"], []).append(c)
    return out


def main():
    chunks = json.loads((ROOT / "data" / "chunks.json").read_text(encoding="utf-8"))
    build.derive(chunks)
    idx = by_num(chunks)

    def one(num, field):
        vals = {c[field] for c in idx[num]}
        check(len(vals) == 1, f"{num}: split parts disagree on {field}: {vals}")
        return vals.pop()

    # ---------------- obligation_on regressions (audit Part 3)
    EXPECT_PROVIDER = ["21(1)", "21(2)", "50(1)", "50(2)", "53(1)",
                       "54(1)", "54(2)", "55(1)", "55(2)",
                       # sentence-initial subject with descriptor commas
                       "18(3)", "19(2)",
                       # "That initial provider shall closely cooperate…"
                       "25(2)",
                       # providers mirror of Art 54(1)/(2) for high-risk
                       "22(1)", "22(2)",
                       # provider duty in the final ';'-segment
                       "36(8)",
                       # liability/status provisions addressed to providers
                       "57(12)", "60(9)", "111(3)",
                       # "Providers may request reassessment…" (52(5), same
                       # shape as 55(2)'s "may rely")
                       "52(5)",
                       # enum role co-obligated with a non-enum party (third
                       # party / representative) still tags the enum role
                       "25(4)", "91(5)", "92(5)", "82(2)",
                       # "Where providers do not comply…, they shall justify"
                       "41(5)",
                       # ", the relevant provider shall notify…"
                       "52(1)",
                       # right expressly conferred on (downstream) providers
                       "89(2)"]
    EXPECT_DEPLOYER = ["27(1)", "27(2)", "27(3)", "27(4)", "50(3)", "50(4)",
                       # "…, that deployer shall ensure…"
                       "26(4)",
                       # subject descriptor lists authorities/institutions
                       "26(8)"]
    EXPECT_NULL = ["21(3)", "27(5)", "53(5)", "53(6)", "53(7)",
                   "54(3)", "54(4)", "54(5)", "55(3)",
                   # multi-role subject ("Providers and deployers ... shall")
                   "4",
                   # subject is "the obligations", providers only post-modal
                   "53(2)",
                   # authority-/Commission-bound paragraphs of Art 5
                   "5(4)", "5(6)", "5(7)",
                   # role in leading clause; operative subject is the
                   # authority ("it may") / the Commission
                   "76(3)", "93(3)",
                   # savings clause, no obligation imposed
                   "26(3)",
                   # authority-bound; trailing provider permission (override)
                   "57(7)",
                   # "For providers…, the aspects/the obligation/this
                   # adherence…" — prepositional scope, not a subject
                   "9(10)", "17(4)", "56(7)",
                   # passive beneficiary: "providers shall be directed…"
                   "58(3)",
                   # "they" = the authorities, deployers only mid-clause
                   "75(2)"]
    for num in EXPECT_PROVIDER:
        got = one(num, "obligation_on")
        check(got == "provider", f"{num}: obligation_on={got!r}, want provider")
    for num in EXPECT_DEPLOYER:
        got = one(num, "obligation_on")
        check(got == "deployer", f"{num}: obligation_on={got!r}, want deployer")
    for num in EXPECT_NULL:
        got = one(num, "obligation_on")
        check(got is None, f"{num}: obligation_on={got!r}, want NULL")
    # title-rule articles that remain correct on textual grounds
    for num, want in [("16", "provider"), ("23(1)", "importer"),
                      ("24(1)", "distributor"), ("26(1)", "deployer"),
                      ("53(4)", "provider")]:
        got = one(num, "obligation_on")
        check(got == want, f"{num}: obligation_on={got!r}, want {want}")
    # never on non-article chunks
    check(all(c["obligation_on"] is None for c in chunks
              if c["content_type"] != "article"),
          "obligation_on set on a non-article chunk")

    # ---------------- risk_tier regressions (audit Part 2)
    check(one("5(1)", "risk_tier") == "prohibited", "5(1) must be prohibited")
    for num in ["5(2)", "5(3)", "5(8)"]:
        check(one(num, "risk_tier") is None, f"{num} must be NULL (exception machinery)")
    check(one("6(1)", "risk_tier") == "high", "6(1) must be high")
    check(one("6(2)", "risk_tier") == "high", "6(2) must be high")
    check(one("6(3)", "risk_tier") is None,
          "6(3) must be NULL — it states when a system is NOT high-risk")
    for num in ["7(1)", "9(1)", "16", "43(1)", "49(1)"]:
        check(one(num, "risk_tier") is None, f"{num} must be NULL (regime machinery)")
    check(one("Annex III.4(a)", "risk_tier") == "high", "Annex III points are high")
    check(one("Annex I.1", "risk_tier") is None,
          "Annex I must be NULL — 6(1) needs BOTH Annex I coverage AND "
          "third-party conformity assessment")
    check(one("Annex II", "risk_tier") is None,
          "Annex II must be NULL — offence list inside the 5(1)(h)(iii) exception")
    check(one("50(1)", "risk_tier") is None, "Art 50 is not an exclusive tier")
    check(one("95(1)", "risk_tier") is None, "Art 95 is not a minimal classification")
    tiers = {c["risk_tier"] for c in chunks if c["risk_tier"]}
    check(tiers == {"prohibited", "high"},
          f"only prohibited/high may be assigned, got {tiers}")

    # ---------------- regime_bucket
    for num, want in [("5(1)", "prohibited-practices"), ("5(7)", "prohibited-practices"),
                      ("Annex II", "prohibited-practices"),
                      ("6(3)", "high-risk"), ("16", "high-risk"),
                      ("Annex I.1", "high-risk"), ("Annex IV", "high-risk"),
                      ("50(1)", "transparency"), ("53(1)", "gpai"),
                      ("Annex XI", "gpai"), ("95(1)", "voluntary-codes"),
                      ("recital 1", None), ("3(1)", None), ("1(1)", None),
                      ("78(1)", None), ("Annex X.1", None)]:
        if num in idx:
            got = one(num, "regime_bucket")
            check(got == want, f"{num}: regime_bucket={got!r}, want {want!r}")

    # ---------------- date_in_force (audit Part 5)
    check(one("6(1)", "date_in_force") == "2027-08-02", "6(1) applies 2027-08-02")
    check(one("Annex I.1", "date_in_force") is None,
          "Annex I date must be NULL (Art 6(1)-route timing is interpretive)")
    check(one("5(1)", "date_in_force") == "2025-02-02", "Ch II applies 2025-02-02")
    check(one("53(1)", "date_in_force") == "2025-08-02", "Ch V applies 2025-08-02")
    check(all(c["date_in_force"] is None for c in chunks
              if c["content_type"] == "recital"), "recitals have no application date")

    # ---------------- Annex III fixture (audit Part 4)
    expected = {"Annex III"}
    for n, letters in build.ANNEX_III_FIXTURE.items():
        expected.add(f"Annex III.{n}")
        expected.update(f"Annex III.{n}({l})" for l in letters)
    got = {c["article_num"] for c in chunks
           if c["article_num"].startswith("Annex III")}
    check(got == expected,
          f"Annex III drift: missing={sorted(expected - got)} "
          f"unexpected={sorted(got - expected)}")

    print(f"PASS — {CHECKS} label assertions")


if __name__ == "__main__":
    main()
