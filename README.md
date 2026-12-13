# math

`math` is a Veryl arithmetic RTL library for comparing hardware architectures with a common arithmetic contract.

## Combinational adders

[`comb_adder`](src/add/comb_adder.veryl) defines the shared combinational interface. `WIDTH` defaults to 16 and must be at least 1. `a` and `b` are unsigned `WIDTH`-bit operands and `cin` is a one-bit carry-in. The `WIDTH`-bit `sum` and one-bit `cout` together represent the full unsigned result `a + b + cin`. `cout` is the high bit of that result.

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

A consumer can instantiate an implementation directly.

```veryl
inst add: math::add_ripple #(WIDTH: 8) (a, b, cin, sum, cout);
```

Use [`math::full_add`](src/add/full_add.veryl) to select any built-in architecture and get a single `WIDTH + 1`-bit result with carry-out in the high bit. `KIND` defaults to `INFERRED`. Selection occurs at elaboration.

```veryl
import math::adder_pkg::adder_kind;

inst add: math::full_add #( WIDTH: 8, KIND: adder_kind::KOGGE_STONE ) ( a, b, cin, result );
```

Reusable consumers can take the implementation as a generic argument bounded by `math::comb_adder`. The [benchmark project](bench/adder/src/bench_adder.veryl) uses this pattern for all eight implementations, for example `adder::<math::add_brent_kung, 16>`. A new architecture can implement the prototype and plug into the same consumer.

## Primitives

[`math::compressor_3_2`](src/primitives/compressor_3_2.veryl) is a combinational one-bit full adder. It takes three equal-weight input bits `a`, `b`, and `c`. The output `sum` stays in that column and `carry` goes in the next column, so `sum + 2 * carry = a + b + c`.

## Integer multipliers

All multipliers share independent positive operand widths defaulting to 16. [`comb_multiplier`](src/mul/comb/comb_multiplier.veryl), [`pipe_multiplier`](src/mul/registered/pipe_multiplier.veryl), and [`iter_multiplier`](src/mul/iter_mul/iter_multiplier.veryl) define the combinational, fixed-latency, and ready/valid contracts for direct instantiation or generic bounds. The named `A_SIGNED` and `B_SIGNED` parameters default to `false` and independently select two’s-complement interpretation. The exact product `p` has `A_WIDTH + B_WIDTH` bits and is interpreted as signed when either operand is signed.

| Module | Contract | Architecture |
| --- | --- | --- |
| [`math::mul_inferred`](src/mul/comb/mul_inferred.veryl) | Combinational | Native multiplication baseline |
| [`math::mul_array`](src/mul/comb/mul_array.veryl) | Combinational | Radix-2 carry-save array |
| [`math::mul_wallace`](src/mul/comb/mul_wallace.veryl) | Combinational | Radix-2 Wallace carry-save tree |
| [`math::mul_dadda`](src/mul/comb/mul_dadda.veryl) | Combinational | Radix-2 Dadda column reduction tree |
| [`math::mul_registered`](src/mul/registered/mul_registered.veryl) | Fixed latency (`LATENCY >= 1`) | Registered product from any `mul_kind` |
| [`math::mul_pipe_inferred`](src/mul/registered/mul_pipe_inferred.veryl) | Fixed latency (`LATENCY >= 1`) | Registered inferred product |
| [`math::mul_iter_shift_add`](src/mul/iter_mul/mul_iter_shift_add.veryl) | Ready/valid iterative | Shift-and-add (`B_WIDTH` compute cycles) |

Instantiate an implementation directly, or use [`math::full_mul`](src/mul/comb/full_mul.veryl) with `mul_pkg::mul_kind` to select a built-in combinational architecture at elaboration. `KIND` defaults to `INFERRED`. This example multiplies a signed 16-bit operand by an unsigned 8-bit operand and produces a signed 24-bit product.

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

