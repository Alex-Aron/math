# AGENTS.md — math

## 1. Project mission

`math` is an open, reusable arithmetic RTL library written natively in Veryl. It is intended to become a Veryl registry package and, where appropriate, a source of components for the wider Veryl ecosystem.

Its distinguishing feature is **arithmetic architecture exploration**: users should be able to implement the same mathematical operation using different hardware architectures, then compare estimated power, performance, and area (PPA) using `veryl synth` or external synthesis tools.

The project is a hardware library, not a software numerical library or an automatic RTL generator. Prefer clear, synthesizable, parameterized Veryl implementations.

### Priorities, in order

1. Bit-exact arithmetic correctness and well-defined behavior.
2. Composable, consistent public interfaces.
3. Meaningfully different hardware architectures.
4. Reproducible verification and synthesis comparisons.
5. Readability, documentation, and portability.

Do not sacrifice correctness for a better synthesis estimate. Do not claim that one architecture is universally better than another.

### Current library

- `comb_adder` defines the common interface for `add_inferred`, `add_ripple`, `add_brent_kung`, `add_kogge_stone`, `add_sklansky`, `add_han_carlson`, `add_carry_select`, and `add_carry_skip`.
- `full_add` selects a built-in adder with `adder_pkg::adder_kind` at elaboration and packs `cout` and `sum` into one result.
- `compressor_3_2` is the public one-bit compressor and can also be used as a full adder.
- `comb_multiplier` defines the shared combinational interface for `mul_inferred`, `mul_array`, `mul_wallace`, `mul_dadda`, and `mul_booth4`. All five support independent widths and all four signedness combinations.
- `full_mul` selects one of the built-in combinational multipliers at elaboration with `mul_pkg::mul_kind`.
- `mul_registered` uses the same architecture selection and registers the product for a fixed `LATENCY >= 1`.
- `pipe_multiplier` defines the fixed-latency interface implemented by `mul_pipe_inferred` and `mul_pipe_wallace` for throughput of one input per cycle. `iter_multiplier` defines the ready/valid interface implemented by `mul_iter_shift_add` for iterative shift-and-add multiplication.
- `add_sub`, `div_restoring`, `sqrt_digit_by_digit`, `fixed_rescale`, `sum_wallace`, `mac`, and `dot_product` extend the public arithmetic and DSP families.
- Veryl 0.23.0 is the verified toolchain. The release record pins `0.1.0` to the earlier API. The development tree targets `0.2.0`. The benchmark runner and SystemVerilog export are documented in the README.

## 2. Working with this repository

These instructions apply to all contributors, including OpenAI Codex, Gemini, and other coding agents.

Before editing:

- Read this file, any more specific repository instructions, `Veryl.toml`, the README, and the relevant existing RTL and tests.
- Inspect `git status --short` and the current diff. Preserve user changes and work produced by other agents. Never reset, clean, revert, or overwrite unrelated changes.
- Check the installed Veryl version with `veryl --version`. Consult its `--help`, official documentation, and real examples before using unfamiliar language constructs or CLI flags.
- Identify the requested task, relevant arithmetic contract, and affected modules. For substantial changes, outline a short implementation and verification plan.
- Follow established repository conventions if they differ from proposed defaults below; report the discrepancy rather than silently restructuring the project.

While editing:

- Prefer small, independently testable changes. Finish one arithmetic component or architecture before starting several others.
- Keep synthesizable RTL, tests, benchmarks, and documentation separate in purpose. Avoid unrelated refactoring.
- Do not add dependencies, change the toolchain version, alter licensing, or redesign public APIs without a specific need and maintainer approval.
- Do not publish packages, push commits, create tags, or perform destructive Git operations unless explicitly requested.
- Never invent test output, synthesis measurements, command success, or unsupported Veryl syntax.

When handing off, summarize files changed, arithmetic decisions, exact commands run and results, remaining issues, and suggested next work. Update an existing task/status document if present. If none exists and multiple agents are actively working, propose a lightweight `STATUS.md` rather than creating competing planning systems.

## 3. Package and public API

