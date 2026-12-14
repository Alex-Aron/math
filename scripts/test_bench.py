"""Regression tests for the synthesis runner and Veryl 0.23.0 gate output."""

from contextlib import redirect_stdout
import io
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import bench


class BenchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def gate_ir(self, case):
        bench.prepare_project(self.root)
        (self.root / "src/top.veryl").write_text(case.veryl())
        code, stdout, stderr = bench.run(
            ["veryl", "synth", "--quiet", "--top", case.top, "--dump-ir"], self.root, 120
        )
        self.assertEqual(code, 0, stderr.decode())
        return stdout.decode()

    def test_wallace_pipeline_registers(self):
        ir = self.gate_ir(bench.multiplier("pipe_wallace", 16, 16, sequential=True))
        # At the two-cycle split the four rows occupy 30 + 20 + 21 + 16 columns.
        data = re.findall(r"ff\d+ .* <= \([^)]*\) (n\d+) ", ir)
        self.assertEqual(len(data), 87 + 32 + 2)
        self.assertFalse({"n0", "n1"}.intersection(data), "constant input to pipeline register")

    def test_dot_product_connectivity(self):
        # Simulation passes even when direct array port connections lose three lanes in synth.
        case = next(case for case in bench.smoke_cases() if case.top == "dot_product_8")
        ir = self.gate_ir(case)
        ports = {
            name: re.findall(r"n\d+", nets)
            for name, nets in re.findall(r"(?:input|output) (\w+) : \{([^}]+)\}", ir)
        }
        drivers = {
            net: re.findall(r"n\d+", args)
            for net, args in re.findall(r"(n\d+) = \w+\(([^)]*)\)", ir)
        }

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
                pending.extend(drivers.get(net, ()))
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
