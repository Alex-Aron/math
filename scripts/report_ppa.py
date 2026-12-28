#!/usr/bin/env python3
"""Validate a bench.py report.json and emit summary.csv and summary.md."""

import argparse
import csv
import json
import math
from pathlib import Path
import sys

import bench

FORMAT_VERSION = 1
FAMILIES = {
    **{f"add_{n}": "comb_adder" for n in bench.ADDERS},
    **{f"mul_{n}": "comb_multiplier" for n in bench.MULTIPLIERS},
    "full_mul": "comb_multiplier",
    "mul_pipe_inferred": "pipe_multiplier", "mul_pipe_wallace": "pipe_multiplier", "mul_registered": "pipe_multiplier",
    "mul_iter_shift_add": "iter_multiplier", "div_restoring": "iter_divider",
    "fp_pipe_add_sub": "pipe_fp_add_sub", "fp_pipe_mul": "pipe_fp_multiplier",
}
PRIMARY_BASELINES = frozenset({"add_inferred", "mul_inferred", "mul_pipe_inferred"})
KIND_BASELINES = frozenset({"fp_mul", "fp_pipe_mul", "full_add", "full_mul", "mul_registered", "mac", "dot_product"})


def strict_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def finite_num(v: object) -> bool:
    try:
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))
    except OverflowError:
        return False


def match_num(v: object, ref: float) -> bool:
    return finite_num(v) and math.isclose(float(v), ref, rel_tol=1e-9, abs_tol=1e-12)


def is_inferred_kind(params: dict) -> bool:
    return "KIND" not in params or (isinstance(params["KIND"], str) and params["KIND"].split("::")[-1].upper() == "INFERRED")


def param_label(params: dict) -> str:
    items = []
    for k in sorted(params):
        if k != "KIND":
            v = params[k]
            txt = v if isinstance(v, str) else json.dumps(v, sort_keys=True)
            items.append(f"{k}={txt}")
    return ", ".join(items) or "(none)"


def make_row(meta: dict | None = None, **fields) -> dict:
    m = meta or {}
    return {
        "group": "", "group_label": "", "group_status": "", "group_ok_count": "", "group_total_count": "",
        "top": "", "module": "", "family": "", "category": "", "parameters": "", "ports": "",
        "status": "", "exit_code": None, "valid": False, "issues": "",
        "cells": None, "ffs": None, "area_um2": None, "delay_ns": None, "power_uw": None, "adp_um2_ns": None,
        "pareto": None, "baseline": "", "area_delta_pct": None, "delay_delta_pct": None, "power_delta_pct": None,
        "revision": m.get("revision", ""), "working_tree_dirty": m.get("working_tree_dirty"),
        "rtl_sha256": m.get("rtl_sha256", ""), "veryl_version": m.get("veryl_version", ""),
        "library": m.get("library", ""), "clock_freq_mhz": m.get("clock_freq_mhz"), "activity": m.get("activity"),
        **fields,
    }


def validate_root(data: object) -> dict:
    if not isinstance(data, dict):
        raise ValueError("report root must be a JSON object")
    if not strict_int(data.get("format_version")) or data["format_version"] != FORMAT_VERSION:
        raise ValueError(f"unsupported format_version {data.get('format_version')!r} (expected {FORMAT_VERSION})")
    s = data.get("synth_settings")
    if not isinstance(s, dict) or not isinstance(s.get("library"), str) or not s["library"]:
        raise ValueError("missing or invalid synth_settings.library")
    if not finite_num(s.get("clock_freq")) or float(s["clock_freq"]) <= 0:
        raise ValueError(f"invalid synth_settings.clock_freq: {s.get('clock_freq')!r}")
    if not finite_num(s.get("activity")) or not (0.0 <= float(s["activity"]) <= 1.0):
        raise ValueError(f"invalid synth_settings.activity: {s.get('activity')!r}")
    if not isinstance(data.get("cases"), list):
        raise ValueError("cases must be a JSON array")
    return data