The array reduces radix-2 partial products in a carry-save chain. Wallace compresses available triples of rows in parallel. Dadda reduces individual columns to predetermined height targets. The three structural combinational architectures share the signed partial-product generator. [Wallace and Dadda reduction](https://www.ece.ucdavis.edu/~vojin/CLASSES/EEC280/Fall99/Arith-Chapter-v6.PDF)

`mul_registered` accepts one input per cycle. A downstream register can capture an input sampled at edge `n` at edge `n + LATENCY`. `LATENCY` defaults to 1, which registers the complete product once. Additional stages delay the product and valid bit together. The full multiplication remains in the first stage. `mul_pipe_inferred` uses the same pipeline with the inferred implementation and satisfies the `pipe_multiplier` prototype.

For a continuous stream, omit `i_valid` and `o_valid`. The input defaults high and the output is left open. Start capturing results `LATENCY` clocks after the first sample after reset. Connect the valid ports to track bubbles when inputs are intermittent. This instance uses Dadda with the default 16-bit operands and three product registers. [Veryl port defaults](https://doc.veryl-lang.org/book/05_language_reference/07_module.html#default-value-of-port)

```veryl
import math::mul_pkg::mul_kind;

inst product: math::mul_registered #( LATENCY: 3, KIND: mul_kind::DADDA ) ( clk, rst, a, b, p );
```

`iter_multiplier` accepts operands when the input `i_valid` and output `o_ready` are high at a sampling edge. It transfers a product when the output `o_valid` and input `i_ready` are high. `mul_iter_shift_add` consumes `B_WIDTH` compute cycles after acceptance. The earliest output transfer is `B_WIDTH + 1` cycles after the input transfer, and the minimum initiation interval is `B_WIDTH + 2`. Data and `o_valid` hold while stalled. Both sequential interfaces use Veryl’s generic `reset` type (governed by `[build].reset_type`) to flush transactions.

When migrating named connections from published `0.1.0`, connect the old `i_ready` signal to `o_ready` and the old `o_ready` signal to `i_ready`.

The [registered multiplier WaveDrom example](src/mul/registered/mul_pipe_inferred.veryl) shows back-to-back inputs and a bubble. The [iterative example](src/mul/iter_mul/mul_iter_shift_add.veryl) shows computation, stalls, and output transfer. Both render on their generated API pages.

## API documentation

Build and serve the grouped API docs from the project root.

```sh
python3 scripts/build_docs.py
python3 -m http.server --bind 127.0.0.1 --directory doc 8000
```

Open [the local docs](http://127.0.0.1:8000/) and expand **Modules**. The sidebar and module index group adders, multipliers, and primitives. Multipliers are grouped by timing contract. `veryl doc` generates the standard Veryl layout used by the registry. [Veryl documentation guide](https://doc.veryl-lang.org/book/06_development_environment/10_documentation.html) · [Registry workflow](https://github.com/veryl-lang/registry)

## Verification and synthesis

Run `veryl check`, `veryl test --seed 42`, `veryl build`, and `veryl doc` from the project root. The [adder test](examples/test_add.veryl) uses a shared generic harness and a widened reference. It exhausts all operand pairs and carry inputs for widths 1 through 4 and runs directed and seeded vectors across 16 widths up to 64. The [compressor test](examples/test_compressor_3_2.veryl) covers all eight input patterns.

The benchmark tops bind identical 16-bit interfaces with all inputs and outputs exposed. Run them from the project root with Veryl 0.23.0.

```sh
cd bench/adder
mkdir -p target/smoke
for arch in inferred ripple brent_kung kogge_stone sklansky han_carlson carry_select carry_skip; do
    veryl synth --quiet --top "bench_add_${arch}_16" --format json > "target/smoke/${arch}.json"
done
veryl synth --quiet --top bench_compressor_3_2 --format json > target/smoke/compressor_3_2.json
```

The ripple baseline uses inline full-adder equations. A trial that instantiated `compressor_3_2` at each ripple stage passed simulation and Yosys equivalence, but Veryl 0.23.0 reported only two cells for that 16-bit design. The standalone compressor has its own synthesis top.

The [multiplier tests](examples/test_mul_comb.veryl) check all four signedness combinations against widened multiplication across 15 width pairs, including exhaustive small cases. They also exhaust all inputs for every `full_mul` choice at 3 × 5 bits. The [sequential tests](examples/test_mul_seq.veryl) verify pipeline delays and bubbles, iterative transfer timing and stalls, and reset during pending work.

The [multiplier benchmark project](bench/mul/src/bench_mul.veryl) binds implementations through all three multiplier prototypes (`comb_multiplier`, `pipe_multiplier`, and `iter_multiplier`). From that project's directory, these runs produce comparable unsigned 8 × 8 combinational estimates and separate reports for the sequential implementations.

```sh
mkdir -p target/smoke
for impl in inferred array wallace dadda pipe_inferred iter_shift_add; do
    veryl synth --quiet --top "bench_mul_${impl}_8" --format json > "target/smoke/${impl}.json"
done
```

### Sky130 estimates

These results use Veryl 0.23.0 and the RTL at `85ebf29`. The estimator uses `sky130_fd_sc_hd` at `tt_025C_1v80` with an FO4 approximation and zero wire load. Power assumes 100 MHz and 0.10 switching activity. Area, delay, and power are tool estimates for these benchmark configurations. [Veryl synthesizer](https://doc.veryl-lang.org/book/06_development_environment/17_synthesizer.html)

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
| `add_carry_skip` | 72 | 575.00 | 2.32 | 6.530 |

The inferred adder had the shortest estimated delay, and ripple had the lowest estimated area and power. The carry-skip estimate exceeded ripple on all three metrics. Its longest reported path passed through local ripple stages and bypass multiplexers.

#### 8 × 8 unsigned combinational multipliers

| Architecture | Cells | Area (µm²) | Delay (ns) | Power (µW) |
| --- | ---: | ---: | ---: | ---: |
| `mul_inferred` | 312 | 2362.50 | 1.86 | 27.200 |
| `mul_array` | 242 | 1905.00 | 2.08 | 21.492 |
| `mul_wallace` | 274 | 2095.00 | 1.62 | 23.788 |
| `mul_dadda` | 286 | 2152.50 | 1.60 | 24.346 |

The array had the lowest estimated area and power. Wallace and Dadda had shorter estimated paths than the inferred and array implementations in this run.

#### 8 × 8 unsigned sequential multipliers

| Architecture | Minimum cycles between inputs | Flip-flops | Area (µm²) | Delay (ns) | Power (µW) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `mul_pipe_inferred` with `LATENCY = 2` | 1 | 34 | 3127.50 | 1.86 | 122.495 |
| `mul_iter_shift_add` | 10 | 45 | 2748.75 | 0.83 | 146.711 |

Delay is the estimated critical path within a clock cycle. The reported power assumes the same clock and activity for both implementations. Energy per multiplication also depends on the transaction rate and workload.
