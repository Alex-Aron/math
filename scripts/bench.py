#!/usr/bin/env python3
"""Run the arithmetic synthesis matrix and retain each raw tool report."""

import argparse
from dataclasses import asdict, dataclass, replace
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
ADDERS = ("inferred", "ripple", "brent_kung", "kogge_stone", "sklansky", "han_carlson", "carry_select", "carry_skip")
MULTIPLIERS = ("inferred", "array", "wallace", "dadda", "booth4")
SETTINGS = {"library": "sky130", "clock_freq": 100.0, "activity": 0.10}


@dataclass(frozen=True)
class Case:
    top: str
    module: str
    parameters: dict
    ports: dict
    category: str

    def veryl(self):
        ports = ",\n    ".join(f"{name}: {kind}" for name, kind in self.ports.items())
        parameters = ", ".join(f"{name}: {value}" for name, value in self.parameters.items())
        return (
            f"module {self.top} (\n    {ports},\n) {{\n"
            f"    inst dut: math::{self.module} #({parameters}) ({', '.join(self.ports)});\n"
            "}\n"
        )


def adder(architecture, width):
    return Case(f"add_{architecture}_{width}", f"add_{architecture}", {"WIDTH": width}, {
        "a": f"input logic<{width}>", "b": f"input logic<{width}>", "cin": "input logic",
        "sum": f"output logic<{width}>", "cout": "output logic",
    }, "combinational")


def multiplier(architecture, a_width, b_width, signed_a=False, sequential=False, signed_b=False):
    suffix = f"{'s' if signed_a else ''}{a_width}x{'s' if signed_b else ''}{b_width}"
    ports = {"a": f"input logic<{a_width}>", "b": f"input logic<{b_width}>",
             "p": f"output logic<{a_width + b_width}>"}
    parameters = {"A_WIDTH": a_width, "B_WIDTH": b_width,
                  "A_SIGNED": str(signed_a).lower(), "B_SIGNED": str(signed_b).lower()}
    module = f"mul_{architecture}"
    category = "combinational"
    if sequential:
        ports.update({"clk": "input clock", "rst": "input reset", "i_valid": "input logic", "o_valid": "output logic"})
        if architecture == "iter_shift_add":
            ports.update({"o_ready": "output logic", "i_ready": "input logic"})
            category = "iterative"
        else:
            parameters["LATENCY"] = 2
            category = "fixed_latency"
    if architecture == "registered_wallace":
        module = "mul_registered"
        parameters["KIND"] = "math::mul_pkg::mul_kind::WALLACE"
    return Case(f"mul_{architecture}_{suffix}", module, parameters, ports, category)


def fp_cases(exponent, fraction, modules):
    width = 1 + exponent + fraction
    preset = {(5, 10): "FP16", (8, 23): "FP32", (8, 7): "BF16"}[exponent, fraction]
    parameters = {"FORMAT": f"math::fp_pkg::{preset}"}
    for module in modules:
        ports = {"a": f"input logic<{width}>", "b": f"input logic<{width}>", "o_invalid": "output logic"}
        if module == "fp_compare":
            ports.update({name: "output logic" for name in ("o_lt", "o_eq", "o_gt", "o_unordered")})
        else:
            ports.update({"o_result": f"output logic<{width}>", "o_overflow": "output logic",
                          "o_underflow": "output logic", "o_inexact": "output logic"})
            if module == "fp_add_sub":
                ports["i_subtract"] = "input logic"
            if module == "fp_div":
                ports["o_div_zero"] = "output logic"
        suffix = "bf16" if preset == "BF16" else str(width)
        yield Case(f"{module}_{suffix}", module, parameters, ports, "combinational")
        if module in ("fp_add_sub", "fp_mul"):
            pipeline = module.replace("fp_", "fp_pipe_")
            clocked = {**ports, "clk": "input clock", "rst": "input reset",
                       "i_valid": "input logic", "o_valid": "output logic"}
            for latency in range(1, 6):
                yield Case(f"{pipeline}_{suffix}_l{latency}", pipeline,
                           {**parameters, "LATENCY": latency},
                           clocked, "fixed_latency")


