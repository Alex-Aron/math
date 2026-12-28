#!/usr/bin/env python3
"""Unit tests for scripts/report_ppa.py."""

import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

import report_ppa

ADD = {"a": "input logic<8>", "b": "input logic<8>", "cin": "input logic", "sum": "output logic<8>", "cout": "output logic"}
MUL = {"a": "input logic<8>", "b": "input logic<8>", "p": "output logic<16>"}
FP = {"a": "input logic<16>", "b": "input logic<16>", "o_result": "output logic<16>"}


def report_of(cases, **extra):
    return {"format_version": 1, "revision": "b48264314aea", "working_tree_dirty": True, "rtl_sha256": "5f8a4f4a1ab2",
            "veryl_version": "veryl 0.23.0", "synth_settings": {"library": "sky130", "clock_freq": 100.0, "activity": 0.1},
            "timeout_seconds": 120, "cases": cases, **extra}


def case_of(top, module, params, ports, category="combinational", area=100.0, delay=1.0, power_mw=0.01,
            cells=10, ffs=0, exit_code=0, status="ok", overrides=None):
    return {"top": top, "module": module, "parameters": params, "ports": ports, "category": category,
            "exit_code": exit_code, "status": status, "raw_report": f"raw/missing_{top}.json",
            "stderr": f"raw/missing_{top}.stderr", "report": {
                "format_version": 1, "top": top, "library": "sky130", "status": "ok", "cells": cells, "ffs": ffs,
                "area": {"total": area}, "timing": {"delay_ns": delay},
                "power": {"total_mw": power_mw, "clock_freq_mhz": 100.0, "activity": 0.1}, **(overrides or {}),
            }}


def run_cli(obj, out_dir):
    path = out_dir.parent / "report.json"
    path.write_text(json.dumps(obj, allow_nan=True), encoding="utf-8")
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        return report_ppa.main([str(path), "--output", str(out_dir)]), out.getvalue(), err.getvalue()