- Project name: `math`.
- External consumers should use the ordinary Veryl dependency namespace `math::`, e.g. `math::mul_wallace`. `$math::` is an aspirational std-like namespace, not assumed to be supported for registry dependencies. `$std::` belongs to the built-in standard library.
- Export intentional public modules, prototypes, types, and constants only. Keep internal helpers private where supported.
- Use `snake_case` for module, signal, and file names, `UPPER_SNAKE_CASE` for elaboration parameters and constants, and the repository's existing convention for enum members.
- Port prefixes follow declared direction. Use `i_` for inputs and `o_` for outputs.
- Prefer descriptive architecture names: `add_ripple`, `add_kogge_stone`, `mul_array`, `mul_dadda`, `mul_booth4`, `div_restoring`.
- Name inferred operator baselines `add_inferred`, `mul_inferred`, etc.
- For equivalent operations, use identical port names, parameter semantics, output widths, and arithmetic behavior. Do not hide latency differences behind identical-looking interfaces.
- Use Veryl module prototypes and generic bounds for interchangeable implementations when the installed compiler supports the required constructs. Verify compatibility in a real generic consumer; do not merely declare matching-looking interfaces.
- Use separate combinational, fixed-latency pipelined, and iterative/handshaked contracts. Timing is part of the public API.
- Export shared operation prototypes (`comb_adder`, `comb_multiplier`, `pipe_multiplier`, `iter_multiplier`) for generic consumers, alongside standalone implementations instantiated directly with named parameters (for example `math::mul_dadda #(A_WIDTH: 16, B_WIDTH: 8, A_SIGNED: true)`).
- Do not introduce a large selector module or a global configuration package prematurely. Compose reusable blocks once real implementations demonstrate the need.

## 4. Repository layout

Adapt this structure to the existing project. Do not create empty directories or placeholder modules for unimplemented features.

```text
math/
  AGENTS.md
  Veryl.toml
  README.md
  src/
    primitives/    # One-bit 3:2 compressor
    add/           # Carry-propagate adder prototype and architectures
    mul/
      comb/        # Combinational prototype and radix-2 architectures
      registered/  # Fixed-latency prototype and output-registered multipliers
      iter_mul/    # Ready/valid prototype and iterative shift-and-add
  examples/        # Native tests discovered by the root project
  scripts/         # Local API documentation build
  bench/
    adder/         # Independent adder synthesis project
    mul/           # Independent multiplier synthesis project
```

`[build].sources` limits production RTL to `src/`. Veryl discovers native tests under root `examples/` and excludes them from the production filelist and API docs. Each benchmark is a separate project that consumes `math` through a local path dependency. Generated RTL, API docs, and synthesis reports are ignored by Git.

## 5. Arithmetic contracts

Write the mathematical contract before implementing an architecture. Each module must document input interpretation, legal parameters, exact output width, overflow policy, timing, and exceptional cases.

### Integer addition and subtraction

- Start with parameterized width `WIDTH >= 1`.
- `comb_adder` ports are `a`, `b`, `cin`, `sum`, and `cout`.
- `sum` is the low `WIDTH` bits of the result; `cout` is unsigned carry-out. Signed overflow is a distinct condition, not carry-out.
- If a subtractor exposes a carry/borrow flag, explicitly document its polarity and borrow-in convention.
- Support non-power-of-two widths and width one. Never assume a prefix network is exactly a power of two.

### Integer multiplication

All three multiplier contracts share these operand parameters and ports.

| Parameter / port | Contract |
| --- | --- |
| `A_WIDTH`, `B_WIDTH` | Independent positive operand widths; default 16 |
| `A_SIGNED`, `B_SIGNED` | Independent two's-complement interpretation flags; default false |
| `a`, `b` | Operand bit vectors of the specified widths |
| `p` | Full product bit vector of width `A_WIDTH + B_WIDTH` |

The product is interpreted as signed if either operand is signed, and unsigned otherwise. Inferred mixed-sign arithmetic explicitly zero-extends unsigned operands and sign-extends signed operands. The structural array and trees invert negative-weight radix-2 digits and add a width-limited correction. All variants retain exactly the specified product width.