def read_num(section: object, key: str, label: str, issues: list[str], integer: bool = False):
    if not isinstance(section, dict):
        issues.append(f"missing {label.rsplit('.', 1)[0]}")
        return None
    val = section.get(key)
    numeric = strict_int(val) if integer else finite_num(val)
    if numeric and val >= 0:
        return val if integer else float(val)
    issues.append(f"invalid {label}: {val!r}")
    return None


def parse_case(case: object, index: int, meta: dict) -> tuple[tuple, str, dict, dict]:
    if not isinstance(case, dict):
        return ("__invalid__", index), f"invalid_case_{index}", make_row(
            meta, top=f"<invalid_case_{index}>", status="invalid_case", issues="case entry is not an object"
        ), {}
    issues: list[str] = []
    vals = {}
    for field in ("top", "module", "category"):
        raw = case.get(field)
        ok = isinstance(raw, str) and bool(raw)
        vals[field] = raw if ok else (f"<missing_top_{index}>" if field == "top" else "")
        if not ok:
            issues.append(f"invalid {field}: {raw!r}")
    params = case.get("parameters") if isinstance(case.get("parameters"), dict) else None
    ports_raw = case.get("ports")
    ports = ports_raw if isinstance(ports_raw, dict) and all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in ports_raw.items()) else None
    if params is None:
        issues.append("invalid parameters")
    if ports is None:
        issues.append("invalid ports")
    identity_ok = not issues
    params, ports = params or {}, ports or {}
    top, module, category = vals["top"], vals["module"], vals["category"]

    exit_raw = case.get("exit_code")
    exit_code = exit_raw if strict_int(exit_raw) else None
    if exit_raw is None:
        issues.append("exit_code is null")
    elif exit_code is None:
        issues.append(f"invalid exit_code: {exit_raw!r}")
    elif exit_code != 0:
        issues.append(f"non-zero exit_code: {exit_code}")

    status = case.get("status") if isinstance(case.get("status"), str) and case.get("status") else ""
    if status != "ok":
        issues.append(f"case status {status!r} != 'ok'" if status else f"invalid case status: {case.get('status')!r}")

    cells = ffs = area = delay = power_uw = adp = None
    report = case.get("report")
    if not isinstance(report, dict):
        issues.append("missing or invalid embedded report")
    else:
        for key, expected in (("format_version", FORMAT_VERSION), ("status", "ok"), ("top", top), ("library", meta["library"])):
            actual = report.get(key)
            if (key == "format_version" and not strict_int(actual)) or actual != expected:
                issues.append(f"report.{key} {actual!r} != {expected!r}")
        cells = read_num(report, "cells", "report.cells", issues, integer=True)
        ffs = read_num(report, "ffs", "report.ffs", issues, integer=True)
        area = read_num(report.get("area"), "total", "report.area.total", issues)
        delay = read_num(report.get("timing"), "delay_ns", "report.timing.delay_ns", issues)
        power = report.get("power")
        power_mw = read_num(power, "total_mw", "report.power.total_mw", issues)
        if power_mw is not None:
            power_uw = power_mw * 1000.0 if math.isfinite(power_mw * 1000.0) else None
            if power_uw is None:
                issues.append(f"power_uw overflow from {power_mw!r}")
        if isinstance(power, dict):
            for key in ("clock_freq_mhz", "activity"):
                if not match_num(power.get(key), meta[key]):
                    issues.append(f"report.power.{key} {power.get(key)!r} != {meta[key]!r}")
        if area is not None and delay is not None:
            adp = area * delay if math.isfinite(area * delay) else None
            if adp is None:
                issues.append("area x delay overflow")

    valid = not issues
    family = FAMILIES.get(module, module)
    if identity_ok:
        pkey = tuple(sorted((k, json.dumps(v, sort_keys=True)) for k, v in params.items() if k != "KIND"))
        key, label = ("group", family, category, pkey, tuple(sorted(ports.items()))), f"{family} | {category} | {param_label(params)}"
    else:
        key, label = ("__invalid__", index), f"invalid_case_{index}"
    row = make_row(
        meta, top=top, module=module, family=family, category=category,
        parameters=json.dumps(params, sort_keys=True), ports=json.dumps(ports, sort_keys=True),
        status=status, exit_code=exit_code, valid=valid, issues=", ".join(issues),
        cells=cells if valid else None, ffs=ffs if valid else None,
        area_um2=area if valid else None, delay_ns=delay if valid else None,
        power_uw=power_uw if valid else None, adp_um2_ns=adp if valid else None,
    )
    return key, label, row, params


