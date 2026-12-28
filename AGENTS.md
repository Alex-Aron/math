# Contributing to math

`math` is a reusable arithmetic RTL library written in Veryl. Its purpose is to let users compare hardware architectures for the same arithmetic operation under the same contract. Prioritize bit-exact results, consistent interfaces, meaningful architectural differences, reproducible verification and synthesis, then readability and portability.

Use the [README](README.md) for the public API, examples, and measured configurations. This guide covers how to change and verify the library.

## Working in this repository

### Before editing

1. Read this guide, any more specific instructions, [Veryl.toml](Veryl.toml), the README, and the relevant RTL and tests.
2. Inspect `git status --short`, `git diff`, and `git diff --cached`. Preserve existing work, including untracked files and changes by other agents.
3. Run `veryl --version`. [CI](.github/workflows/verify.yml) uses Veryl 0.23.0. Check command help, official documentation, and working examples before using unfamiliar flags or language constructs.
4. Identify the arithmetic contract and affected modules. For substantial changes, outline a short implementation and verification plan.

[Veryl.pub](Veryl.pub) records release revisions. [Veryl.toml](Veryl.toml) describes the working package. Check the recorded revision before describing a feature as released. The [local path dependency](README.md#getting-started) includes floating point and the carry-skip and divider synthesis fixes that postdate 0.2.1.

### Scope and handoff

- Keep changes small and independently testable. Finish one component at a time. Follow existing conventions and report discrepancies before restructuring.
- Keep production RTL, tests, benchmarks, and documentation separate. Avoid unrelated refactoring, formatting churn, placeholder modules, and empty directories.
- Obtain maintainer approval before adding dependencies, changing the toolchain or license, or redesigning public APIs. Do not publish packages, push commits, create tags, or perform destructive Git operations unless explicitly requested.
- Report changed files, arithmetic decisions, exact verification commands and results, blockers, and suggested next work. Distinguish failed checks from checks you could not run. Never invent syntax, results, measurements, or proof claims.
- Update the existing status document if present. If several agents are active and no such document exists, propose a shared `STATUS.md` before creating a planning system.

## Repository layout

[Veryl.toml](Veryl.toml) limits production sources to `src/`. Veryl discovers native tests in `examples/` and excludes them from the production filelist and API docs. Generated RTL, reports, and local API docs belong in ignored output directories.

| Location | Contents | Native tests |
| --- | --- | --- |
| [`src/primitives/`](src/primitives/) | One-bit 3:2 compressor | [Compressor](examples/test_compressor_3_2.veryl) |
| [`src/add/`](src/add/) | Adder architectures, selector, and add/subtract | [Adders](examples/test_add.veryl), [integer operations](examples/test_integer.veryl) |
| [`src/mul/comb/`](src/mul/comb/) | Multiplier architectures, selector, and radix-2 helper | [Combinational products](examples/test_mul_comb.veryl) |
| [`src/mul/registered/`](src/mul/registered/), [`src/mul/iter_mul/`](src/mul/iter_mul/) | Registered products, split Wallace pipeline, and iterative shift-and-add | [Sequential products](examples/test_mul_seq.veryl) |
| [`src/div/`](src/div/), [`src/sqrt/`](src/sqrt/) | Restoring division and digit-by-digit square root | [Integer operations](examples/test_integer.veryl) |
| [`src/fixed/`](src/fixed/), [`src/reduce/`](src/reduce/), [`src/dsp/`](src/dsp/) | Fixed-point conversion, Wallace reduction, MAC, and dot product | [Fixed point and DSP](examples/test_fixed_dsp.veryl) |
| [`src/fp/`](src/fp/) | [`fp_pkg`](src/fp/fp_pkg.veryl), [combinational operations](src/fp/comb/), [pipelines and prototypes](src/fp/registered/), and [private helpers](src/fp/internal/) | [Formats](examples/test_fp_formats.veryl), [arithmetic](examples/test_fp.veryl), [comparison](examples/test_fp_compare.veryl), [pipelines](examples/test_fp_pipe.veryl) |

- [`bench/adder/`](bench/adder/) and [`bench/mul/`](bench/mul/) are independent Veryl projects with local path dependencies. They exercise public interfaces through concrete synthesis tops.
- [`scripts/`](scripts/) contains the synthesis matrix, gate and floating-point checks, grouped API documentation builder, and SystemVerilog exporter.
- [`examples/systemverilog/`](examples/systemverilog/) contains the Verilator integration test.

## Public interfaces

External projects use `math::`, as in `math::mul_dadda`. Reserve `$std::` for the built-in standard library. Export only intended modules, prototypes, packages, types, and constants. Keep implementation helpers private.

| Prototype | Implementations |
| --- | --- |
| [`comb_adder`](src/add/comb_adder.veryl) | [Eight combinational adders](README.md#combinational-adders) |
| [`comb_multiplier`](src/mul/comb/comb_multiplier.veryl) | [Five combinational multipliers](README.md#integer-multipliers) |
| [`pipe_multiplier`](src/mul/registered/pipe_multiplier.veryl) | `mul_pipe_inferred`, `mul_pipe_wallace` |
| [`iter_multiplier`](src/mul/iter_mul/iter_multiplier.veryl) | `mul_iter_shift_add` |
| [`iter_divider`](src/div/iter_divider.veryl) | `div_restoring` |
| [`pipe_fp_add_sub`](src/fp/registered/pipe_fp_add_sub.veryl) | `fp_pipe_add_sub` |
| [`pipe_fp_multiplier`](src/fp/registered/pipe_fp_multiplier.veryl) | `fp_pipe_mul` |

- Preserve port names, parameter semantics, output widths, and timing within each prototype. Verify interchangeable implementations in a real generic consumer, such as the [adder](bench/adder/src/bench_adder.veryl) or [multiplier](bench/mul/src/bench_mul.veryl) benchmark.
- Keep direct instantiation with named parameters available. `full_add` and `full_mul` select built-in architectures at elaboration through `adder_pkg::adder_kind` and `mul_pkg::mul_kind`. `mul_registered` adds `KIND` to the fixed-latency interface and is a standalone wrapper. Avoid premature selectors or global configuration packages.
- Use `snake_case` for files, modules, and signals. Use `UPPER_SNAKE_CASE` for parameters, constants, and enum members. Preserve shared names such as `a`, `b`, `p`, `clk`, and `rst`. Prefix additional inputs with `i_` and outputs with `o_`.
- Name architectures descriptively, as in `add_brent_kung` and `mul_booth4`. Use `_inferred` for native operator baselines.
- Floating-point modules use `math::fp_*` and their pipeline prototypes use `math::pipe_fp_*`. Keep format definitions in `math::fp_pkg`. Both FP multipliers use `mul_pkg::mul_kind` for the unsigned significand product through `full_mul`. Keep `FORMAT` independent of `KIND`. A change to `pipe_fp_multiplier` also affects external generic implementations.

### Sequential timing

Document reset behavior, latency, initiation interval, throughput, and backpressure. Use `clk` and Veryl's `reset` type for `rst`. Reset flushes pending transactions.

- **Fixed latency.** Accept one input per cycle without backpressure. A valid sample at edge `n` is ready for downstream capture at `n + LATENCY`. Require `LATENCY >= 1`. The default is 1 for integer multipliers and 3 for floating point. Delay valid bits, data, and flags together. Continuous Veryl streams can omit both valid ports and count clocks after reset.
- **Ready/valid.** Accept on `i_valid && o_ready` and transfer on `o_valid && i_ready` at the sampling edge. Hold data, flags, and `o_valid` stable under backpressure. Avoid combinational ready/valid loops. Check the [timing table](README.md#iterative-multiplication-and-division) for the first possible output and minimum interval between inputs, including division exceptions.

## Arithmetic contracts

Write the contract before implementing an architecture. Document operand interpretation, legal parameters, exact output width, overflow policy, timing, and exceptional cases in Veryl doc comments. Keep approximation opt-in and specify its domain, error bounds, and reference model.

### Combinational adders

- For `WIDTH >= 1`, `sum` holds the low `WIDTH` bits of `a + b + cin` and `cout` holds the unsigned carry. `full_add` packs the carry above the sum.
- `add_sub` uses `i_cin` as carry-in for addition and borrow-in for subtraction. Check the wrapped result, active-high carry or borrow, inactive flag of zero, and signed overflow separately. Document flag polarity for new subtractors.
- Cover width one, non-power-of-two prefix networks, and partial final blocks. The one-bit compressor must satisfy `sum + 2 * carry = a + b + c`.

### Integer multipliers

All integer multipliers take independent positive `A_WIDTH` and `B_WIDTH` (default 16) and independent `A_SIGNED` and `B_SIGNED` (default `false`). The exact product `p` has `A_WIDTH + B_WIDTH` bits. Interpret it as signed if either input is signed.

- Explicitly sign-extend signed operands and zero-extend unsigned operands for inferred mixed-sign multiplication. The [radix-2 generator](src/mul/comb/mul_radix2.veryl) inverts negative-weight digits and adds a width-limited correction. Booth uses radix-4 recoding.
- Separate partial product generation, reduction, and final carry propagation when useful. Reuse established generators and reducers. Reject unsupported combinations explicitly.
- Structural multipliers must not compute the main product with `*`. Use widened native multiplication for inferred baselines and independent references. Constant arithmetic for elaboration, indexing, or sizing is fine. Apply the same distinction to other structural operators.
- Preserve the distinction between registering a complete product and [splitting the Wallace tree](README.md#fixed-latency-multipliers). The iterative implementation processes one bit of `b` per cycle.
- For truncated products, state which bits are retained and whether they are exact. Discarded low columns may carry into retained high bits.

### Division, fixed point, and DSP

- **Division.** Signed quotients truncate toward zero. A nonzero remainder has the dividend's sign. Verify `a = q*b + r` in widened arithmetic and `abs(r) < abs(b)` for ordinary inputs. Check both flags and both outputs for [division by zero and signed overflow](README.md#integer-division-and-square-root).
- **Square root.** Verify `a = o_root² + o_remainder` and `0 <= o_remainder < 2*o_root + 1` with widened intermediates.
- **Fixed point.** A full product retains the sum of the operand fraction counts. Keep rescaling separate. In `fixed_rescale`, each fraction count ranges from zero through its word width. Distinguish `TRUNCATE` toward zero from `FLOOR` for negatives. Check `NEAREST_EVEN` ties and overflow after rounding, before saturation or wrapping.
- **Reductions and DSP.** Require positive `COUNT`. Both sums retain `ceil(log2(COUNT))` extra bits. `mac` wraps at `ACC_WIDTH >= A_WIDTH + B_WIDTH` and flags overflow. The caller registers feedback. Preserve [full-precision products](README.md#fixed-point-and-dsp) and specify any intermediate rounding.

### Binary floating point

- Preserve [`fp_pkg`](src/fp/fp_pkg.veryl) presets `FP16`, `BF16`, `FP32` (default), and `FP64`. `FORMAT` supplies defaults for `EXP_WIDTH` (2–11) and `FRAC_WIDTH` (2–52). Each explicit width overrides its field. Pack sign, biased exponent, and fraction in descending significance. Test equal-width formats with different encodings.
- `fp_pkg::round_kind` defines rounding policies for consumers. FP modules implement only `NEAREST_EVEN`. Keep these semantics distinct from `fixed_pkg::round_kind`.
- Preserve gradual underflow and round once to nearest, ties to even. Overflow produces signed infinity with inexact. Underflow requires an inexact zero or subnormal after rounding. Exact subnormals raise neither flag.
- Return canonical positive quiet NaN for NaN inputs and invalid arithmetic. Signaling NaNs raise invalid. Comparison treats signed zeros as equal and any NaN as unordered. Verify [operation-specific exceptions](README.md#encoding-and-exceptions), result bits, and flags independently. Do not claim IEEE 754 compliance without conformance evidence.
- Match the combinational results and flags in both pipelines. Keep subtraction control aligned with the operands. Reset only the valid bits. Ignore data and flags when `o_valid` is low. Review the [stage table](README.md#floating-point-pipelines) before changing register placement.

## RTL implementation

- Write native `.veryl` RTL. Avoid embedded SystemVerilog except for an explicitly justified interoperability or tool limitation.
- Prefer elaboration-time constants and generate constructs for structural topology. Architecture selection must not synthesize unnecessary runtime multiplexers.
- In Veryl 0.23.0 synthesis, an inline `'1` in a comparison or conditional branch can become integer one. Declare the constant with an explicit vector width, such as `const ALL_ONES: logic<WIDTH> = '1;`. Check the gate dump when changing this pattern or the intermediate lane wires in `dot_product`.
- Use explicit intermediate widths, signedness, and extensions. Pay particular attention to shifts, multiplication, addition carry, subtraction, unary negation, and minimum signed values.
- Handle `WIDTH = 1`, odd widths, asymmetric widths, and non-power-of-two widths. Guard zero-length arrays and expressions such as `$clog2(1)` or their Veryl equivalents.
- Reject invalid parameter values with supported elaboration-time mechanisms when possible. If unavailable, document the limitation and add validation tests. Do not invent compile-time assertion syntax.
- Ensure complete combinational assignments, no inferred latches, no multiple drivers, no combinational loops, and no accidental state.
- Do not introduce vendor-specific primitives into portable architectures. Future FPGA DSP-backed or technology-specific variants must be clearly separate from ASIC-oriented structural implementations.
- Let Veryl's formatter establish formatting. Comments should explain arithmetic invariants, topology decisions, and non-obvious width choices, not restate each assignment.
- Document public components using Veryl doc comments so generated API documentation is useful.

## Verification and synthesis

### Test design

Prefer reusable generic harnesses and native Veryl tests. Supplement them with external SystemVerilog, Python, or Rust references where helpful. Compare each implementation against an independent, correctly widened mathematical model. Keep the reference independent of the implementation's reduction algorithm.

- Exhaust small widths such as 1–4 bits, including all supported signedness combinations and carry inputs. Include odd, asymmetric, and larger widths such as 5, 7, 8, 16, 31, 32, 64, 3 × 5, and 8 × 16. Keep larger sweeps separate when needed.
- Include zero, one, all ones, alternating bits, signed extrema, and long carry chains. Use deterministic randomized tests. Report the seed, architecture, parameters, operands, expected result, and actual result on failure.
- Check exact latency, back-to-back traffic, bubbles, stalls where supported, reset in flight, ordering, stability, and lost or duplicated transactions.
- Add a regression for every arithmetic bug. Where practical, prove equivalence to the inferred baseline. Verify public API changes directly and through an external or generic consumer. Do not weaken tests to accommodate a broken implementation.

### Commands

Run relevant checks from the repository root. Format changed Veryl files with `veryl fmt` before checking formatting. At minimum, format, analyze, and test changed RTL. Build synthesizable or public module changes and regenerate docs for public interfaces.

```sh
veryl fmt --check
veryl check
veryl test --seed 42
veryl test --4state --seed 42
veryl build
python3 -B scripts/test_bench.py
python3 -B scripts/test_report_ppa.py
python3 scripts/build_docs.py
```

| Change | Additional checks |
| --- | --- |
| Floating point | Run `veryl test --seed 42 -t test_fp` for focused feedback. Run `python3 scripts/test_fp.py` with Python 3.10+ and Icarus Verilog for seven-format SystemVerilog checks against exact rationals, including FP16 `DADDA`. CI runs `python3 scripts/test_fp.py --verilator` and lints each FP top. |
| Public API or integration | Run `veryl fmt --check` and `veryl check` in both benchmark projects. Follow the [SystemVerilog example](README.md#systemverilog-integration) and [CI workflow](.github/workflows/verify.yml) for export, lint, and simulation. |
| New module family | Check the source grouping in [`scripts/build_docs.py`](scripts/build_docs.py) and confirm the generated navigation under `doc/`. |
| Synthesis | Check the gate regressions in [`scripts/test_bench.py`](scripts/test_bench.py). Add a comparable smoke top and run it with concrete parameters. |

For example, synthesize the unsigned 8 × 8 Dadda multiplier from the repository root.

```sh
(cd bench/mul && veryl synth --top bench_mul_dadda_8 --format json)
```

### PPA comparisons

Run `python3 scripts/bench.py --output target/ppa` with a fresh output directory. The [synthesis matrix](README.md#synthesis-matrix) supports substring filters such as `--match fp_pipe_`. Add `--yosys` for equivalence checks against the inferred 16-bit adder. Keep basic benchmark tooling lightweight and use the Python standard library.

- Include an inferred baseline for each operation. Match arithmetic behavior, widths, signedness, precision, timing, register boundaries, tool version, library, clock, and activity. Vary only the intended architecture parameter. Start with 8-, 16-, and 32-bit designs, then add asymmetric, odd, 64-bit, and signed cases.
- Expose inputs and outputs to prevent constant folding and dead logic. Inspect the synthesized IR when different topologies give identical results. Report experiments with preservation attributes separately.
- Retain raw reports and logs alongside the revision, RTL digest, dirty state, top, parameters, command, settings, status, units, and schema version. Record area, cells, flip-flops, estimated delay, and power. Keep failed and unsupported configurations visible. Never substitute zero or interpolated values.
- Separate combinational and sequential results. Account for latency and initiation interval when comparing throughput. For energy per operation, state the workload and sustained transaction rate.
- Keep generated reports separate from curated comparisons. Veryl estimates omit physical effects such as routing. Avoid universal rankings or guaranteed frequency claims. Validate representative results with external synthesis and physical implementation tools where appropriate.

## Future work

Follow the maintainer's active task. Candidates include grouped carry lookahead, reusable final adders, radix-8 Booth recoding, non-restoring division, specialized squares and shifters, CORDIC, reciprocals, additional pipelines, and versioned PPA comparisons. Add alternatives to `$std` operations only when they offer a meaningful architecture or reusable arithmetic role.

## Definition of done

- [ ] The arithmetic contract, legal parameters, timing, and exceptional cases are documented.
- [ ] Synthesizable Veryl implements the advertised architecture and follows the shared interface or documents an intentional difference.
- [ ] Width, signedness, edge-case, timing, and regression tests cover the change.
- [ ] Relevant formatting, analysis, simulation, and build checks pass or exact blockers are recorded.
- [ ] A representative synthesis run has been attempted and its result recorded when applicable.
- [ ] Public docs and affected examples are current. Unrelated work is preserved.

## References

- [Veryl book](https://doc.veryl-lang.org/book/), [source and examples](https://github.com/veryl-lang/veryl), [prototypes](https://doc.veryl-lang.org/book/05_language_reference/14_generics/02_prototype.html), [native simulator](https://doc.veryl-lang.org/book/06_development_environment/07_simulator.html), and [synthesizer](https://doc.veryl-lang.org/book/06_development_environment/17_synthesizer.html)
- [Dependencies](https://doc.veryl-lang.org/book/06_development_environment/02_dependencies.html), [registry](https://registry.veryl-lang.org/), and [standard library](https://std.veryl-lang.org/)
- Israel Koren, *Computer Arithmetic Algorithms*, Ercegovac and Lang, *Digital Arithmetic*, and Behrooz Parhami, *Computer Arithmetic: Algorithms and Hardware Designs*
- [FloPoCo](https://flopoco.org/) for arithmetic operator design

Use original RTL based on documented algorithms. Check license compatibility and attribution requirements before reusing third-party RTL.