`comb_multiplier` is the combinational contract. `pipe_multiplier` adds `clk`, `rst` (`reset`), `i_valid`, `o_valid`, and `LATENCY >= 1`. A pipeline accepts one input per cycle and an input sampled at edge `n` can be captured downstream at edge `n + LATENCY`. `iter_multiplier` asserts `o_ready` when it can accept operands and samples `i_ready` to tell when downstream can accept the product. The shift-and-add implementation computes one multiplier bit per cycle, holds a pending result under backpressure, and has a minimum interval of `B_WIDTH + 2` cycles between input transfers.

The fixed-latency pipeline defaults `i_valid` high and allows `o_valid` to be omitted. A continuous-stream caller that omits `o_valid` tracks the pipe fill after reset and captures the first sample at the documented latency.

Separate these architecture dimensions when useful:

1. Partial product generation: radix-2, Baugh–Wooley signed handling, radix-4 Booth, later radix-8 Booth.
2. Reduction: array, Wallace, Dadda, later alternative compressor structures.
3. Final carry-propagate adder: inferred, ripple, Brent–Kung, Kogge–Stone, etc.

Prefer actual reusable generators/reducers and prototype-based composition over copy-paste variants. Start with complete standalone designs if that is simpler, extracting shared logic only after the interfaces are established. Not every combination is valid; reject unsupported combinations explicitly.

A structural implementation must not use `*` to compute the main product. An inferred baseline and reference model should use properly widened native multiplication. Constant arithmetic used solely for elaboration, indexing, or width calculation is fine. Apply the same distinction to other structural operators.

For truncated multiplication, state which bits are returned and whether the result is exact or approximate. Low-bit truncation and high-bit truncation are not interchangeable; discarded low columns may generate carries into retained high bits.

### Fixed point

Treat fixed-point values as scaled integers. For operand fractional widths `A_FRAC` and `B_FRAC`, a full product has `A_FRAC + B_FRAC` fractional bits and `A_WIDTH + B_WIDTH` total bits. Fraction counts and signedness must have explicit legal ranges.

Keep quantization, rescaling, rounding, and saturation separate from full-precision integer multiplication where practical. Explicitly distinguish truncation toward zero from arithmetic right-shift/floor behavior for negative values. Specify ties-to-even and saturation behavior before implementing them.

### Division and advanced arithmetic

- Document division-by-zero, signed minimum divided by -1, quotient rounding, and remainder sign. For ordinary signed division, truncation toward zero is the proposed default; do not silently inherit backend-specific exceptional behavior.
- For nonexceptional division, verify the widened identity `a = q*b + r` and `abs(r) < abs(b)`.
- MAC and dot-product modules must define accumulator width, overflow behavior, and whether accumulation is fused or separately rounded.
- Approximation is opt-in. Document error bounds, valid domains, and numerical reference models.
- Floating point is deferred. Before adding it, specify exponent/fraction widths, encoding, special values, subnormals, rounding, and exception flags. Do not claim IEEE compliance without appropriate conformance tests.

## 6. RTL implementation rules

- Write native `.veryl` RTL; avoid embedded SystemVerilog except for an explicitly justified interoperability or tool limitation.
- Prefer elaboration-time constants and generate constructs for structural topology. Architecture selection must not synthesize unnecessary runtime multiplexers.
- Use explicit intermediate widths, signedness, and extensions. Pay particular attention to shifts, multiplication, addition carry, subtraction, unary negation, and minimum signed values.
- Handle `WIDTH = 1`, odd widths, asymmetric widths, and non-power-of-two widths. Guard zero-length arrays and expressions such as `$clog2(1)` or their Veryl equivalents.
- Reject invalid parameter values with supported elaboration-time mechanisms when possible. If unavailable, document the limitation and add validation tests; do not invent compile-time assertion syntax.
- Ensure complete combinational assignments, no inferred latches, no multiple drivers, no combinational loops, and no accidental state.
- Do not introduce vendor-specific primitives into portable architectures. Future FPGA DSP-backed or technology-specific variants must be clearly separate from ASIC-oriented structural implementations.
- Let Veryl's formatter establish formatting. Comments should explain arithmetic invariants, topology decisions, and non-obvious width choices, not restate each assignment.
- Document public components using Veryl doc comments so generated API documentation is useful.