def pct_delta(value: float, ref: float) -> float | None:
    delta = 100.0 * (value / ref - 1.0) if ref else float("nan")
    return round(delta, 3) if math.isfinite(delta) else None


def dominates(other: dict, cand: dict) -> bool:
    deltas = [round(other[k] - cand[k], 8) for k in ("area_um2", "delay_ns", "power_uw")]
    return max(deltas) <= 0 and min(deltas) < 0


def build_summary(raw_data: object) -> tuple[dict, list[dict], dict]:
    data = validate_root(raw_data)
    s = data["synth_settings"]
    meta = {
        "format_version": data["format_version"],
        "revision": data.get("revision") if isinstance(data.get("revision"), str) else "unknown",
        "working_tree_dirty": data.get("working_tree_dirty") if isinstance(data.get("working_tree_dirty"), bool) else None,
        "rtl_sha256": data.get("rtl_sha256") if isinstance(data.get("rtl_sha256"), str) else "unknown",
        "veryl_version": data.get("veryl_version") if isinstance(data.get("veryl_version"), str) else "unknown",
        "library": s["library"], "clock_freq_mhz": float(s["clock_freq"]), "activity": float(s["activity"]),
        "timeout_seconds": data.get("timeout_seconds") if strict_int(data.get("timeout_seconds")) else None,
        "yosys": data.get("yosys") if isinstance(data.get("yosys"), dict) else None,
    }
    grouped: dict[tuple, tuple[str, list[tuple[dict, dict]]]] = {}
    for idx, case in enumerate(data["cases"]):
        key, label, row, params = parse_case(case, idx, meta)
        grouped.setdefault(key, (label, []))[1].append((row, params))

    rows: list[dict] = []
    valid_total = incomplete = multi = 0
    for gid, (label, items) in enumerate(grouped.values()):
        group = [r for r, _ in items]
        ok_items = [(r, p) for r, p in items if r["valid"]]
        ok = [r for r, _ in ok_items]
        valid_total += len(ok)
        status = "complete" if len(ok) == len(group) else "failed" if not ok else "incomplete"
        incomplete += status != "complete"
        multi += len(group) > 1
        base = None
        if len(group) > 1:
            base = next((r for r, _ in ok_items if r["module"] in PRIMARY_BASELINES), None) or next(
                (r for r, p in ok_items if r["module"] in KIND_BASELINES and is_inferred_kind(p)), None
            )
        for r in group:
            r.update(group=gid, group_label=label, group_status=status, group_ok_count=len(ok), group_total_count=len(group))
        if base is not None:
            for r in ok:
                r["baseline"] = base["top"]
                for metric, field in (("area", "area_um2"), ("delay", "delay_ns"), ("power", "power_uw")):
                    r[f"{metric}_delta_pct"] = pct_delta(r[field], base[field])
        if status == "complete" and len(group) > 1:
            for r in ok:
                r["pareto"] = not any(dominates(peer, r) for peer in ok if peer is not r)
        rows.extend(group)
    return meta, rows, {"valid": valid_total, "total": len(rows), "groups": len(grouped), "multi": multi, "incomplete": incomplete}