def fp_multiplier_cases():
    # Compare the same significand architectures combinationally and at
    # the default latency. The main sweep already covers inferred FP16/32.
    for exponent, fraction in ((5, 10), (8, 7), (8, 23)):
        for case in fp_cases(exponent, fraction, ("fp_mul",)):
            if case.parameters.get("LATENCY", 3) != 3:
                continue
            if (exponent, fraction) == (8, 7):
                yield case
            for kind in MULTIPLIERS:
                if kind != "inferred":
                    yield replace(case, top=f"{case.top}_{kind}",
                                  parameters={**case.parameters, "KIND": f"math::mul_pkg::mul_kind::{kind.upper()}"})


def smoke_cases():
    terms = "input logic<8> [4]"
    yield Case("add_sub_8", "add_sub", {"WIDTH": 8}, {
        "a": "input logic<8>", "b": "input logic<8>", "i_subtract": "input logic",
        "i_cin": "input logic", "o_result": "output logic<8>", "o_carry": "output logic",
        "o_borrow": "output logic", "o_overflow": "output logic",
    }, "combinational")
    yield Case("div_restoring_signed_8", "div_restoring", {"WIDTH": 8, "SIGNED": "true"}, {
        "clk": "input clock", "rst": "input reset", "i_valid": "input logic", "o_ready": "output logic",
        "a": "input logic<8>", "b": "input logic<8>", "o_valid": "output logic", "i_ready": "input logic",
        "q": "output logic<8>", "r": "output logic<8>", "o_div_zero": "output logic", "o_overflow": "output logic",
    }, "iterative")
    yield Case("sqrt_8", "sqrt_digit_by_digit", {"WIDTH": 8}, {
        "a": "input logic<8>", "o_root": "output logic<4>", "o_remainder": "output logic<8>",
    }, "combinational")
    yield Case("fixed_rescale_16_8", "fixed_rescale", {
        "I_WIDTH": 16, "O_WIDTH": 8, "I_FRAC": 8, "O_FRAC": 4, "I_SIGNED": "true", "O_SIGNED": "true",
    }, {"i_value": "input logic<16>", "o_result": "output logic<8>", "o_overflow": "output logic"}, "combinational")
    yield from fp_cases(5, 10, ("fp_add_sub", "fp_mul", "fp_div", "fp_compare"))
    yield Case("sum_wallace_8", "sum_wallace", {"WIDTH": 8, "COUNT": 4},
               {"i_terms": terms, "o_sum": "output logic<10>"}, "combinational")
    yield Case("mac_8", "mac", {"A_WIDTH": 8, "B_WIDTH": 8, "ACC_WIDTH": 20}, {
        "a": "input logic<8>", "b": "input logic<8>", "i_acc": "input logic<20>",
        "o_acc": "output logic<20>", "o_overflow": "output logic",
    }, "combinational")
    yield Case("dot_product_8", "dot_product", {"A_WIDTH": 8, "B_WIDTH": 8, "COUNT": 4},
               {"a": terms, "b": terms, "o_sum": "output logic<18>"}, "combinational")


def cases():
    for width in (8, 16, 32):
        for architecture in ADDERS:
            yield adder(architecture, width)
        for architecture in MULTIPLIERS:
            yield multiplier(architecture, width, width)
    for architecture in MULTIPLIERS:
        yield multiplier(architecture, 16, 8, signed_a=True)
    for width in (8, 16):
        for architecture in ("pipe_inferred", "registered_wallace", "pipe_wallace"):
            yield multiplier(architecture, width, width, sequential=True)
        for signed in (False, True):
            yield multiplier("iter_shift_add", width, width, signed_a=signed, signed_b=signed, sequential=True)
    yield from smoke_cases()
    yield from fp_multiplier_cases()
    yield from fp_cases(8, 23, ("fp_add_sub", "fp_mul"))


def run(command, directory, timeout):
    try:
        result = subprocess.run(command, cwd=directory, capture_output=True, timeout=timeout)
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired as error:
        return None, error.stdout or b"", (error.stderr or b"") + b"\nTimed out.\n"
    except OSError as error:
        return 1, b"", str(error).encode()


def synthesize(case, project, output, timeout):
    (project / "src" / "top.veryl").write_text(case.veryl())
    command = ["veryl", "synth", "--quiet", "--top", case.top, "--format", "json"]
    code, stdout, stderr = run(command, project, timeout)
    raw = Path("raw") / f"{case.top}.json"
    log = Path("raw") / f"{case.top}.stderr"
    (output / raw).write_bytes(stdout)
    (output / log).write_bytes(stderr)
    try:
        report = json.loads(stdout)
    except (ValueError, UnicodeError):
        report = {}
    if not isinstance(report, dict):
        report = {}
    status = "timeout" if code is None else report.get("status", "error" if code else "invalid_report")
    if code and status == "ok":
        status = "error"
    print(f"{case.top:<31} {status}", flush=True)
    return {**asdict(case), "command": command, "exit_code": code, "status": status,
            "raw_report": str(raw), "stderr": str(log), "report": report}