### Sequential interfaces

Use a separate fixed-latency pipeline contract and a separate ready/valid contract for iterative or stallable units. Document reset behavior, latency, initiation interval, throughput, and whether backpressure is supported. A transfer occurs only when valid and ready are both asserted at the sampling edge. Hold output data and valid stable while stalled. Clear pending valid transactions on reset according to the documented contract. Avoid combinational ready/valid loops.

## 7. Verification requirements

Use Veryl native tests and `veryl test` as the first choice. Prefer reusable Veryl test harnesses with prototype/generic implementations to one duplicated testbench per architecture. Use external SystemVerilog, Python, or Rust reference models only when helpful, not as a substitute for native RTL.

For each new architecture:

- Compare against an independent, correctly widened mathematical reference; do not reuse the DUT's reduction algorithm in the oracle.
- Exhaustively test all operands for small widths (e.g. 1–4 bits), all supported signedness combinations, and carry inputs where applicable.
- Test width cases such as 1, 2, 3, 5, 7, 8, 16, 31, 32, 64, and asymmetric pairs such as 3×5 and 8×16. Keep the default test workload reasonable; larger sweeps can be separate.
- Include zero, one, all ones, alternating bits, maximum positive, minimum signed negative, and long carry chains.
- Use deterministic randomized testing with recorded seeds. Print enough context to reproduce failures: architecture, parameters, operands, expected result, actual result, and seed.
- For sequential units, verify exact latency, back-to-back requests, stalls, reset during an operation, ordering, no lost/duplicate transactions, and output stability under backpressure.
- Add regression tests for every arithmetic bug fixed. Where practical, add formal equivalence against the inferred baseline using an external tool; do not claim proof unless it was run successfully.

Verify both the module and an external/generic instantiation when public API behavior changes. A passing compiler check is not proof of arithmetic correctness. Do not weaken tests to accommodate a broken implementation.

## 8. Toolchain and quality gates

Use the installed toolchain and confirm commands with help when versions differ. Typical root commands:

```sh
veryl --version
veryl fmt
veryl check
veryl test --seed 42
veryl build
veryl doc
```

Use `python3 scripts/build_docs.py` to generate the local API site with grouped module navigation.

Run the relevant commands after implementing a component. At minimum, format, analyze, and test changed RTL; build when changing synthesizable/public modules. Generate documentation when changing public interfaces. Avoid broad formatting churn in files unrelated to the task.

For synthesis-enabled changes, use an explicit benchmark top with all parameters bound. An example from the repository root is:

```sh
cd bench/mul
veryl synth --top bench_mul_dadda_8 --format json
```

Select the top that matches the architecture and parameters being tested. JSON reporting and other options depend on the installed version. If the compiler, simulator, or synthesis tool is unavailable or an RTL construct is unsupported, record the exact blocker and distinguish unrun checks from passed checks. Do not label unsupported synthesis as zero area or zero delay.

## 9. PPA benchmarking methodology

PPA benchmarking is a first-class feature, not marketing. Start small and expand only when results are reproducible.

- Include an inferred operator baseline for each operation. Compare identical mathematical behavior, operand widths, signedness, output precision, timing contracts, and register boundaries.
- Use fixed concrete benchmark wrappers with observable outputs. Avoid tied-off inputs, dead outputs, constant folding, and accidentally measuring a different operation.
- Start with 8-, 16-, and 32-bit combinational designs; then add odd/asymmetric widths, 64-bit designs, and supported signed variants.
- Keep target library, tool version, synthesis configuration, assumed clock frequency, and switching activity identical within a comparison. Change only the intended architecture variable.
- Save raw machine-readable reports and record the source revision, top name, architecture parameters, command, tool version, library, settings, status, area, cell count, FF count, estimated critical-path delay, and estimated power. Preserve units and schema version.
- Keep failed/unsupported configurations visible; do not fabricate, interpolate, or silently discard results. Separate generated reports from curated published comparisons.
- Compare combinational designs separately from sequential designs unless latency and initiation interval are explicitly accounted for. When reporting energy per operation, state the workload and sustained operation rate; do not equate cycle energy with operation energy for iterative or stalled designs.
- Inspect synthesized IR/netlists if different structural architectures produce identical results. Optimizers may collapse different source-level topologies. Do not add preservation attributes merely to force a preferred result; if investigated, report preserved results separately.
- Veryl synthesis is an early estimator, not physical sign-off: routing, load, and other physical implementation effects are not fully modeled. Avoid interpreting critical-path estimates as guaranteed silicon frequency. Validate representative results with external synthesis and, where appropriate, Yosys/OpenROAD or FPGA tools later.