def fmt(v: object, decimals: int | None = None, pct: bool = False) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if pct:
        return f"{v:+.2f}%"
    if decimals is not None:
        return f"{v:.6g}" if 0 < v < 10 ** (-decimals) else f"{v:.{decimals}f}"
    return str(v).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def write_outputs(output: Path, meta: dict, rows: list[dict], stats: dict) -> None:
    fields = list(rows[0]) if rows else list(make_row())
    with (output / "summary.csv").open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: str(v).lower() if isinstance(v, bool) else v for k, v in row.items()})

    dirty = "" if meta["working_tree_dirty"] is None else (" (dirty)" if meta["working_tree_dirty"] else " (clean)")
    lines = [
        "# Synthesis summary", "",
        f"Of {stats['total']} cases, {stats['valid']} passed validation. Among {stats['groups']} groups, "
        f"{stats['multi']} have multiple candidates and {stats['incomplete']} contain failures.",
        "",
        "| Run | Value |", "| --- | --- |",
        f"| Format version | {meta['format_version']} |",
        f"| Revision | `{fmt(meta['revision'])}`{dirty} |",
        f"| RTL SHA-256 | `{fmt(meta['rtl_sha256'])}` |",
        f"| Veryl | {fmt(meta['veryl_version'])} |",
        f"| Settings | `{fmt(meta['library'])}`, {meta['clock_freq_mhz']:g} MHz, activity {meta['activity']:g} |",
    ]
    if meta["timeout_seconds"] is not None:
        lines.append(f"| Timeout | {meta['timeout_seconds']} s |")
    if meta["yosys"] is not None:
        yosys = meta["yosys"]
        lines.append(f"| Yosys | {fmt(yosys.get('status', 'unknown'))} ({fmt(yosys.get('version') or 'unknown')}) |")
    lines.extend([
        "",
        "ADP is area × delay. Percentage changes use the inferred baseline for each group. "
        "Pareto flags compare area, delay, and power within complete groups of at least two designs.",
        "",
        "| Group | Top | Category | Status | Cells | FFs | Area (µm²) | Delay (ns) | Power (µW) | ADP (µm²·ns) | Pareto | Baseline | Δ Area | Δ Delay | Δ Power | Issues |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: | --- |",
    ])
    for r in rows:
        pareto = "" if r["pareto"] is None else ("yes" if r["pareto"] else "no")
        lines.append(
            f"| {r['group']} ({r['group_status']} {r['group_ok_count']}/{r['group_total_count']}) | `{fmt(r['top'])}` | {fmt(r['category'])} | "
            f"{fmt(r['status'])} | {fmt(r['cells'])} | {fmt(r['ffs'])} | {fmt(r['area_um2'], 2)} | {fmt(r['delay_ns'], 2)} | "
            f"{fmt(r['power_uw'], 3)} | {fmt(r['adp_um2_ns'], 2)} | {pareto} | {fmt(r['baseline'])} | {fmt(r['area_delta_pct'], pct=True)} | "
            f"{fmt(r['delay_delta_pct'], pct=True)} | {fmt(r['power_delta_pct'], pct=True)} | {fmt(r['issues'])} |"
        )
    with (output / "summary.md").open("x", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="path to bench.py report.json")
    parser.add_argument("--output", type=Path, required=True, help="new directory for summary.csv and summary.md")
    args = parser.parse_args(argv)
    try:
        meta, rows, stats = build_summary(json.loads(args.report.read_text(encoding="utf-8")))
    except (OSError, UnicodeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    output = args.output.resolve()
    try:
        output.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        print(f"error: cannot create output directory {output}: {error}", file=sys.stderr)
        return 1
    try:
        write_outputs(output, meta, rows, stats)
    except OSError as error:
        print(f"error: cannot write summary: {error}", file=sys.stderr)
        return 1
    noun = "group" if stats["groups"] == 1 else "groups"
    print(f"Wrote {output / 'summary.csv'} and {output / 'summary.md'} ({stats['valid']}/{stats['total']} valid, {stats['groups']} {noun}, {stats['incomplete']} incomplete/failed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
