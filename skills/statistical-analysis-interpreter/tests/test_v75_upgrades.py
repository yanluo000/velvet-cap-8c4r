#!/usr/bin/env python3
"""Targeted v7.5.0 upgrades & UCI-pattern regression suite for statistical-analysis-interpreter."""

from __future__ import annotations

import json
import math
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "stats_engine.py"


def run_eng(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(ENGINE), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
    )


class TestStatsV75Upgrades(unittest.TestCase):
    def test_01_iris_simpson_paradox_wine_int_group_and_png_charts(self) -> None:
        """Iris-style Simpson's Paradox + Wine-style integer cultivar (1,2,3) + SQLite PRAGMA + 300-DPI PNG suite."""
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, wk, out = root / "in", root / "work", root / "out"
            inp.mkdir()

            # Build synthetic dataset with:
            # - integer cultivar 1,2,3 (Wine-style)
            # - Simpson's Paradox between x and y (negative overall, strongly positive within each cultivar)
            # - surrogate row_id masking 1 feature-duplicate row
            rows = []
            rid = 1
            for grp, x0, y0 in ((1, 1.0, 10.0), (2, 5.0, 5.0), (3, 9.0, 1.0)):
                for i in range(15):
                    xv = round(x0 + i * 0.18, 4)
                    yv = round(y0 + i * 0.35 + ((i % 3) - 1) * 0.08, 4)
                    rows.append((rid, grp, xv, yv))
                    rid += 1
            # Duplicate the last feature row with a fresh surrogate row_id
            rows.append((rid, rows[-1][1], rows[-1][2], rows[-1][3]))

            csv_lines = ["row_id,cultivar,x_cm,y_cm"] + [f"{a},{b},{c},{d}" for a, b, c, d in rows]
            (inp / "data.csv").write_text("\n".join(csv_lines) + "\n", encoding="utf-8")

            con = sqlite3.connect(inp / "data.sqlite")
            con.execute("CREATE TABLE specimens (row_id INTEGER PRIMARY KEY, cultivar INTEGER, x_cm REAL, y_cm REAL)")
            con.executemany("INSERT INTO specimens VALUES (?, ?, ?, ?)", rows)
            con.commit()
            con.close()

            (inp / "case.json").write_text(json.dumps({"case_id": "V75_IRIS_WINE"}), encoding="utf-8")
            r_init = run_eng("init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wk), "--output", str(out))
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)

            prof = json.loads((wk / "data-profile.json").read_text(encoding="utf-8"))
            csv_p = next(p for p in prof["profiles"] if p["source_rel"] == "data.csv")
            sql_p = next(p for p in prof["profiles"] if p["source_rel"] == "data.sqlite")
            self.assertEqual(csv_p["feature_duplicate_rows"], 1)
            self.assertTrue(len(sql_p.get("sqlite_schema", [])) == 4)
            cult_col = next(c for c in csv_p["columns"] if c["column"] == "cultivar")
            self.assertTrue(cult_col["low_cardinality_int_group"])

            # Starter spec MUST detect integer cultivar as categorical group for multi_group_comparison
            starter = json.loads((wk / "stats-spec.starter.json").read_text(encoding="utf-8"))
            self.assertTrue(any(a["analysis_type"] == "multi_group_comparison" and a["group_col"] == "cultivar" for a in starter["analyses"]))

            spec = {
                "case_id": "V75_IRIS_WINE",
                "study_design": "observational_dataset",
                "dataset_provenance_notes": "Synthetic multi-cultivar measurements with CSV and SQLite mirror.",
                "executive_summary": "Across three integer-coded cultivars (n=46), y_cm differs markedly by cultivar, while x_cm vs y_cm exhibits Simpson's Paradox (negative pooled correlation reversing to positive within every cultivar).",
                "manual_confirmation_items": ["Confirm whether the feature-duplicate record row_id=46 is a true replicate."],
                "cleaning_rules": [{"rule_id": "CR1", "target": "all", "policy": "Retain full sample with duplicate & IQR sensitivity.", "rationale": "Transparency."}],
                "analyses": [
                    {"analysis_id": "T1", "analysis_type": "descriptive_table", "source_rel": "data.csv", "reported_n": 46, "units": {"x_cm": "cm", "y_cm": "cm"}},
                    {"analysis_id": "CM1", "analysis_type": "corr_matrix", "source_rel": "data.csv", "group_col": "cultivar", "reported_n": 46},
                    {"analysis_id": "MG1", "analysis_type": "multi_group_comparison", "source_rel": "data.csv", "group_col": "cultivar", "y_col": "y_cm", "practical_threshold": 1.0, "reported_n": 46, "units": {"y_cm": "cm"}},
                    {"analysis_id": "OLS1", "analysis_type": "ols_regression", "source_rel": "data.csv", "y_col": "y_cm", "x_cols": ["x_cm"], "reported_n": 46},
                ],
                "interpretations": [
                    {"claim_id": "CL1", "analysis_id": "MG1", "conclusion": "Cultivar strata show large separation in y_cm with Holm-adjusted Dunn and Welch post-hoc confirmation."},
                    {"claim_id": "CL2", "analysis_id": "CM1", "conclusion": "Pooled correlation between x_cm and y_cm is negative due to confounding by cultivar, reversing to positive within each cultivar."},
                ],
                "exceptions": [],
                "contract_fields": {},
            }
            (wk / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
            r_bld = run_eng("build", "--spec", str(wk / "spec.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(wk / "material-index.json"), "--work", str(wk), "--output", str(out), "--strict")
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertIn("Simpson's Paradox", res["summary"])
            self.assertIn("population parameters", res["ci_interpretation_note"])
            self.assertTrue(len(res["manual_confirmation_items"]) >= 2)
            self.assertTrue(len(res["chart_selection_rationale"]) >= 3)

            # Verify Simpson's Paradox detected in CM1
            cm1 = next(r for r in res["statistical_results"] if r["analysis_id"] == "CM1")
            self.assertTrue(len(cm1["simpson_paradox_flags"]) >= 1)

            # Verify Dunn post-hoc & Olkin-Finn CI & non-crashing practical_threshold on MG1
            mg1 = next(r for r in res["statistical_results"] if r["analysis_id"] == "MG1")
            self.assertEqual(mg1["status"], "ok")
            self.assertIsNotNone(mg1["pairwise_posthoc"][0].get("p_dunn_holm"))
            self.assertIsNotNone(mg1["one_way_anova"]["eta_squared_ci95"])

            # Verify Cook's D & R^2 CI on OLS1
            ols1 = next(r for r in res["statistical_results"] if r["analysis_id"] == "OLS1")
            self.assertIsNotNone(ols1.get("cooks_distance"))
            self.assertIsNotNone(ols1.get("r_squared_ci95"))

            # Verify real runtime provenance + RNG seeds
            prov = json.loads((out / "data-provenance-audit.json").read_text(encoding="utf-8"))
            self.assertIn("python", prov["runtime_versions"])
            self.assertEqual(prov["rng_seeds"]["bootstrap_hedges_g"], 1729)

            # Verify PNG diagnostic charts + contact sheet if matplotlib installed
            try:
                import matplotlib  # noqa: F401
                has_mpl = True
            except ImportError:
                has_mpl = False
            if has_mpl:
                self.assertTrue((out / "diag_MG1_groups.png").is_file())
                self.assertTrue((out / "diag_CM1_corr_heatmap.png").is_file())
                self.assertTrue((out / "diag_OLS1_residuals.png").is_file())
                self.assertTrue((out / "diagnostic_overview.png").is_file())

            # Verify reproduce_stats.py passes cleanly
            rr = subprocess.run([sys.executable, "-B", str(out / "reproduce_stats.py"), str(inp), str(out / "repro")], capture_output=True, text=True)
            self.assertEqual(rr.returncode, 0, rr.stdout + rr.stderr)

    def test_02_concrete_where_derive_log_age_and_wilcoxon(self) -> None:
        """Concrete-style nonlinear log(Age) derive + where subset filter + paired Wilcoxon signed-rank."""
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, wk, out = root / "in", root / "work", root / "out"
            inp.mkdir()

            ages = [3, 7, 14, 28, 56, 90, 180, 365] * 4
            lines = ["Age,Cement,Strength,Before,After"]
            for idx, age in enumerate(ages):
                cem = 200 + ((idx * 3 + idx // 8) % 8) * 35
                strength = round(10.0 + 9.5 * math.log(age) + 0.04 * cem + ((idx % 5) - 2) * 0.4, 3)
                bef = round(20.0 + idx * 0.5, 3)
                aft = round(bef + 2.5 + (idx % 3) * 0.4, 3)
                lines.append(f"{age},{cem},{strength},{bef},{aft}")
            (inp / "concrete.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
            (inp / "case.json").write_text(json.dumps({"case_id": "V75_CONCRETE"}), encoding="utf-8")

            self.assertEqual(run_eng("init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wk), "--output", str(out)).returncode, 0)
            spec = {
                "case_id": "V75_CONCRETE",
                "study_design": "observational_dataset",
                "dataset_provenance_notes": "Concrete strength age nonlinearity test.",
                "cleaning_rules": [{"rule_id": "CR1", "target": "all", "policy": "Complete-case with log(Age) sensitivity.", "rationale": "Nonlinearity."}],
                "analyses": [
                    {"analysis_id": "OLS_LIN", "analysis_type": "ols_regression", "source_rel": "concrete.csv", "y_col": "Strength", "x_cols": ["Age", "Cement"], "reported_n": len(ages)},
                    {
                        "analysis_id": "OLS_LOG", "analysis_type": "ols_regression", "source_rel": "concrete.csv",
                        "derive": [{"name": "log_age", "expr": "log(Age)"}],
                        "y_col": "Strength", "x_cols": ["log_age", "Cement"], "reported_n": len(ages),
                    },
                    {
                        "analysis_id": "SUB_28", "analysis_type": "correlation", "source_rel": "concrete.csv",
                        "where": "Age >= 28", "x_col": "Cement", "y_col": "Strength", "reported_n": len(ages),
                    },
                    {"analysis_id": "P1", "analysis_type": "paired_t", "source_rel": "concrete.csv", "x_col": "Before", "y_col": "After", "reported_n": len(ages)},
                ],
                "interpretations": [
                    {"claim_id": "CL1", "analysis_id": "OLS_LOG", "conclusion": "Log-transforming Age substantially increases explained variance relative to raw linear Age."},
                ],
                "exceptions": [],
                "contract_fields": {},
            }
            (wk / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
            r_bld = run_eng("build", "--spec", str(wk / "spec.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(wk / "material-index.json"), "--work", str(wk), "--output", str(out), "--strict")
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            r_lin = next(r for r in res["statistical_results"] if r["analysis_id"] == "OLS_LIN")
            r_log = next(r for r in res["statistical_results"] if r["analysis_id"] == "OLS_LOG")
            r_sub = next(r for r in res["statistical_results"] if r["analysis_id"] == "SUB_28")
            r_p1 = next(r for r in res["statistical_results"] if r["analysis_id"] == "P1")
            self.assertGreater(r_log["r_squared"], r_lin["r_squared"] + 0.15)
            self.assertEqual(r_sub["n_included"], 20)
            self.assertTrue(r_sub["rows_reconciled"])
            self.assertIsNotNone(r_p1.get("wilcoxon_signed_rank"))
            self.assertLess(r_p1["wilcoxon_signed_rank"]["p_value"], 0.001)


if __name__ == "__main__":
    unittest.main(verbosity=2)
