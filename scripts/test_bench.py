"""Regression tests for the synthesis runner and Veryl 0.23.0 gate output."""

from contextlib import redirect_stdout
from graphlib import TopologicalSorter
import io
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import bench
from test_fp import Binary, PRESETS


class GateNetlist:
    """Evaluate the subset of Veryl 0.23.0 gate IR used by the smoke tests."""

    def __init__(self, ir):
        self.ports = {
            name: re.findall(r"n\d+", nets)
            for name, nets in re.findall(r"(?:input|output) (\w+) : \{([^}]+)\}", ir)
        }
        self.outputs = re.findall(r"output (\w+) :", ir)
        self.drivers = {
            net: (gate, re.findall(r"n\d+", args))
            for net, gate, args in re.findall(r"(n\d+) = (\w+)\(([^)]*)\)", ir)
        }
        # Gate dumps may contain forward references. Order the logic once per top.
        graph = TopologicalSorter({net: args for net, (_, args) in self.drivers.items()})
        self.order = [net for net in graph.static_order() if net in self.drivers]
        flops = re.findall(r"ff\d+ .* : (n\d+) <= \([^)]*\) (n\d+) \(rst_value=([01])\)", ir)
        self.registers = {q: d for q, d, _ in flops}
        self.state = {q: reset == "1" for q, _, reset in flops}

    def step(self, **inputs):
        """Return outputs before the sampling edge, then advance all registers together."""
        values = {"n0": False, "n1": True, **self.state}
        for name, value in inputs.items():
            for bit, net in enumerate(self.ports[name]):
                values[net] = bool(value & (1 << bit))
        for net in self.order:
            gate, args = self.drivers[net]
            values[net] = self.gates[gate](*(values[arg] for arg in args))
        self.state = {q: values[d] for q, d in self.registers.items()}
        return {
            name: sum(values[net] << bit for bit, net in enumerate(self.ports[name]))
            for name in self.outputs
        }

    gates = {
        "not": lambda a: not a,
        "and2": lambda a, b: a and b,
        "and3": lambda a, b, c: a and b and c,
        "nand2": lambda a, b: not (a and b),
        "nand3": lambda a, b, c: not (a and b and c),
        "nor2": lambda a, b: not (a or b),
        "nor3": lambda a, b, c: not (a or b or c),
        "or2": lambda a, b: a or b,
        "or3": lambda a, b, c: a or b or c,
        "xor2": lambda a, b: a ^ b,
        "xnor2": lambda a, b: a == b,
        "ao21": lambda a, b, c: (a and b) or c,
        "ao22": lambda a, b, c, d: (a and b) or (c and d),
        "ao31": lambda a, b, c, d: (a and b and c) or d,
        "aoi21": lambda a, b, c: not ((a and b) or c),
        "aoi31": lambda a, b, c, d: not ((a and b and c) or d),
        "oa21": lambda a, b, c: (a or b) and c,
        "mux2": lambda select, low, high: high if select else low,
    }


class BenchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def gate_ir(self, case):
        if not (self.root / "src").exists():
            bench.prepare_project(self.root)
        (self.root / "src/top.veryl").write_text(case.veryl())
        code, stdout, stderr = bench.run(
            ["veryl", "synth", "--quiet", "--top", case.top, "--dump-ir"], self.root, 120
        )
        self.assertEqual(code, 0, stderr.decode())
        return stdout.decode()

    def test_carry_skip_gates(self):
        # A full four-bit block followed by a partial two-bit block.
        dut = GateNetlist(self.gate_ir(bench.adder("carry_skip", 6)))
        for a in range(64):
            for b in range(64):
                for cin in (0, 1):
                    output = dut.step(a=a, b=b, cin=cin)
                    result = output["sum"] | (output["cout"] << 6)
                    self.assertEqual(result, a + b + cin, f"a={a} b={b} cin={cin}")

    def test_divider_exception_gates(self):
        case = next(case for case in bench.smoke_cases() if case.top == "div_restoring_signed_8")
        dut = GateNetlist(self.gate_ir(case))
        for a, b, q, r, zero, overflow in (
            (0x80, 0xff, 0x80, 0, 0, 1),
            (0x80, 0x01, 0x80, 0, 0, 0),
            (0x81, 0x00, 0xff, 0x81, 1, 0),
            (0x7f, 0xff, 0x81, 0, 0, 0),
        ):
            with self.subTest(a=a, b=b):
                self.assertTrue(dut.step(a=a, b=b, i_valid=1, i_ready=1)["o_ready"])
                for _ in range(case.parameters["WIDTH"]):
                    self.assertFalse(dut.step(a=0, b=0, i_valid=0, i_ready=1)["o_valid"])
                output = dut.step(a=0, b=0, i_valid=0, i_ready=0)
                self.assertTrue(output["o_valid"])
                self.assertFalse(output["o_ready"])
                self.assertEqual(output, dut.step(a=1, b=2, i_valid=1, i_ready=1))
                self.assertEqual((output["q"], output["r"], output["o_div_zero"], output["o_overflow"]),
                                 (q, r, zero, overflow))

    def test_wallace_pipeline_registers(self):
        ir = self.gate_ir(bench.multiplier("pipe_wallace", 16, 16, sequential=True))
        # At the two-cycle split the four rows occupy 30 + 20 + 21 + 16 columns.
        data = re.findall(r"ff\d+ .* <= \([^)]*\) (n\d+) ", ir)
        self.assertEqual(len(data), 87 + 32 + 2)
        self.assertFalse({"n0", "n1"}.intersection(data), "constant input to pipeline register")

    def test_signed_wallace_pipeline(self):
        case = bench.multiplier("pipe_wallace", 8, 8, signed_a=True, signed_b=True, sequential=True)
        dut = GateNetlist(self.gate_ir(case))
        stream = [(-128, -128), (-128, -1), (127, -128), (-1, -1), (0, -1), (127, 127)]
        for edge, (a, b) in enumerate(stream + [(0, 0)] * 2):
            out = dut.step(a=a & 255, b=b & 255, i_valid=edge < len(stream))
            self.assertEqual(out["o_valid"], edge >= 2)
            if edge >= 2:
                x, y = stream[edge - 2]
                self.assertEqual(out["p"], (x * y) & 0xffff, (x, y))

    def test_fp_multiplier_kinds(self):
        formats = {f"math::fp_pkg::{name}": Binary(*widths) for widths, name in PRESETS.items()}
        for case in bench.fp_multiplier_cases():
            with self.subTest(top=case.top):
                fmt = formats[case.parameters["FORMAT"]]
                dut = GateNetlist(self.gate_ir(case))
                latency = case.parameters.get("LATENCY", 0)
                pending = [None] * latency
                # Same bit patterns exercise distinct FP16/BF16 interpretations.
                one = fmt.bias * fmt.hidden
                stream = [(0x3c00, 0x3c00), (one - 1, one - 1), (fmt.sign, fmt.inf),
                          (fmt.inf - 1, one + fmt.hidden), (1, one + 1),
                          (fmt.sign | (one + 1), one - 1), (fmt.inf + 1, 1)]
                for edge, (a, b) in enumerate(stream + [(0, 0)] * latency):
                    control = {"i_valid": edge < len(stream)} if latency else {}
                    out = dut.step(a=a, b=b, **control)
                    pending.append(fmt.reference("mul", a, b))
                    expected = pending.pop(0)
                    if latency:
                        self.assertEqual(out["o_valid"], expected is not None)
                    if expected is not None:
                        flags = (out["o_invalid"] << 4 | out["o_overflow"] << 2 |
                                 out["o_underflow"] << 1 | out["o_inexact"])
                        self.assertEqual((out["o_result"], flags), expected, f"edge={edge}")

    def test_fp_nan_exponent(self):
        # In Veryl 0.23.0 an inline exp == '1 passes simulation but can
        # synthesize as exp == 1. Evaluate the gates driving o_unordered.
        case = next(case for case in bench.smoke_cases() if case.top == "fp_compare_16")
        dut = GateNetlist(self.gate_ir(case))

        fractions = [0, 0x3ff] + [1 << bit for bit in range(10)]
        for exponent in range(32):
            for fraction in fractions:
                magnitude = (exponent << 10) | fraction
                for value in (magnitude, magnitude | 0x8000):
                    for a, b in ((value, 0), (0, value)):
                        output = dut.step(a=a, b=b)
                        context = f"a={a:04x} b={b:04x}"
                        self.assertEqual(output["o_unordered"], magnitude > 0x7c00, context)
                        self.assertEqual(output["o_invalid"], 0x7c00 < magnitude < 0x7e00, context)

    def test_fp_binary16_gates(self):
        fmt = Binary(5, 10)
        cases = {case.module: case for case in bench.smoke_cases()}
        operations = {
            "fp_add_sub": ("add", "sub"),
            "fp_mul": ("mul",),
            "fp_div": ("div",),
            "fp_compare": ("compare",),
        }
        # Use the same vectors and exact reference as the generated SystemVerilog check.
        for name, ops in operations.items():
            dut = GateNetlist(self.gate_ir(cases[name]))
            for op in ops:
                controls = {"i_subtract": op == "sub"} if name == "fp_add_sub" else {}
                for a, b in fmt.pairs():
                    output = dut.step(a=a, b=b, **controls)
                    if op == "compare":
                        result = (output["o_unordered"] << 3 | output["o_lt"] << 2 |
                                  output["o_eq"] << 1 | output["o_gt"])
                        flags = output["o_invalid"] << 4
                    else:
                        result = output["o_result"]
                        flags = (output["o_invalid"] << 4 | output.get("o_div_zero", 0) << 3 |
                                 output["o_overflow"] << 2 | output["o_underflow"] << 1 | output["o_inexact"])
                    self.assertEqual((result, flags), fmt.reference(op, a, b),
                                     f"binary16 {op} a={a:04x} b={b:04x}")

    def test_fp_pipeline_gates(self):
        fmt = Binary(5, 10)
        # Change signs, operations and exception classes across register boundaries.
        # An invalid cycle still advances the previous transactions.
        stream = [(0x3fff, 0x1000, 0), (0x0400, 0x0407, 1), (0x8000, 0, 1), None,
                  (0x8000, 0x7c00, 0), (0x9c02, 0x2200, 0), (0x7bff, 0x7bff, 0),
                  (0x7c00, 0x7c00, 1), (0x0400, 0x3bff, 0), (0x7c01, 0x3c00, 1)]
        for case in bench.smoke_cases():
            if not case.top.startswith("fp_pipe_"):
                continue
            with self.subTest(top=case.top):
                dut = GateNetlist(self.gate_ir(case))
                latency = case.parameters["LATENCY"]
                pending = [None] * latency
                for edge, item in enumerate(stream + [None] * (latency + 1)):
                    a, b, subtract = item or (0, 0, 0)
                    op = "mul" if case.module == "fp_pipe_mul" else "sub" if subtract else "add"
                    control = {} if op == "mul" else {"i_subtract": subtract}
                    output = dut.step(a=a, b=b, i_valid=item is not None, **control)
                    expected = pending.pop(0)
                    pending.append(fmt.reference(op, a, b) if item else None)
                    self.assertEqual(output["o_valid"], expected is not None, f"edge={edge}")
                    if expected is not None:
                        flags = (output["o_invalid"] << 4 | output["o_overflow"] << 2 |
                                 output["o_underflow"] << 1 | output["o_inexact"])
                        self.assertEqual((output["o_result"], flags), expected, f"edge={edge}")

    def test_dot_product_connectivity(self):
        # Simulation passes even when direct array port connections lose three lanes in synth.
        case = next(case for case in bench.smoke_cases() if case.top == "dot_product_8")
        dut = GateNetlist(self.gate_ir(case))
        ports, drivers = dut.ports, dut.drivers

        # Walk back from the outputs so dead gates cannot hide disconnected operands.
        outputs = set(ports["o_sum"])
        self.assertFalse(outputs.difference(drivers), "sum contains undriven or constant bits")
        self.assertEqual(len(outputs), 18, "expected distinct drivers for all sum bits")
        pending = list(outputs)
        seen = set()
        while pending:
            net = pending.pop()
            if net not in seen:
                seen.add(net)
                if net in drivers:
                    pending.extend(drivers[net][1])
        for name in ("a", "b"):
            self.assertEqual(len(set(ports[name])), 32)
            self.assertEqual(set(ports[name]) - seen, set(), f"unused {name} inputs")

    def test_yosys_isolated_build(self):
        with patch.object(bench, "run", return_value=(0, b"", b"")) as run, redirect_stdout(io.StringIO()):
            result = bench.yosys_check(self.root, 1)
        self.assertEqual(result["status"], "ok")
        build = run.call_args_list[0].args[0]
        build_dir = Path(build[build.index("--out-dir") + 1])
        self.assertNotEqual(build_dir, bench.ROOT)
        self.assertEqual(Path(run.call_args_list[1].args[1]), build_dir)
        self.assertFalse(build_dir.exists())

    def test_build_timeout(self):
        with patch.object(bench, "run", return_value=(None, b"", b"Timed out")) as run:
            result = bench.yosys_check(self.root, 1)
        self.assertEqual(result["status"], "timeout")
        self.assertIn("--out-dir", run.call_args.args[0])
        self.assertEqual((self.root / "yosys.log").read_bytes(), b"Timed out")

    def test_non_object_report(self):
        case = bench.adder("ripple", 16)
        bench.prepare_project(self.root)
        (self.root / "raw").mkdir()
        for raw in (b"[]", b"null"):
            with patch.object(bench, "run", return_value=(0, raw, b"")), redirect_stdout(io.StringIO()):
                result = bench.synthesize(case, self.root, self.root, 1)
            self.assertEqual(result["status"], "invalid_report")
            self.assertEqual((self.root / result["raw_report"]).read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
