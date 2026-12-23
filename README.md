# Reproducing a self-hosting verified compiler on a laptop

A reproducibility study in compiler bootstrapping and formal verification. I built the compiler of
[Rattle](https://github.com/anthropics/rattle), a Rust-like language with machine-checked proofs, from source on a
4-core laptop with less memory than its documentation suggests. The result is **bit-for-bit identical** to
independently published builds.

> **Whose work is what.** Rattle and its compiler were designed and written by Anthropic. This repository contains
> my reproduction of the build, the tooling that made it survive on small hardware, the measurements, and a small
> verified program made with the result.

## Results

| Question | Result |
|---|---|
| Does the compiler reproduce itself? | Yes. Stages 4 and 5 are equal byte for byte (837 files) |
| Does it match other people's builds? | Yes. SHA-256 [`f33002fb…47e0`](results/SHA256SUMS), the value reported by several community builds |
| Can it be built below the suggested 32 GiB of memory? | Yes, with 14 GiB of RAM and 4 GiB of swap |
| How long does it take? | About 9 hours of working time (documentation: 4 to 6 hours on 12 cores) |
| Can it survive a power cut? | Yes, with [`resume-bootstrap.sh`](scripts/resume-bootstrap.sh). It did, once |
| Can the result prove programs? | Yes. See the [case study](case-study) |

Upstream commit: `3237c1496bb7566637d2bacf51c67d8c984d4e56`. Machine: Intel Core i5-8365U (4 cores, 8 threads),
Ubuntu 26.04.

## The problem

Rattle's compiler is written in Rattle, so building it needs a Rattle compiler. The way out is a **bootstrap**: a
different tool builds a slow first compiler, and each compiler then builds a better one.

```mermaid
flowchart LR
    R[Rust] --> S0[Stage 0<br/>AnTT proof checker]
    S0 --> S1[Stage 1<br/>slow compiler, no prover]
    S1 --> S2[Stage 2<br/>full compiler]
    S2 --> S3[Stage 3<br/>same, faster]
    S3 --> S4[Stage 4<br/>optimised, O3]
    S4 --> S5[Stage 5<br/>built by stage 4]
    S4 -. must be byte-identical .- S5
```

## How the build works

**Stage 0: a starting tool.** Cargo builds AnTT, a proof checker that can also run programs.

**Stage 1: the first compiler.** AnTT runs a reference front end and a backend to compile the compiler. This was most
of the work, in five steps:

| Step | What happens | Size |
|---|---|---|
| Read | Parse the source text | 509 batches |
| Resolve names | Decide what each name refers to | 76 crates |
| Lower to MIR | Translate to a simpler intermediate language | 2,679 batches |
| Survey | Follow everything reachable from the entry point | 89,104 items in 43 rounds |
| Generate code | Write machine code | 418 pieces |

The survey repeats until a round finds nothing new. It has no total to count towards, so its progress can only be
judged by the shape of the curve:

![New items found in each survey round](docs/survey-rounds.svg)

**Stage 2: the full compiler.** Stage 1 compiles the whole compiler, prover included.

**Stage 3: the same source again.** What a compiler does comes from its source, but how fast it runs comes from the
compiler that built it. This one is fast enough for heavy optimisation.

**Stage 4: the optimised compiler.** Built at O3 with a profile that comes with the source.

**Stage 5: the check.** Stage 4 builds the same source with the same settings. Equal output shows that the compiler has
reached a fixed point. Stages 2 to 5 took about 70 minutes together.

## What went wrong, and the fixes

**The original script starts from zero.** It deletes every stage when it begins, which is fine for a 5-hour build on a
server and costly on a laptop. [`resume-bootstrap.sh`](scripts/resume-bootstrap.sh) runs the same steps but marks
finished stages and continues inside stage 1.

**The laptop lost power in the middle of stage 1.** About 19 result files were left empty, and the module list was partly
filled with NUL bytes. The build treats a file that exists as finished, so continuing would have used them. The script
now sets aside everything written in the last five minutes before a crash (333 files that time), repairs the module
list, and makes those parts again. [`test-resume.sh`](tests/test-resume.sh) replays this on a fake build.

**Long steps are silent.** A healthy build can print nothing for an hour. [`progress.py`](tools/progress) serves a small
page that reads the log and the output files, and leaves out time when the machine was asleep or off.

**Memory limits the speed.** Parallel jobs are set by free memory (one for each 4.3 GB), so the processor was never the
only limit. For proofs, a 7 GB cap was too small to check the core library. The full check peaked at 9.9 GB.

## Case study: a candle that cannot be wrong

[`case-study/`](case-study) is an open-high-low-close price candle. Its invariant is part of the type:

```
ghost ordered: { low ≤ «open» × «open» ≤ high × low ≤ close × close ≤ high },
```

A test checks a few inputs. Here the build fails unless this holds for **every** candle the program can create. A proof
that accepts everything is worthless, so [`prove.sh`](case-study/prove.sh) also makes three deliberate mistakes in the
code and confirms that each is rejected.

## Reproduce it

You need about 16 GiB of memory with swap, 10 GB of disk, rustup, Bash 4.4+, and GNU coreutils 8.31+ (on recent Ubuntu,
put GNU versions first with `GNU_BIN=/path/to/gnu/bin`). Proofs also need Bazel.

```sh
git clone https://github.com/anthropics/rattle ~/src/rattle
git -C ~/src/rattle checkout 3237c1496bb7566637d2bacf51c67d8c984d4e56
(cd ~/src/rattle/antt && rustup target add x86_64-unknown-linux-musl)

scripts/run-bootstrap.sh >> ~/src/rattle/bootstrap.log 2>&1 &   # run it again after a shutdown to continue
python3 tools/progress/progress.py                              # http://127.0.0.1:8070
scripts/verify.sh                                               # compares the result with this study
case-study/prove.sh                                             # the proofs and the deliberate mistakes
```

## Limits

- This is one run on one machine. The times include pauses for other proof work and are approximate.
- The scripts here take their paths from variables. The original run used the same steps with fixed paths, and I have
  not repeated the whole 9-hour build with this version.
- A byte-identical rebuild is strong evidence, not proof. A fault that copies itself through every stage would survive
  it (Thompson, *Reflections on Trusting Trust*, 1984).
- Bootstrapping does not prove the compiler correct. Rattle is a research preview with known gaps.
- The proofs cover the stated contracts and memory safety, not whether the contracts say the right thing.

## Layout

| Path | Contents |
|---|---|
| `scripts/` | Resumable bootstrap and result check |
| `tests/` | Crash test for the resume script |
| `tools/progress/` | Build progress page |
| `case-study/` | Verified candle and its proof script |
| `results/` | SHA-256 and measurements |

## Licence

Apache 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE) for credit to the original project.