class ReportPpaTests(unittest.TestCase):
    def test_success_pareto_baseline_and_no_overwrite(self):
        p = {"A_WIDTH": 8, "B_WIDTH": 8, "A_SIGNED": "false", "B_SIGNED": "false"}
        rep = report_of([case_of("inferred", "mul_inferred", p, MUL, area=200.0, delay=2.0, power_mw=0.02),
                         case_of("array", "mul_array", p, MUL, area=150.0, delay=2.5, power_mw=0.015),
                         case_of("dadda", "mul_dadda", p, MUL, area=180.0, delay=1.5, power_mw=0.018),
                         case_of("wallace", "mul_wallace", p, MUL, area=210.0, delay=2.2, power_mw=0.025)])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "summary"
            code, stdout, stderr = run_cli(rep, out)
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("4/4 valid, 1 group, 0 incomplete/failed", stdout)
            with (out / "summary.csv").open(encoding="utf-8", newline="") as f:
                rows = {r["top"]: r for r in csv.DictReader(f)}
            self.assertEqual({k: r["pareto"] for k, r in rows.items()}, {"inferred": "false", "array": "true", "dadda": "true", "wallace": "false"})
            d = rows["dadda"]
            self.assertEqual((d["baseline"], float(d["area_delta_pct"]), float(d["delay_delta_pct"]), float(d["power_delta_pct"]), float(d["adp_um2_ns"]), d["power_uw"]), ("inferred", -10.0, -25.0, -10.0, 270.0, "18.0"))
            self.assertEqual((d["revision"], d["rtl_sha256"], d["veryl_version"]), ("b48264314aea", "5f8a4f4a1ab2", "veryl 0.23.0"))
            md = (out / "summary.md").read_text(encoding="utf-8")
            self.assertTrue(all(t in md for t in ("b48264314aea", "5f8a4f4a1ab2", "veryl 0.23.0", "µm²", "µW", "ADP")))
            self.assertIn("complete 4/4", md)
            before = (out / "summary.csv").read_text(encoding="utf-8")
            code, _, stderr = run_cli(rep, out)
            self.assertTrue(code != 0 and "cannot create output directory" in stderr and (out / "summary.csv").read_text(encoding="utf-8") == before)

    def test_incomparable_groups_stay_separate(self):
        seq = {**FP, "clk": "input clock", "rst": "input reset", "i_valid": "input logic", "o_valid": "output logic"}
        u8 = {"A_WIDTH": 8, "B_WIDTH": 8, "A_SIGNED": "false", "B_SIGNED": "false"}
        _, rows, stats = report_ppa.build_summary(report_of([
            case_of("fp16", "fp_mul", {"FORMAT": "math::fp_pkg::FP16"}, FP), case_of("bf16", "fp_mul", {"FORMAT": "math::fp_pkg::BF16"}, FP),
            case_of("l2", "fp_pipe_mul", {"FORMAT": "math::fp_pkg::FP16", "LATENCY": 2}, seq, "fixed_latency"),
            case_of("l3", "fp_pipe_mul", {"FORMAT": "math::fp_pkg::FP16", "LATENCY": 3}, seq, "fixed_latency"),
            case_of("a8", "add_inferred", {"WIDTH": 8}, ADD), case_of("a8p", "add_ripple", {"WIDTH": 8}, {**ADD, "extra": "output logic"}),
            case_of("a16", "add_ripple", {"WIDTH": 16}, ADD), case_of("mu", "mul_inferred", u8, MUL),
            case_of("ms", "mul_dadda", {**u8, "A_SIGNED": "true"}, MUL), case_of("mi", "mul_iter_shift_add", u8, MUL, "iterative"),
        ]))
        self.assertEqual((stats["groups"], stats["multi"]), (10, 0))
        self.assertTrue(all(r["pareto"] is None and r["baseline"] == "" for r in rows))

    def test_failures_including_zero_exit_tool_errors(self):
        p = {"WIDTH": 8}
        rep = report_of([
            case_of("inf", "add_inferred", p, ADD, area=100.0), case_of("rip", "add_ripple", p, ADD, area=80.0),
            case_of("zerr", "add_ripple", p, ADD, overrides={"status": "error"}), case_of("tout", "add_sklansky", p, ADD, exit_code=None, status="timeout"),
            case_of("exit2", "add_carry_skip", p, ADD, exit_code=2), case_of("top", "add_brent_kung", p, ADD, overrides={"top": "other"}),
            case_of("fmt", "add_kogge_stone", p, ADD, overrides={"format_version": 2}), case_of("lib", "add_han_carlson", p, ADD, overrides={"library": "asap7"}),
            case_of("pwr", "add_carry_select", p, ADD, overrides={"power": {"total_mw": 0.01, "clock_freq_mhz": 50.0, "activity": 0.2}}), "not-a-dict",
        ])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "summary"
            code, stdout, stderr = run_cli(rep, out)
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("2/10 valid, 2 groups, 2 incomplete/failed", stdout)
            with (out / "summary.csv").open(encoding="utf-8", newline="") as f:
                rows = {r["top"]: r for r in csv.DictReader(f)}
            self.assertEqual((rows["inf"]["group_status"], rows["rip"]["baseline"], float(rows["rip"]["area_delta_pct"])), ("incomplete", "inf", -20.0))
            self.assertTrue(all(r["pareto"] == "" for r in rows.values()))
            self.assertTrue(all(rows[b]["valid"] == "false" and rows[b]["area_um2"] == "" and rows[b]["issues"] for b in ("zerr", "tout", "exit2", "top", "fmt", "lib", "pwr", "<invalid_case_9>")))
            self.assertTrue("report.status" in rows["zerr"]["issues"] and "clock_freq_mhz" in rows["pwr"]["issues"])

    def test_missing_and_zero_baselines(self):
        _, rows, stats = report_ppa.build_summary(report_of([
            case_of("r8", "add_ripple", {"WIDTH": 8}, ADD, area=90.0, delay=2.0), case_of("bk8", "add_brent_kung", {"WIDTH": 8}, ADD, area=110.0, delay=1.2),
            case_of("fpz", "fp_mul", {"FORMAT": "math::fp_pkg::FP16", "KIND": "math::mul_pkg::mul_kind::INFERRED"}, FP, area=0.0, delay=1.0),
            case_of("fpd", "fp_mul", {"FORMAT": "math::fp_pkg::FP16", "KIND": "math::mul_pkg::mul_kind::DADDA"}, FP, area=10.0, delay=0.8),
        ]))
        b = {r["top"]: r for r in rows}
        self.assertEqual((stats["groups"], stats["incomplete"], b["r8"]["baseline"], b["r8"]["area_delta_pct"], b["r8"]["pareto"], b["bk8"]["pareto"]), (2, 0, "", None, True, True))
        self.assertEqual((b["fpz"]["baseline"], b["fpd"]["baseline"], b["fpd"]["area_delta_pct"], b["fpd"]["delay_delta_pct"]), ("fpz", "fpz", None, -20.0))

    def test_malformed_metrics_and_top_level_errors(self):
        p = {"WIDTH": 8}
        _, rows, stats = report_ppa.build_summary(report_of([
            case_of(n, m, p, ADD, **kw) for n, m, kw in (
                ("nan", "add_inferred", {"area": float("nan")}), ("inf", "add_ripple", {"delay": float("inf")}),
                ("neg", "add_brent_kung", {"power_mw": -0.01}), ("bool", "add_sklansky", {"area": True}),
                ("str", "add_han_carlson", {"delay": "1.2"}), ("nffs", "add_carry_skip", {"ffs": -1}),
                ("flt", "add_kogge_stone", {"cells": 3.5}), ("povf", "add_carry_select", {"power_mw": 1e308}),
                ("aovf", "add_ripple", {"area": 10**400}),
            )
        ]))
        self.assertEqual((stats["valid"], stats["groups"], stats["incomplete"]), (0, 1, 1))
        self.assertTrue(all(not r["valid"] and r["area_um2"] is None and r["pareto"] is None and r["issues"] for r in rows))
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "nope"
            for obj, needle in ((report_of([], format_version=2), "format_version"), (report_of([], format_version=True), "format_version"), (report_of([], synth_settings={}), "synth_settings")):
                code, _, stderr = run_cli(obj, bad)
                self.assertTrue(code != 0 and needle in stderr and not bad.exists())
            code, stdout, stderr = run_cli(report_of([]), Path(tmp) / "empty")
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("0/0 valid, 0 groups", stdout)


if __name__ == "__main__":
    unittest.main()
