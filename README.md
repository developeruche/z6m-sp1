# Z6M C++ Guest — SP1 Hypercube Prover

A self-contained proving pipeline for the **stateless Ethereum C++ guest program** on the [SP1 zkVM](https://github.com/succinctlabs/sp1). This repository bridges the [ere-guests](https://github.com/developeruche/ere-guests) C++ guest with the SP1 Hypercube prover infrastructure, enabling ZK proof generation for Ethereum stateless block validation.

---

## Overview

The pipeline has three main components:

```
┌───────────────────────────────────────────────────────────┐
│  Host (Rust)          prover/src/main.rs                  │
│  z6m_cpp_prover       reads SSZ binary → SP1 hint stream  │
│                       execute / prove / verify commands   │
└────────────────────┬──────────────────────────────────────┘
                     │  ELF embedded via include_elf!()
┌────────────────────▼──────────────────────────────────────┐
│  Guest (C++ / RISC-V bare-metal)    guest/src/main.cpp    │
│  z6m_guest.elf        decode SszStatelessInput (SSZ)      │
│                       run EVM via zilkworm + evmone        │
│                       commit new_payload_request_root      │
│                       + successful_validation flag         │
└───────────────────────────────────────────────────────────┘
```

### What the guest proves

Given an SSZ-encoded `SszStatelessInput` (see [`ere-guests/cpp/core`](https://github.com/developeruche/ere-guests)), the guest:

1. Decodes the `SszNewPayloadRequest` (execution payload + parent beacon block root)
2. Decodes the `SszExecutionWitness` (state/code/header witnesses)
3. Runs the stateless EVM execution via `z6m::run_stateless_guest()`
4. Commits two public values:
   - `new_payload_request_root` — `hash_tree_root(SszNewPayloadRequest)` [32 bytes]
   - `successful_validation` — `1` if valid, `0` otherwise [1 byte]

---

## Prerequisites

### Toolchain (RISC-V C++ guest)

Install the xPack RISC-V bare-metal toolchain:

```bash
npm install -g xpm
xpm install -g @xpack-dev-tools/riscv-none-elf-gcc@latest
```

Verify:
```bash
riscv-none-elf-gcc --version
# riscv-none-elf-gcc (xPack GNU RISC-V Embedded GCC x86_64) 15.2.0
```

### Toolchain (Rust SP1 host)

```bash
rustup toolchain install 1.93.0
rustup component add rust-src --toolchain 1.93.0
```

### System dependencies

- CMake ≥ 3.28
- Git (for FetchContent)
- Python 3 (for input generation scripts)
- ≥ 16 GB RAM for CPU core proving (see [Proving Notes](#proving-notes))

---

## Repository Layout

```
cppguest-test/
├── guest/                      # C++ RISC-V bare-metal guest
│   ├── CMakeLists.txt          # Fetches zilkworm + ere-guests/core
│   ├── elf64lriscv.xn          # Bare-metal linker script
│   ├── cmake/
│   │   └── riscv64im-sp1.cmake # RISC-V cross-compilation toolchain file
│   └── src/
│       ├── main.cpp            # Guest entry point
│       ├── sp1_entrypoint.S    # SP1 RISC-V ABI _start / ecall stubs
│       ├── sp1_runtime.cpp     # SP1 hint stream + public value I/O
│       ├── memmove.cpp         # Bare-metal memmove
│       └── include/
│           └── sp1_syscalls.hpp # SP1 ecall accelerators (SHA-256, Keccak, etc.)
├── prover/                     # Rust SP1 host prover
│   ├── Cargo.toml
│   ├── build.rs                # Locates guest ELF at build time
│   └── src/main.rs             # CLI: execute / prove / verify
├── ef_test_to_ssz.py           # Convert EF BlockchainTest fixture → SSZ binary
├── gen_mock_input.py           # Generate synthetic SszStatelessInput (no node needed)
├── Makefile                    # Orchestrates guest build + prover commands
├── Cargo.toml                  # Workspace root
├── Cargo.lock
├── rust-toolchain.toml         # Pins rustc 1.93.0
└── .cargo/config.toml          # xPack env vars for build scripts
```

---

## Build

### 1. Build the C++ guest ELF

```bash
make guest
# → guest/build/z6m_guest.elf   (~2.2 MB)
# → guest/build/z6m_guest.bin   (flat binary, ~1.9 MB)
```

This runs CMake with the `riscv64im-sp1.cmake` toolchain. On the first run it will
`FetchContent` both `zilkworm` and `ere-guests/core` from GitHub (~2–5 min).

### 2. Build the Rust host prover

```bash
make prover
# → target/release/z6m_cpp_prover
```

The `build.rs` locates `guest/build/z6m_guest.elf` and makes it available to
`include_elf!("z6m_guest")` in `main.rs`. If the ELF doesn't exist, the build
fails with a clear error.

### 3. Build everything

```bash
make          # equivalent to: make guest && make prover
```

---

## Generate Test Inputs

The guest expects an SSZ-encoded `SszStatelessInput` binary on stdin. Two helpers
are provided — no Ethereum node required.

### Synthetic (mock) input

A structurally valid but synthetic block with zeroed fields:

```bash
make mock-input          # → mock_input.bin  (~620 bytes)
```

### Real block from EF test fixtures

Extracts the first valid block from any EF `BlockchainTest` JSON fixture:

```bash
make real-input          # → real_input.bin  (ShanghaiLove_Cancun, ~725 bytes)

# Custom fixture:
make real-input FIXTURE=path/to/BlockchainTest.json OUT=my_input.bin
```

The converter handles block header, RLP-encoded transactions, and withdrawals.
The state witness is empty (EF fixtures don't include one), so `successful_validation`
will be `false` — this is expected and still exercises the full decode + EVM init path.

---

## Running the Pipeline

### Execute (no proof — cycle count + public output)

```bash
./target/release/z6m_cpp_prover execute --input mock_input.bin
```

Expected output:
```
new_payload_request_root : 0x05787a20ed4cfd16a15603...
successful_validation    : false
total cycles             : 1,347,075,388
vkey hash                : 0x006e0d1cb43201517ca7b7...
```

```bash
./target/release/z6m_cpp_prover execute --input real_input.bin
```
```
new_payload_request_root : 0x7684b54df8d4a25e864e9b...
successful_validation    : false
total cycles             : 28,727,496,596
vkey hash                : 0x006e0d1cb43201517ca7b7...
```

> The `vkey hash` is deterministic — it uniquely identifies the C++ guest ELF program.

### Prove

```bash
# Core proof (no recursion — fastest, least memory, verifiable locally)
./target/release/z6m_cpp_prover prove \
    --input mock_input.bin \
    --output proof.bin \
    --mode core

# Compressed proof (recursive, required for on-chain / Hypercube submission)
./target/release/z6m_cpp_prover prove \
    --input mock_input.bin \
    --output proof.bin \
    --mode compressed
```

Proof automatically verified locally after generation.

### Verify

```bash
./target/release/z6m_cpp_prover verify --proof proof.bin
```

### Makefile shortcuts

```bash
make execute INPUT=mock_input.bin
make prove   INPUT=mock_input.bin OUTPUT=proof.bin PROOF_TYPE=core
make verify  PROOF=proof.bin
```

---

## Proving Notes

### RAM requirements

| Proof mode | ~1.3B cycles (mock) | ~28.7B cycles (real block) |
|---|---|---|
| `core` | ~16 GB | > 128 GB |
| `compressed` | > 64 GB | > 512 GB |

CPU proving for production block sizes requires substantial RAM. Use a machine
with a GPU and set `SP1_PROVER=cuda` to use the CUDA prover:

```bash
SP1_PROVER=cuda ./target/release/z6m_cpp_prover prove \
    --input real_input.bin \
    --output proof.bin \
    --mode compressed
```

### Why `successful_validation = false`

The EF test fixtures and the mock input do not include an execution witness
(state trie nodes, bytecode, ancestor headers). The guest fully decodes the
`SszStatelessInput`, initialises the EVM, and attempts stateless execution —
but returns `false` because the required state is missing. To get `true`,
you need a real witness fetched via `debug_executionWitness` from an Erigon node.

---

## Architecture Notes

### Guest dependencies (fetched automatically)

| Library | Source | Purpose |
|---|---|---|
| `zilkworm` | `github.com/developeruche/zilkworm@feat/spec-v0.1` | SP1-accelerated EVM (SHA-256/Keccak ecalls) |
| `ere-guests/core` | `github.com/developeruche/ere-guests@feat/zilkworm` | SSZ decode, `hash_tree_root`, `run_stateless_guest()` |

### SP1 acceleration

The C++ guest compiles with `-DSP1`, which activates precompile acceleration in
`zilkworm`'s fork of `evmone`:

- **SHA-256**: routed to SP1's native SHA-256 ecall (accelerated in hardware)
- **Keccak-256**: routed to SP1's Keccak ecall
- Both save millions of RISC-V cycles vs. software implementations

### Verifying key

The SP1 verifying key hash `0x006e0d1c...` is derived deterministically from
the guest ELF binary. It is stable across executions and serves as the on-chain
program identity for proof verification.

---

## Related

- [`ere-guests/cpp`](https://github.com/developeruche/ere-guests) — canonical C++ guest source
- [`zilkworm`](https://github.com/developeruche/zilkworm) — SP1-patched Ethereum execution library
- [SP1 Hypercube](https://github.com/erigontech/sp1) — Erigon's SP1 fork with CUDA support