def yosys_check(output, timeout):
    with tempfile.TemporaryDirectory(prefix="veryl-math-yosys-") as temporary:
        build = ["veryl", "build", "--quiet", "--out-dir", temporary]
        code, stdout, stderr = run(build, ROOT, timeout)
        if code != 0:
            (output / "yosys.log").write_bytes(stdout + stderr)
            status = "timeout" if code is None else "build_error"
            return {"command": build, "exit_code": code, "status": status, "log": "yosys.log"}

        sources = " ".join(f"target/add/add_{name}.sv" for name in ADDERS)
        # Elaborate the four-bit ripple instances in carry-select and carry-skip before proc.
        script = [f"read_verilog -sv {sources}", "hierarchy -check", "proc"]
        for name in ADDERS:
            if name != "inferred":
                script.extend([
                    f"miter -equiv -flatten math_add_inferred math_add_{name} compare_{name}",
                    f"sat -verify -prove trigger 0 compare_{name}",
                ])
        script.extend(["design -reset", "read_verilog -sv target/add/add_ripple.sv",
                       "synth -top math_add_ripple", "stat"])
        command = ["yosys", "-Q", "-T", "-p", "; ".join(script)]
        code, stdout, stderr = run(command, temporary, timeout)
    (output / "yosys.log").write_bytes(stdout + stderr)
    status = "ok" if code == 0 else "timeout" if code is None else "error"
    print(f"{'Yosys 16-bit adder equivalence':<31} {status}", flush=True)
    version_code, version, _ = run(["yosys", "-V"], ROOT, timeout)
    return {"command": command, "exit_code": code, "status": status, "log": "yosys.log",
            "version": version.decode().strip() if version_code == 0 else None}


def prepare_project(project):
    plan = json.dumps(str(ROOT))
    config = ["[project]", 'name = "math_bench"', 'version = "0.1.0"', "[build]", 'sources = ["src"]',
              "[dependencies]", f"math = {{path = {plan}}}", "[synth]"]
    config.extend(f"{key} = {json.dumps(value)}" for key, value in SETTINGS.items())
    (project / "src").mkdir()
    (project / "Veryl.toml").write_text("\n".join(config) + "\n")


def rtl_sha256():
    # Git HEAD alone cannot identify measurements taken in a dirty working tree.
    digest = hashlib.sha256()
    for source in sorted((ROOT / "src").rglob("*.veryl"), key=str):
        digest.update(source.read_bytes())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "target" / "ppa", help="new report directory")
    parser.add_argument("--match", default="", help="run tops containing this substring")
    parser.add_argument("--timeout", type=int, default=120, help="seconds per synthesis run")
    parser.add_argument("--yosys", action="store_true", help="also prove all 16-bit adders against the inferred adder")
    args = parser.parse_args()
    selected = [case for case in cases() if args.match in case.top]
    if not selected:
        parser.error("no benchmark tops match")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / "raw").mkdir()
    metadata = {
        "format_version": 1,
        "revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "working_tree_dirty": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT).strip()),
        "rtl_sha256": rtl_sha256(),
        "veryl_version": subprocess.check_output(["veryl", "--version"], cwd=ROOT, text=True).strip(),
        "synth_settings": SETTINGS,
        "timeout_seconds": args.timeout,
        "cases": [],
    }
    with tempfile.TemporaryDirectory(prefix="veryl-math-bench-") as temporary:
        project = Path(temporary)
        prepare_project(project)
        for case in selected:
            metadata["cases"].append(synthesize(case, project, output, args.timeout))
    if args.yosys:
        metadata["yosys"] = yosys_check(output, args.timeout)
    (output / "report.json").write_text(json.dumps(metadata, indent=2) + "\n")
    statuses = [item["status"] for item in metadata["cases"]]
    if args.yosys:
        statuses.append(metadata["yosys"]["status"])
    return 0 if all(status == "ok" for status in statuses) else 1


if __name__ == "__main__":
    raise SystemExit(main())
