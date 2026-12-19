#!/usr/bin/env python3
"""Check the exported floating-point datapaths with Icarus and exact rational arithmetic."""

from fractions import Fraction
from itertools import product
from pathlib import Path
import random
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SEED = 42
PRESETS = {(5, 10): "FP16", (8, 7): "BF16", (8, 23): "FP32", (11, 52): "FP64"}
FORMATS = (*PRESETS, (2, 2), (2, 52), (11, 2))
INVALID, DIV_ZERO, OVERFLOW, UNDERFLOW, INEXACT = 16, 8, 4, 2, 1
UNORDERED, LT, EQ, GT = 8, 4, 2, 1


class Binary:
    def __init__(self, exponent, fraction):
        self.width = 1 + exponent + fraction
        self.sign = 1 << (self.width - 1)
        self.hidden = 1 << fraction
        self.inf = self.sign - self.hidden
        self.nan = self.inf + self.hidden // 2
        self.bias = (1 << (exponent - 1)) - 1
        self.unit = Fraction(1, self.hidden << (self.bias - 1))

    def magnitude(self, bits):
        exponent, fraction = divmod(bits, self.hidden)
        if not exponent:
            return fraction * self.unit
        return ((self.hidden + fraction) << (exponent - 1)) * self.unit

    def encode(self, value, sign):
        # In units of the smallest subnormal, spacing doubles at each
        # power of two above the first normal binade. Round exactly once.
        units = value / self.unit
        shift = max(0, int(units / self.hidden).bit_length() - 1)
        scaled = units / (1 << shift)
        nearest = round(scaled)
        bits = shift * self.hidden + nearest
        if bits >= self.inf:
            return sign | self.inf, OVERFLOW | INEXACT
        flags = 0
        if nearest != scaled:
            flags = INEXACT | (UNDERFLOW if bits < self.hidden else 0)
        return sign | bits, flags

    def reference(self, op, a, b):
        if op == "sub":
            b ^= self.sign
        sa, sb = a & self.sign, b & self.sign
        x, y = a ^ sa, b ^ sb
        if max(x, y) > self.inf:
            signaling = any(self.inf < n < self.nan for n in (x, y))
            return (UNORDERED if op == "compare" else self.nan), INVALID if signaling else 0
        if op == "compare":
            # Signed ranks put infinities at the ends and both zeros at zero.
            left, right = (-x if sa else x), (-y if sb else y)
            return (LT if left < right else GT if left > right else EQ), 0
        if op in ("add", "sub"):
            if x == y == self.inf and sa != sb:
                return self.nan, INVALID
            if max(x, y) == self.inf:
                return (a if x == self.inf else b), 0
            # Only the sum of two negative zeros produces negative zero.
            value = (-1 if sa else 1) * self.magnitude(x) + (-1 if sb else 1) * self.magnitude(y)
            sign = self.sign if value < 0 else (sa & sb if not value else 0)
            return self.encode(abs(value), sign)
        sign = sa ^ sb
        if op == "mul":
            if max(x, y) == self.inf:
                if min(x, y) == 0:
                    return self.nan, INVALID
                return sign | self.inf, 0
            return self.encode(self.magnitude(x) * self.magnitude(y), sign)
        if x == y and x in (0, self.inf):
            return self.nan, INVALID
        if x == self.inf:
            return sign | self.inf, 0
        if not y:
            return sign | self.inf, DIV_ZERO
        if y == self.inf:
            return sign, 0
        return self.encode(self.magnitude(x) / self.magnitude(y), sign)

    def pairs(self):
        if self.width == 5:
            yield from product(range(32), repeat=2)
            return
        rng = random.Random(SEED)
        one = self.bias * self.hidden
        edges = {0, 1, 2, self.hidden - 1, self.hidden, self.hidden + 1,
                 one - self.hidden, one - 1, one, one + 1, one + self.hidden,
                 self.inf - 1, self.inf, self.inf + 1, self.nan, self.sign - 1}
        # Include half an ulp at one when the format can represent it.
        if self.bias > 1:
            edges.add(self.encode(Fraction(1, 2 * self.hidden), 0)[0])
        yield from product(sorted(edges | {x | self.sign for x in edges}), repeat=2)
        # A product halfway between maximum subnormal and minimum normal,
        # and division ties on either side of the first subnormal.
        if self.bias > 1:
            yield self.hidden, one - 1
            yield one, (one - 2 * self.hidden) - 1
        yield 1, one + self.hidden
        yield 3, one + self.hidden
        # Exercise the addition overflow midpoint and both adjacent values.
        half_ulp = self.encode(self.unit * (1 << (2 * self.bias - 2)), 0)[0]
        for delta in (-1, 0, 1):
            yield self.inf - 1, half_ulp + delta
        alternating = int("10" * ((self.width + 1) // 2), 2) >> (self.width % 2)
        yield alternating, (2 * self.sign - 1) ^ alternating
        for _ in range(2048):
            yield rng.getrandbits(self.width), rng.getrandbits(self.width)


def make_testbench(exponent, fraction):
    preset = PRESETS.get((exponent, fraction))
    params = f".FORMAT(math_fp_pkg::{preset})" if preset else ".EXP_WIDTH(E), .FRAC_WIDTH(F)"
    yield f"module tb; localparam E = {exponent}, F = {fraction}, W = 1 + E + F; logic [W-1:0] a, b;"
    yield "logic clk = 0, rst = 1, i_valid = 0;"
    for op, module, extra in (
        ("add", "add_sub", ".i_subtract(1'b0),"),
        ("sub", "add_sub", ".i_subtract(1'b1),"),
        ("mul", "mul", ""),
        ("div", "div", ".o_div_zero(div[3]),"),
    ):
        yield f"wire [W+4:0] {op};"
        if op != "div":
            yield f"assign {op}[3] = 1'b0;"
        yield f"""math_fp_{module} #({params}) dut_{op} (
            .a, .b, {extra} .o_result({op}[W+4:5]), .o_invalid({op}[4]),
            .o_overflow({op}[2]), .o_underflow({op}[1]), .o_inexact({op}[0]));"""
        if op != "div":
            yield f"""wire [W+4:0] pipe_{op};
                wire valid_{op};
                assign pipe_{op}[3] = 1'b0;
                math_fp_pipe_{module} #({params}) pipeline_{op} (
                    .clk, .rst, .i_valid, .o_valid(valid_{op}), .a, .b, {extra}
                    .o_result(pipe_{op}[W+4:5]), .o_invalid(pipe_{op}[4]),
                    .o_overflow(pipe_{op}[2]), .o_underflow(pipe_{op}[1]), .o_inexact(pipe_{op}[0]));"""
    yield f"""wire [8:0] cmp;
        assign cmp[3:0] = 0;
        math_fp_compare #({params}) dut_compare (
            .a, .b, .o_unordered(cmp[8]), .o_lt(cmp[7]), .o_eq(cmp[6]), .o_gt(cmp[5]), .o_invalid(cmp[4]));
        integer fd;
        task tick;
            #1 clk = 1;
            #1 clk = 0;
        endtask
        initial begin
            #1 rst = 0;
            tick();
            rst = 1;
            fd = $fopen("pairs.txt", "r");
            while ($fscanf(fd, "%h %h", a, b) == 2) begin
                i_valid = 1;
                tick();
                $display("%h %h %h %h %h %b%b%b %h %h %h", add, sub, mul, div, cmp,
                         valid_add, valid_sub, valid_mul, pipe_add, pipe_sub, pipe_mul);
            end
            i_valid = 0;
            repeat (3) begin
                tick();
                $display("- - - - - %b%b%b %h %h %h", valid_add, valid_sub, valid_mul,
                         pipe_add, pipe_sub, pipe_mul);
            end
        end
    endmodule"""


def check(directory, exponent, fraction):
    fmt = Binary(exponent, fraction)
    pairs = list(fmt.pairs())
    (directory / "pairs.txt").write_text("".join(f"{a:x} {b:x}\n" for a, b in pairs))
    (directory / "tb.sv").write_text("\n".join(make_testbench(exponent, fraction)))
    fp = directory / "target/fp"
    package = fp / "fp_pkg.sv"
    sources = sorted(set(fp.glob("*.sv")) - {package})
    compile_rtl = subprocess.run(
        ["iverilog", "-g2012", "-s", "tb", "-o", "sim", package, "tb.sv", "target/mul/comb/mul_inferred.sv", *sources],
        cwd=directory, stderr=subprocess.PIPE, text=True,
    )
    if compile_rtl.returncode:
        raise RuntimeError(compile_rtl.stderr)
    output = subprocess.check_output(["vvp", "sim"], cwd=directory, text=True, timeout=120)
    rows = [row.split() for row in output.splitlines()]
    # Sample after the rising edge. A three-register pipeline presents the
    # first output after edge 2, ready for downstream capture at edge 3.
    for i, row in enumerate(rows):
        valid = "111" if 2 <= i < len(pairs) + 2 else "000"
        if row[5] != valid:
            raise AssertionError(f"E={exponent} F={fraction} edge={i} valid={row[5]} expected={valid}")
    for i, ((a, b), row) in enumerate(zip(pairs, rows[:-3], strict=True)):
        for op, actual in zip(("add", "sub", "mul", "div", "compare"), row[:5], strict=True):
            bits, flags = fmt.reference(op, a, b)
            expected = (bits << 5) | flags
            if "x" in actual or "z" in actual or int(actual, 16) != expected:
                raise AssertionError(f"{op} E={exponent} F={fraction} seed={SEED} a={a:x} b={b:x} "
                                     f"expected result|flags={expected:x} actual={actual}")
        if rows[i + 2][6:] != row[:3]:
            raise AssertionError(f"pipeline E={exponent} F={fraction} seed={SEED} a={a:x} b={b:x} "
                                 f"expected add,sub,mul={row[:3]} actual={rows[i + 2][6:]}")
    print(f"E={exponent} F={fraction}: {len(pairs)} pairs passed combinational and pipeline checks "
          f"(seed {SEED})", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        subprocess.run(["veryl", "build", "--quiet", "--out-dir", directory], cwd=ROOT, check=True)
        for exponent, fraction in FORMATS:
            check(directory, exponent, fraction)