A benchmark script may use Python's standard library to orchestrate runs and produce JSON/CSV. Do not require a large framework, plotting stack, PDK installation, or commercial tools for basic library use.

## 10. Development roadmap

Use the current library inventory above to distinguish implemented modules from planned work. Follow the maintainer's active task.

| Phase | Deliverables |
| --- | --- |
| 0 — Foundation | Configuration, README, tests, and arithmetic contracts are in place. The release record pins 0.1.0. |
| 1 — Primitives and adders | Eight combinational adders and a 3:2 compressor are implemented. A grouped carry-lookahead adder remains a candidate. |
| 2 — Multipliers | The signed and mixed-sign combinational, registered pipeline, and shift-and-add variants are implemented. Radix-4 Booth and a stage-split Wallace multiplier are implemented. Reusable final adders remain a candidate. |
| 3 — PPA | The smoke projects and reproducible width and signedness sweep are in place. Curated, versioned comparisons can build on the raw reports. |
| 4 — Integer/DSP | Restoring division, multi-operand reduction, MAC, dot product, integer square root, and fixed-point rounding and saturation are implemented. Non-restoring division and specialized square or shifter architectures remain candidates. |
| 5 — Extensions | Additional pipelined and handshaked architectures, CORDIC, reciprocal, specialized or approximate arithmetic, floating point |

Add comparable smoke tops as each architecture lands. Existing `$std` operations need not be reimplemented unless there is a meaningful architectural alternative or a reusable arithmetic role.

## 11. Definition of done

A new arithmetic module is complete when:

- [ ] Its mathematical contract, legal parameters, and timing are documented.
- [ ] Its implementation is synthesizable Veryl and realizes the advertised architecture.
- [ ] It follows the shared public interface or documents an intentional difference.
- [ ] Relevant width, sign, edge-case, and regression tests exist and pass.
- [ ] Formatting, analysis, and build checks pass, or any blockers are explicitly recorded.
- [ ] A representative synthesis check has been attempted and its result recorded when applicable.
- [ ] Public documentation and any affected examples are updated.
- [ ] No unrelated user/agent changes have been overwritten.

## 12. Reference documentation

Prefer authoritative, version-appropriate resources over AI-generated examples. Verify language constructs against documentation, the installed compiler, or upstream examples before adding them.

- Veryl documentation: https://doc.veryl-lang.org/book/
- Veryl source and examples: https://github.com/veryl-lang/veryl
- Prototypes: https://doc.veryl-lang.org/book/05_language_reference/14_generics/02_prototype.html
- Native simulator: https://doc.veryl-lang.org/book/06_development_environment/07_simulator.html
- Synthesizer: https://doc.veryl-lang.org/book/06_development_environment/17_synthesizer.html
- Dependencies: https://doc.veryl-lang.org/book/06_development_environment/02_dependencies.html
- Registry: https://registry.veryl-lang.org/
- Built-in standard library: https://std.veryl-lang.org/
- Arithmetic architecture references: Israel Koren, *Computer Arithmetic Algorithms*; Ercegovac and Lang, *Digital Arithmetic*; Behrooz Parhami, *Computer Arithmetic: Algorithms and Hardware Designs*.
- FloPoCo (reference for arithmetic operator design, not a required dependency): https://flopoco.org/

Use original RTL implementations based on documented algorithms. Do not copy third-party RTL without checking its license, attribution requirements, and compatibility with the repository's chosen license.
