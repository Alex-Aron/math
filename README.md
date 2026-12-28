# math

`math` is a [Veryl](https://veryl-lang.org/) library of synthesizable arithmetic circuits. Swap a ripple adder for a parallel-prefix adder without changing the operands, result width, or test vectors. Use the [Sky130 estimates](#sky130-estimates) to compare power, performance, and area (PPA) for specific configurations.

## Getting started

The [CI workflow](.github/workflows/verify.yml) uses **Veryl 0.23.0**. Choose one dependency in your project's `Veryl.toml`.

**GitHub dependency.** Pin 0.3.0 for [binary floating point](#binary-floating-point) and the Veryl synthesis fixes for `add_carry_skip` and `div_restoring`. [Veryl.pub](Veryl.pub) maps published versions to Git revisions.

```toml
[dependencies]
math = { github = "Alex-Aron/math", version = "=0.3.0" }
```

**Local checkout.** Use a path dependency to test changes directly from a sibling checkout.

```toml
[dependencies]
math = { path = "../math" }
```

### Select an architecture

This eight-bit adder keeps the carry in bit 8. Change `KIND` to `adder_kind::RIPPLE` to switch architectures at elaboration.

```veryl
import math::adder_pkg::adder_kind;

module add_bytes (
    a     : input  logic<8>,
    b     : input  logic<8>,
    cin   : input  logic   ,
    result: output logic<9>,
) {
    inst add: math::full_add #( WIDTH: 8, KIND: adder_kind::KOGGE_STONE ) ( a, b, cin, result );
}
```

### Choose an interface

| Operation | Combinational | Fixed latency | Ready/valid |
| --- | --- | --- | --- |
| [Addition and subtraction](#combinational-adders) | `comb_adder`, `full_add`, `add_sub`, [`compressor_3_2`](#primitives) | — | — |
| [Integer multiplication](#integer-multipliers) | `comb_multiplier`, `full_mul` | `pipe_multiplier`, `mul_registered` | `iter_multiplier` |
| [Division and square root](#division-fixed-point-and-dsp) | `sqrt_digit_by_digit` | — | `iter_divider` |
| [Fixed point and DSP](#fixed-point-and-dsp) | `fixed_rescale`, `sum_wallace`, `mac`, `dot_product` | — | — |
| [Binary floating point](#binary-floating-point) | `fp_add_sub`, `fp_mul`, `fp_div`, `fp_compare` | `pipe_fp_add_sub`, `pipe_fp_multiplier` | — |

Names starting with `comb_`, `pipe_`, or `iter_` are prototypes for generic consumers. Instantiate a concrete module such as `math::add_ripple` directly or pass it to a generic consumer. Use positive word widths and term counts. Check parameter ranges at the call site because elaboration catches only some invalid configurations.

For other workflows, see [SystemVerilog integration](#systemverilog-integration), [API documentation](#api-documentation), [verification and synthesis](#verification-and-synthesis), and the [contributor guide](AGENTS.md).

## Combinational adders

[`math::comb_adder`](src/add/comb_adder.veryl) takes two unsigned `WIDTH`-bit operands and a one-bit `cin`. `WIDTH` defaults to 16. The low `WIDTH` bits of `a + b + cin` appear on `sum`. The high bit `cout` reports unsigned carry. For signed overflow, use `add_sub`.

| Module | Architecture |
| --- | --- |
| [`math::add_inferred`](src/add/add_inferred.veryl) | Native addition operator with explicit width and carry-in handling |
| [`math::add_ripple`](src/add/add_ripple.veryl) | One structural carry stage per bit, connected from LSB to MSB |
| [`math::add_brent_kung`](src/add/add_brent_kung.veryl) | Sparse parallel-prefix network with an upsweep and downsweep |
| [`math::add_kogge_stone`](src/add/add_kogge_stone.veryl) | Parallel-prefix network with doubling carry distance at each stage |
| [`math::add_sklansky`](src/add/add_sklansky.veryl) | Parallel-prefix network that broadcasts the lower half-group prefix at each stage |
| [`math::add_han_carlson`](src/add/add_han_carlson.veryl) | Sparse-2 parallel-prefix network with a pair reduction and local carry completion |
| [`math::add_carry_select`](src/add/add_carry_select.veryl) | Four-bit blocks that precompute both carry-in cases above the first block |
| [`math::add_carry_skip`](src/add/add_carry_skip.veryl) | Four-bit ripple blocks with a carry bypass when every bit propagates |

Instantiate a concrete adder to get separate `sum` and `cout` ports.

```veryl
inst add: math::add_ripple #( WIDTH: 8 ) ( a, b, cin, sum, cout );
```

Both wrappers use [`math::adder_pkg::adder_kind`](src/add/adder_pkg.veryl) for `KIND`, which defaults to `INFERRED`.

- [`math::full_add`](src/add/full_add.veryl) packs `cout` above `sum` in a `WIDTH + 1`-bit `result`.
- [`math::add_sub`](src/add/add_sub.veryl) computes `a + b + i_cin` when `i_subtract` is low and `a - b - i_cin` when high. `i_cin` defaults to zero. `o_result` wraps to `WIDTH` bits. `o_carry` reports carry on addition and `o_borrow` reports borrow on subtraction. The inactive flag is zero. `o_overflow` reports signed overflow in either mode.

The [adder benchmark](bench/adder/src/bench_adder.veryl) accepts any implementation of `math::comb_adder` as a generic argument, for example `adder::<math::add_brent_kung, 16>`.

## Primitives

[`math::compressor_3_2`](src/primitives/compressor_3_2.veryl) is a combinational one-bit full adder. It takes three equal-weight input bits `a`, `b`, and `c`. The output `sum` stays in that column and `carry` goes in the next column, so `sum + 2 * carry = a + b + c`.

## Integer multipliers

All integer multipliers return the exact `A_WIDTH + B_WIDTH`-bit product on `p`. The two widths default to 16 each. `A_SIGNED` and `B_SIGNED` independently select two's-complement interpretation and default to `false`. Treat the product as signed if either operand is signed.

The [multiplier benchmark](bench/mul/src/bench_mul.veryl) shows how to use [`math::comb_multiplier`](src/mul/comb/comb_multiplier.veryl), [`math::pipe_multiplier`](src/mul/registered/pipe_multiplier.veryl), and [`math::iter_multiplier`](src/mul/iter_mul/iter_multiplier.veryl) as generic bounds. The standalone `mul_registered` wrapper adds a `KIND` parameter and is instantiated directly.

| Module | Contract | Architecture |
| --- | --- | --- |
| [`math::mul_inferred`](src/mul/comb/mul_inferred.veryl) | Combinational | Native multiplication baseline |
| [`math::mul_array`](src/mul/comb/mul_array.veryl) | Combinational | Radix-2 carry-save array |
| [`math::mul_wallace`](src/mul/comb/mul_wallace.veryl) | Combinational | Radix-2 Wallace carry-save tree |
| [`math::mul_dadda`](src/mul/comb/mul_dadda.veryl) | Combinational | Radix-2 Dadda column reduction tree |
| [`math::mul_booth4`](src/mul/comb/mul_booth4.veryl) | Combinational | Modified radix-4 Booth recoding with Wallace reduction |
| [`math::mul_registered`](src/mul/registered/mul_registered.veryl) | Fixed latency | Registered product from any `mul_kind` |
| [`math::mul_pipe_inferred`](src/mul/registered/mul_pipe_inferred.veryl) | Fixed latency | Registered inferred product |
| [`math::mul_pipe_wallace`](src/mul/registered/mul_pipe_wallace.veryl) | Fixed latency | Wallace carry-save levels split across register stages |
| [`math::mul_iter_shift_add`](src/mul/iter_mul/mul_iter_shift_add.veryl) | Ready/valid | Shift-and-add (`B_WIDTH` compute cycles) |

Instantiate an implementation directly, or use [`math::full_mul`](src/mul/comb/full_mul.veryl) with [`math::mul_pkg::mul_kind`](src/mul/comb/mul_pkg.veryl) to select a built-in combinational architecture at elaboration. `KIND` defaults to `INFERRED`. This example multiplies a signed 16-bit operand by an unsigned 8-bit operand and produces a signed 24-bit product.

```veryl
import math::mul_pkg::mul_kind;

module mixed_product (
    a: input  logic<16>,
    b: input  logic<8> ,
    p: output logic<24>,
) {
    inst product: math::full_mul #( A_WIDTH: 16, B_WIDTH: 8, A_SIGNED: true, KIND: mul_kind::DADDA ) ( a, b, p );
}
```

The array, Wallace, and Dadda implementations share the [radix-2 partial product generator](src/mul/comb/mul_radix2.veryl). The array reduces rows in a chain. [Wallace and Dadda](https://www.ece.ucdavis.edu/~vojin/CLASSES/EEC280/Fall99/Arith-Chapter-v6.PDF) use different reduction schedules. Wallace compresses triples of rows in parallel. Dadda reduces columns to successive height targets. Booth recodes overlapping triplets of multiplier bits before reducing the rows and sign corrections.

### Fixed-latency multipliers

All three accept one input per cycle without backpressure. `LATENCY` defaults to 1 and must be positive. A sample accepted at edge `n` with `i_valid` high can be captured with `o_valid` high at edge `n + LATENCY`. Reset flushes pending samples.

- `mul_registered` and `mul_pipe_inferred` compute the entire product in the first stage. Extra registers delay the product and valid bit together.
- `mul_pipe_wallace` splits the carry-save levels and final addition across stages. Intermediate registers store only potentially variable columns. Extra stages beyond the available split points delay the product.

For a continuous stream, Veryl lets you [omit both valid ports](https://doc.veryl-lang.org/book/05_language_reference/07_module.html#default-value-of-port). The input defaults high and the output is left open. Count `LATENCY` clocks from the first sample after reset. This instance uses three output registers with the default 16-bit operands.

```veryl
import math::mul_pkg::mul_kind;

inst product: math::mul_registered #( LATENCY: 3, KIND: mul_kind::DADDA ) ( clk, rst, a, b, p );
```

### Iterative multiplication and division

Both iterative units accept operands on an edge with `i_valid && o_ready` and transfer a result on an edge with `o_valid && i_ready`. While stalled, they hold `o_valid`, data, and any flags stable. Reset discards pending transactions. All clocked modules use Veryl's `reset` type governed by `[build].reset_type`.

| Module | First possible output for input at edge `n` | Minimum cycles between inputs |
| --- | --- | ---: |
| `mul_iter_shift_add` | `n + B_WIDTH + 1` | `B_WIDTH + 2` |
| `div_restoring` | `n + WIDTH + 1` | `WIDTH + 2` |

`mul_iter_shift_add` processes one bit of `b` per cycle with an `A_WIDTH + 1`-bit adder. It subtracts the last contribution when `B_SIGNED` is set. Putting the narrower factor on `b` reduces compute cycles.

The generated API pages include timing diagrams for [pipeline bubbles](src/mul/registered/mul_pipe_inferred.veryl) and [iterative stalls](src/mul/iter_mul/mul_iter_shift_add.veryl).

## Division, fixed point, and DSP

### Integer division and square root

[`math::div_restoring`](src/div/div_restoring.veryl) implements [`math::iter_divider`](src/div/iter_divider.veryl). Operands `a` and `b`, quotient `q`, and remainder `r` each have `WIDTH` bits (default 16). `SIGNED` defaults to `false`. Exceptions use the same [ready/valid timing](#iterative-multiplication-and-division) as ordinary division.

| Case | Quotient `q` | Remainder `r` | Flag raised |
| --- | --- | --- | --- |
| Ordinary division | `a / b` rounded toward zero | `a - q*b`, with the sign of `a` when nonzero | None |
| `b = 0` | All ones | `a` | `o_div_zero` |
| Signed minimum divided by −1 | Signed minimum | Zero | `o_overflow` |

[`math::sqrt_digit_by_digit`](src/sqrt/sqrt_digit_by_digit.veryl) computes the unsigned floor square root combinationally. `o_root` has `ceil(WIDTH/2)` bits. The exact `WIDTH`-bit remainder `o_remainder` equals `a - o_root²`.

### Fixed point and DSP

These combinational modules operate on integer encodings. An integer `x` with `FRAC` fractional bits represents `x * 2^(-FRAC)`.

| Module | Result |
| --- | --- |
| [`math::sum_wallace`](src/reduce/sum_wallace.veryl) | `o_sum` holds the sum of `COUNT` terms in `WIDTH + ceil(log2(COUNT))` bits. `SIGNED` applies to every term. |
| [`math::mac`](src/dsp/mac.veryl) | `o_acc` holds `i_acc + a*b` wrapped to `ACC_WIDTH` bits. `o_overflow` flags an out-of-range sum. Register the output externally to accumulate across cycles. |
| [`math::dot_product`](src/dsp/dot_product.veryl) | `o_sum` holds the full sum of `COUNT` products in `A_WIDTH + B_WIDTH + ceil(log2(COUNT))` bits. |
| [`math::fixed_rescale`](src/fixed/fixed_rescale.veryl) | `o_result` holds the rounded value in `O_WIDTH` bits. `o_overflow` reports overflow before saturation or wrapping. |

`mac` and `dot_product` select a multiplier with `KIND`. Both default to unsigned 8 × 8 products and use signed results when either input is signed. The MAC accumulator follows the same signedness. `ACC_WIDTH` defaults to the full product width and must be at least that wide.

`fixed_rescale` sets input and output signedness independently with `I_SIGNED` and `O_SIGNED`. Each fraction count (`I_FRAC`, `O_FRAC`) ranges from zero through its word width. [`math::fixed_pkg::round_kind`](src/fixed/fixed_pkg.veryl) selects `TRUNCATE` toward zero, `FLOOR` toward negative infinity, or `NEAREST_EVEN` (default). `SATURATE` defaults to `true`. Set it to `false` to wrap.

For a fixed-point dot product, use the integer encodings as operands. A signed 8-bit input with 7 fractional bits multiplied by a signed 8-bit coefficient with 6 fractional bits produces a product with 13 fractional bits. Four terms produce an 18-bit sum with the same 13 fractional bits. The converter below reduces the sum to a signed 8-bit output with 7 fractional bits, rounding to nearest even once and saturating.

```veryl
module scaled_dot (
    a         : input  logic<8> [4],
    b         : input  logic<8> [4],
    o_result  : output logic<8>    ,
    o_overflow: output logic       ,
) {
    var sum: logic<18>;
    inst dot: math::dot_product #(
        A_WIDTH : 8   ,
        B_WIDTH : 8   ,
        COUNT   : 4   ,
        A_SIGNED: true,
        B_SIGNED: true,
    ) (
        a         ,
        b         ,
        o_sum: sum,
    );
    inst quantize: math::fixed_rescale #(
        I_WIDTH : 18  ,
        O_WIDTH : 8   ,
        I_FRAC  : 13  ,
        O_FRAC  : 7   ,
        I_SIGNED: true,
        O_SIGNED: true,
    ) (
        i_value   : sum,
        o_result       ,
        o_overflow     ,
    );
}
```

## Binary floating point

Floating-point modules use the `fp_` prefix directly under `math::`. For example, `math::add_sub` and `math::fp_add_sub` both use `i_subtract` to select subtraction. The integer unit wraps its result and reports carry, borrow, and overflow. The floating-point unit rounds to the selected format and reports floating-point exceptions.

### Multiplier architecture

`fp_mul` and `fp_pipe_mul` accept the same [`math::mul_pkg::mul_kind`](src/mul/comb/mul_pkg.veryl) as `full_mul`. Choose `INFERRED` (default), `ARRAY`, `WALLACE`, `DADDA`, or `BOOTH4` with `KIND`. The selection happens at elaboration and preserves the result, flags, and pipeline latency.

The FP logic unpacks the operands, handles signs and exponents, then normalizes and rounds the exact product. Inside that logic, [`full_mul`](src/mul/comb/full_mul.veryl) multiplies two unsigned significands of `FRAC_WIDTH + 1` bits each. The leading bit is one for normal numbers and zero for subnormals. For example, FP32 uses a 24 × 24 integer multiplier with a 48-bit product. See the [architecture estimates](#floating-point-multiplier-estimates).

### Formats

The four combinational modules and two [pipelines](#floating-point-pipelines) take a `FORMAT` parameter of type [`math::fp_pkg::fp`](src/fp/fp_pkg.veryl). Operands and arithmetic results pack the sign, biased exponent, and stored fraction from most to least significant bit.

| Format in `math::fp_pkg` | Packed signal type | Total bits | Exponent bits | Fraction bits |
| --- | --- | ---: | ---: | ---: |
| `FP16` | `fp16` | 16 | 5 | 10 |
| `BF16` | `bf16` | 16 | 8 | 7 |
| `FP32` (default) | `fp32` | 32 | 8 | 23 |
| `FP64` | `fp64` | 64 | 11 | 52 |

Use the uppercase constant to select the arithmetic and the lowercase alias to declare packed signals. FP16 and BF16 both occupy 16 bits, so the port width alone cannot select the format. This example uses a Dadda tree for the 8 × 8 BF16 significand product.

```veryl
module bfloat_product (
    a          : input  math::fp_pkg::bf16,
    b          : input  math::fp_pkg::bf16,
    o_result   : output math::fp_pkg::bf16,
    o_invalid  : output logic             ,
    o_overflow : output logic             ,
    o_underflow: output logic             ,
    o_inexact  : output logic             ,
) {
    inst product: math::fp_mul #(
        FORMAT: math::fp_pkg::BF16            ,
        KIND  : math::mul_pkg::mul_kind::DADDA,
    ) (
        a            ,
        b            ,
        o_result     ,
        o_invalid    ,
        o_overflow   ,
        o_underflow  ,
        o_inexact    ,
    );
}
```

For a configurable wrapper, declare `param FORMAT: math::fp_pkg::fp = math::fp_pkg::FP32`, size signals with `logic<math::fp_pkg::width(FORMAT)>`, and pass `FORMAT` to each instance. See the [generic pipeline example](examples/test_fp_formats.veryl).

For custom formats, set `EXP_WIDTH` (2–11) and `FRAC_WIDTH` (2–52). Each explicit width overrides the corresponding default from `FORMAT`. The packed width is `1 + EXP_WIDTH + FRAC_WIDTH`. When overriding a width, size the ports from the effective widths.

The following helpers take a format in `math::fp_pkg`. They use the supplied format, so independent width overrides on a module do not affect their return values.

| Helper | Result | Example for `FP16` |
| --- | --- | --- |
| `width(format)` | Packed bits including sign | 16 |
| `exp_width(format)`, `frac_width(format)` | Stored field widths | 5, 10 |
| `bias(format)` | Exponent bias | 15 |
| `precision(format)` | Significand bits including the implicit bit | 11 |
| `inf(format)`, `qnan(format)` | Positive infinity and canonical quiet NaN, zero-extended to 64 bits | `0x7c00`, `0x7e00` |

### Combinational operations

| Module | Operation |
| --- | --- |
| [`math::fp_add_sub`](src/fp/comb/fp_add_sub.veryl) | `a + b` when `i_subtract` is low, `a - b` when high. Exact cancellation gives +0. Two negative zeros after applying the operation give −0. |
| [`math::fp_mul`](src/fp/comb/fp_mul.veryl) | `a * b` using the full significand product. For non-NaN results, the sign is the XOR of the inputs, including zero and infinity. |
| [`math::fp_div`](src/fp/comb/fp_div.veryl) | `a / b` using unrolled restoring division. The sign follows the same XOR rule. A finite nonzero dividend over zero returns signed infinity and sets `o_div_zero`. Infinity over zero returns signed infinity without raising this flag. |
| [`math::fp_compare`](src/fp/comb/fp_compare.veryl) | Exactly one of `o_lt`, `o_eq`, `o_gt`, and `o_unordered` is high. Signed zeros compare equal. Either NaN makes the comparison unordered. |

### Encoding and exceptions

For exponent field `e` and fraction field `f`, let `bias = 2^(EXP_WIDTH - 1) - 1` and `t = f / 2^FRAC_WIDTH`. Normal magnitudes are `(1 + t) * 2^(e - bias)`. An exponent of zero gives `t * 2^(1 - bias)`, including signed zero and subnormals. An all-ones exponent denotes infinity when the fraction is zero. Otherwise it denotes a NaN, quiet when the high fraction bit is set and signaling when clear.

Arithmetic rounds once to nearest, breaking ties toward even. The `math::fp_pkg::round_kind` enum defines `NEAREST_EVEN`, `NEAREST_AWAY`, `TOWARD_ZERO`, `TOWARD_POSITIVE`, and `TOWARD_NEGATIVE` for consumers. FP modules currently implement only `NEAREST_EVEN` and have no rounding-mode parameter.

Overflow returns signed infinity and sets both `o_overflow` and `o_inexact`. Otherwise `o_inexact` reports finite rounding loss. `o_underflow` requires both inexactness and a zero exponent after rounding. Exact subnormals raise no flags. Flags belong to the same operation as the result. In a pipeline, read them with `o_valid` high.

All six modules set `o_invalid` for a signaling NaN. Invalid arithmetic also includes opposite infinities in an effective sum, zero times infinity, zero divided by zero, and infinity divided by infinity. Invalid arithmetic and NaN inputs produce a positive quiet NaN with only the high fraction bit set. The library implements this specific rounding and NaN policy and makes no IEEE 754 conformance claim.

This binary16 example exposes all result and exception bits. The divider is fully combinational, so its critical path includes every quotient stage.

```veryl
inst quotient: math::fp_div #(
    FORMAT: math::fp_pkg::FP16,
) (
    a            ,
    b            ,
    o_result     ,
    o_invalid    ,
    o_div_zero   ,
    o_overflow   ,
    o_underflow  ,
    o_inexact    ,
);
```

### Floating-point pipelines

[`math::fp_pipe_add_sub`](src/fp/registered/fp_pipe_add_sub.veryl) implements [`math::pipe_fp_add_sub`](src/fp/registered/pipe_fp_add_sub.veryl). [`math::fp_pipe_mul`](src/fp/registered/fp_pipe_mul.veryl) implements [`math::pipe_fp_multiplier`](src/fp/registered/pipe_fp_multiplier.veryl). Each accepts **one operation per clock**. The result and four exception flags match the corresponding combinational module bit for bit. The adder samples `i_subtract` with the operands, so successive inputs can alternate between addition and subtraction.

`LATENCY` defaults to 3 and must be at least 1. A sample accepted with `i_valid` high at edge `n` can be captured downstream with `o_valid` high at edge `n + LATENCY`. For example, with the default latency, samples at edges 0, 1, and 3 produce transfers at edges 3, 4, and 6. The bubble at edge 2 reappears at edge 5. Reset clears only the valid bits and discards all pending samples. Ignore the result and flags while `o_valid` is low, including during pipeline fill after reset. There is no backpressure. Continuous streams may omit both valid ports and count clocks after reset.

This instance uses the default binary32 format.

```veryl
inst product: math::fp_pipe_mul #(
    LATENCY: 3,
) (
    clk          ,
    rst          ,
    i_valid      ,
    a            ,
    b            ,
    o_valid      ,
    o_result     ,
    o_invalid    ,
    o_overflow   ,
    o_underflow  ,
    o_inexact    ,
);
```

All configurations register the rounded result. The table shows the **additional internal registers** selected at elaboration.

| `LATENCY` | Add/subtract registers after | Multiply registers after |
| ---: | --- | --- |
| 1 | None | None |
| 2 | Significand addition or subtraction | Full significand product |
| 3 | Alignment, normalization | Full product, normalization |
| 4 | Magnitude sorting, alignment, normalization | Unpacking, full product, normalization |
| 5 | Magnitude sorting, alignment, significand arithmetic, normalization | Same as 4, plus one output delay |

Beyond five cycles for addition or four for multiplication, extra registers delay the result and flags. Every `KIND` keeps the full significand multiplication in one stage. The [pipeline estimates](#floating-point-pipeline-estimates) compare latency settings.

## SystemVerilog integration

Export synthesizable SystemVerilog and a relocatable filelist into a new directory. Veryl is required on the export machine. A downstream SystemVerilog project can use the resulting files directly.

```sh
python3 scripts/export_sv.py target/sv-export
cd target/sv-export
verilator --binary --timing --top-module registered_mul_tb -F math.f ../../examples/systemverilog/registered_mul_tb.sv
obj_dir/Vregistered_mul_tb
```

The [example](examples/systemverilog/registered_mul_tb.sv) compares mixed-sign products from registered Dadda and pipelined Wallace and checks a combinational Booth product. This build uses an active-low asynchronous reset. Connect `i_valid` explicitly in SystemVerilog, or tie it to `1'b1` for a continuous stream. The Veryl default is applied at Veryl instantiation sites.

For floating point, compile `math_fp_pkg` before its consumers as listed in `math.f`. Use named parameter overrides because `FORMAT` precedes `EXP_WIDTH` and `FRAC_WIDTH`.

## API documentation

Build and serve the grouped API docs from the project root.

```sh
python3 scripts/build_docs.py
python3 -m http.server --bind 127.0.0.1 --directory doc 8000
```

Open [the local docs](http://127.0.0.1:8000/) and expand **Modules**. The sidebar and module index group adders, multipliers, division, square roots, fixed point, floating point, reductions, DSP, and primitives. Integer multipliers and floating-point operations are grouped by timing contract. `veryl doc` generates the standard Veryl layout used by the registry. [Veryl documentation guide](https://doc.veryl-lang.org/book/06_development_environment/10_documentation.html) · [Registry workflow](https://github.com/veryl-lang/registry)

## Verification and synthesis

### Local checks

Run these checks from the repository root with Veryl 0.23.0 and Python 3.10+.

```sh
veryl fmt --check
veryl check
veryl test --seed 42
veryl test --4state --seed 42
veryl build
python3 -B scripts/test_bench.py
python3 -B scripts/test_report_ppa.py
```

| Check | Coverage |
| --- | --- |
| [Adders](examples/test_add.veryl) and [compressor](examples/test_compressor_3_2.veryl) | All operands and carry inputs at widths 1–4, directed and seeded cases up to 64 bits, and all eight compressor inputs. |
| [Multiplication](examples/test_mul_comb.veryl) and [sequential timing](examples/test_mul_seq.veryl) | Four signedness combinations across 15 width pairs, exhaustive 3 × 5 tests for every `full_mul` choice, pipeline delays, bubbles, iterative stalls, and reset. |
| [Integer operations](examples/test_integer.veryl) and [fixed point and DSP](examples/test_fixed_dsp.veryl) | Carry, borrow, overflow, division exceptions, square-root bounds, rounding, saturation, reductions, and accumulation. |
| [Floating-point arithmetic](examples/test_fp.veryl) and [comparison](examples/test_fp_compare.veryl) | Exhaustive six-bit arithmetic including all five multiplier kinds, five-bit comparisons, and directed binary32 cases. Run all floating-point tests with `veryl test --seed 42 -t test_fp`. |
| [Floating-point formats](examples/test_fp_formats.veryl) | Checks widths, biases, precisions, infinity, and quiet NaN for all four presets and interprets the same input bits as FP16 and BF16 through direct and generic instances. |
| [Floating-point pipelines](examples/test_fp_pipe.veryl) | Exhaustive six-bit streams at latencies 1, 2, 3, 4, 5, and 8, with bubbles, reset in flight, and directed binary16 cases using the default valid ports. Run `veryl test --seed 42 -t test_fp_pipe`. |
| [Synthesis regressions](scripts/test_bench.py) | Carry-skip sums and carries, signed divider exceptions and backpressure, binary16 arithmetic, comparisons and exception flags, FP16, BF16, and FP32 multiplier kinds, signed Wallace products, Wallace register counts, dot-product connectivity, and runner error handling. |

The gate tests use the [exact rational reference](scripts/test_fp.py) for binary16. Run `python3 scripts/test_fp.py` with Python 3.10+ and Icarus Verilog to check generated SystemVerilog across seven formats. CI runs `python3 scripts/test_fp.py --verilator`. Both paths check three-cycle add, subtract, and multiply streams with bubbles and reset in flight. They also repeat FP16 with `KIND = DADDA`.

[CI](.github/workflows/verify.yml) also checks formatting and analysis in both benchmark projects, builds the grouped API docs, and exports SystemVerilog. Verilator 5.054 lints all six FP modules and a signed 64 × 64 Wallace pipeline and runs the [multiplier integration test](#systemverilog-integration).

### Veryl 0.23.0 synthesis caveats

In the gate dump, an inline `'1` can become the integer `1` in a comparison or conditional result. The affected modules use explicitly sized constants. A generated multiplier driving an array element directly can also lose lanes. The gate tests trace all 64 input bits from the 18 outputs of `dot_product_8`. Native simulation alone missed these issues.

### Synthesis matrix

```sh
python3 scripts/bench.py --output target/ppa
```

Choose a new output directory for each run. Add `--match pipe_wallace` for a subset or `--match fp_` for floating point. Use `--match fp_pipe_` for all FP pipelines or `--match fp_mul_16` for the five binary16 combinational multiplier architectures. Add `--yosys` to check all seven structural 16-bit adders against the inferred adder using generated SystemVerilog in a temporary directory.

The [runner](scripts/bench.py) generates a temporary project with a path dependency on this checkout.

| Family | Configurations |
| --- | --- |
| Combinational integer | 8-, 16-, and 32-bit unsigned adders and equal-width multipliers, plus signed × unsigned 16 × 8 multipliers |
| Sequential integer multiplication | 8 × 8 and 16 × 16, unsigned two-cycle pipelines and output-registered Wallace, signed and unsigned shift-and-add |
| Floating point | Binary16 and binary32 add/subtract and multiply, combinational and at latencies 1–5. Binary16 also covers division and comparison. FP16, BF16, and FP32 compare all five multiplier kinds combinationally and at latency 3. |
| Other smoke tests | Add/subtract, restoring division, square root, rescaling, Wallace sum, MAC, and dot product |

`report.json` records the Git revision and dirty state, a SHA-256 digest of RTL files concatenated in path order, tool version, configuration, parameters, commands, and run status. Each raw tool report and diagnostic log lives under `raw/`. Compare results within a timing category and use an implementation tool for physical PPA.

Use the [reporter](scripts/report_ppa.py) to turn a saved run into `summary.csv` and `summary.md` in a new directory. It reads the embedded reports in `report.json`.

```sh
python3 scripts/report_ppa.py target/ppa/report.json --output target/ppa-summary
```

The summaries compare designs with matching interfaces, timing, and arithmetic parameters. They include area × delay and percentage differences from the inferred implementation when available. A Pareto flag marks designs for which no peer improves area, delay, or power without worsening another metric. Failed cases stay visible. Groups with failures or only one candidate receive no Pareto flags.

### Individual benchmark tops

Start each block in the repository root. The [adder tops](bench/adder/src/bench_adder.veryl) expose all inputs and outputs on identical 16-bit interfaces.

```sh
cd bench/adder
mkdir -p target/smoke
for arch in inferred ripple brent_kung kogge_stone sklansky han_carlson carry_select carry_skip; do
    veryl synth --quiet --top "bench_add_${arch}_16" --format json > "target/smoke/${arch}.json"
done
veryl synth --quiet --top bench_compressor_3_2 --format json > target/smoke/compressor_3_2.json
```

The ripple baseline uses inline full-adder equations. A trial that instantiated `compressor_3_2` at each ripple stage passed simulation and Yosys equivalence, but Veryl 0.23.0 reported only two cells for that 16-bit design. The standalone compressor has its own synthesis top.

The [multiplier benchmark project](bench/mul/src/bench_mul.veryl) binds implementations through all three multiplier prototypes (`comb_multiplier`, `pipe_multiplier`, and `iter_multiplier`). From the repository root, these runs produce comparable unsigned 8 × 8 combinational estimates and separate reports for the sequential implementations.

```sh
cd bench/mul
mkdir -p target/smoke
for impl in inferred array wallace dadda booth4 pipe_inferred registered_wallace pipe_wallace iter_shift_add; do
    veryl synth --quiet --top "bench_mul_${impl}_8" --format json > "target/smoke/${impl}.json"
done
```

### Sky130 estimates

These results use Veryl 0.23.0 with the [synthesis matrix](#synthesis-matrix). The RTL SHA-256 prefix in `report.json` is `49fba341ace7`. The estimator uses `sky130_fd_sc_hd` at `tt_025C_1v80` with an FO4 approximation and zero wire load. Power assumes 100 MHz and 0.10 switching activity. Area, delay, and power are tool estimates for these benchmark configurations. [Veryl synthesizer](https://doc.veryl-lang.org/book/06_development_environment/17_synthesizer.html)

#### 16-bit combinational adders

| Architecture | Cells | Area (µm²) | Delay (ns) | Power (µW) |
| --- | ---: | ---: | ---: | ---: |
| `add_inferred` | 131 | 923.75 | 0.58 | 10.706 |
| `add_ripple` | 48 | 460.00 | 1.74 | 5.299 |
| `add_brent_kung` | 74 | 595.00 | 0.88 | 6.952 |
| `add_kogge_stone` | 122 | 872.50 | 0.60 | 10.130 |
| `add_sklansky` | 81 | 651.25 | 0.74 | 7.562 |
| `add_han_carlson` | 85 | 666.25 | 0.70 | 7.714 |
| `add_carry_select` | 72 | 715.00 | 1.09 | 7.946 |
| `add_carry_skip` | 60 | 545.00 | 2.32 | 6.313 |

The inferred adder had the shortest estimated delay, and ripple had the lowest estimated area and power. The carry-skip estimate exceeded ripple on all three metrics. Its longest reported path passed through local ripple stages and bypass multiplexers.

#### 8 × 8 unsigned combinational multipliers

| Architecture | Cells | Area (µm²) | Delay (ns) | Power (µW) |
| --- | ---: | ---: | ---: | ---: |
| `mul_inferred` | 312 | 2362.50 | 1.86 | 27.200 |
| `mul_array` | 242 | 1905.00 | 2.08 | 21.492 |
| `mul_wallace` | 274 | 2095.00 | 1.62 | 23.788 |
| `mul_dadda` | 286 | 2152.50 | 1.60 | 24.346 |
| `mul_booth4` | 343 | 2797.50 | 1.87 | 32.815 |

The array had the lowest estimated area and power. Wallace and Dadda had shorter estimated paths than the inferred and array implementations in this run.

#### 8 × 8 unsigned sequential multipliers

| Architecture | Minimum cycles between inputs | Flip-flops | Area (µm²) | Delay (ns) | Power (µW) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `mul_pipe_inferred` with `LATENCY = 2` | 1 | 34 | 3127.50 | 1.86 | 122.495 |
| `mul_registered` with `KIND = WALLACE`, `LATENCY = 2` | 1 | 34 | 2860.00 | 1.62 | 119.083 |
| `mul_pipe_wallace` with `LATENCY = 2` | 1 | 51 | 3336.25 | 0.82 | 167.363 |
| `mul_iter_shift_add` | 10 | 30 | 1663.75 | 0.73 | 96.006 |

Delay is the estimated critical path within a clock cycle. The reported power assumes the same clock and activity for each implementation. Energy per multiplication also depends on the transaction rate and workload.

#### Floating-point multiplier estimates

These combinational FP32 estimates include unpacking, the 24 × 24 significand product, normalization, rounding, and exception flags. Run the matrix with `--match fp_mul_32` to reproduce this comparison.

| `KIND` | Cells | Area (µm²) | Delay (ns) | Power (µW) |
| --- | ---: | ---: | ---: | ---: |
| `INFERRED` | 4419 | 32255.00 | 9.89 | 368.347 |
| `ARRAY` | 3817 | 28265.00 | 13.27 | 320.091 |
| `WALLACE` | 4121 | 30188.75 | 9.71 | 342.837 |
| `DADDA` | 4044 | 29588.75 | 9.67 | 334.909 |
| `BOOTH4` | 4016 | 30403.75 | 9.70 | 355.048 |

In this run, Dadda had the shortest estimated combinational delay. The array used the least area and power. With `LATENCY = 3`, the array's estimated delay was 6.38 ns and the other four implementations each measured 4.15 ns.

#### Floating-point pipeline estimates

These binary32 tops expose all flags and valid ports. The multiply rows use `KIND = INFERRED`. All accept one independent operation per clock. Latency 1 registers the combinational result and provides the baseline. The table reports the estimated longest path within one cycle.

| Operation | Latency (cycles) | Flip-flops | Area (µm²) | Delay (ns) | Power (µW) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Add/subtract | 1 | 37 | 14297.50 | 9.57 | 259.674 |
| Add/subtract | 2 | 79 | 15245.00 | 6.30 | 377.410 |
| Add/subtract | 3 | 151 | 16865.00 | 4.15 | 579.211 |
| Multiply | 1 | 37 | 33087.50 | 9.89 | 472.050 |
| Multiply | 2 | 106 | 34642.50 | 6.91 | 665.467 |
| Multiply | 3 | 154 | 35725.00 | 4.15 | 800.019 |

In this sweep, latencies 4 and 5 added registers and left the estimated delay at 4.15 ns. A shorter path can support a faster clock. At the same clock rate, each configuration has the same peak throughput, and a dependent operation still waits for its input.

#### Wallace pipeline register counts

For unsigned 16 × 16 multiplication with `LATENCY = 2`, `mul_pipe_wallace` splits the tree after the fourth reduction level. The four intermediate rows have 30, 20, 21, and 16 potentially variable bits. Together with the 32-bit product and two valid bits, these require 121 flip-flops. Registering four full-width intermediate rows previously used 162 flip-flops in Veryl 0.23.0, including 41 with constant-zero inputs.

At each level, a sum column can be nonzero when any input bit can be one. A carry needs at least two such bits and moves one column left. The pipeline also tracks fixed ones from the signed correction row so it can reconnect constant columns without a register. The output-registered Wallace design stores two complete products and two valid bits for a total of 66 flip-flops. Both designs accept one input per cycle.
