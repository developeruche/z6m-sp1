# z6m-sp1-prover — SP1 Hypercube Test Harness for the C++ Stateless Guest

This repository is a **test harness** for the C++ stateless Ethereum guest program
defined in [`ere-guests`](https://github.com/developeruche/ere-guests/tree/feat/zilkworm/cpp).

It does not re-implement the guest. Instead it:
- includes `ere-guests` as a **git submodule** (branch `feat/zilkworm`)
- builds the C++ guest ELF directly from the submodule source
- runs the ELF inside the [SP1 Hypercube](https://github.com/erigontech/sp1) zkVM
- provides `execute`, `prove`, and `verify` commands via a Rust CLI

---

## What is being tested

The guest (`ere-guests/cpp/zkvm/sp1`) implements the
[Ethereum stateless validation spec](https://github.com/ethereum/EIPs/blob/master/EIPS/eip-7706.md):

```
┌────────────────────────────────────────────────────────────┐
│  Host (Rust)            prover/src/main.rs                 │
│  z6m_cpp_prover         reads SSZ binary → SP1 hint stream │
│                         execute / prove / verify commands  │
└─────────────────────┬──────────────────────────────────────┘
                      │  ELF embedded via include_elf!()
┌─────────────────────▼──────────────────────────────────────┐
│  Guest (C++ / RISC-V bare-metal)                           │
│  ere-guests/cpp/zkvm/sp1/src/main.cpp                      │
│                                                            │
│  1. SSZ-decode SszStatelessInput                           │
│  2. Run stateless EVM (zilkworm + evmone, SP1-accelerated) │
│  3. Commit hash_tree_root(SszNewPayloadRequest) [32 bytes] │
│  4. Commit successful_validation flag          [ 1 byte]   │
└────────────────────────────────────────────────────────────┘
```

---

## Repository Layout

```
z6m-sp1-prover/
├── ere-guests/                 ← git submodule (feat/zilkworm branch)
│   └── cpp/
│       ├── core/               ← SSZ codec, hash_tree_root, run_stateless_guest()
│       └── zkvm/sp1/           ← C++ guest sources (built by `make guest`)
│           ├── CMakeLists.txt
│           ├── cmake/riscv64im-sp1.cmake
│           ├── linker/elf64lriscv.xn
│           └── src/
│               ├── main.cpp
│               ├── sp1_entrypoint.S
│               ├── sp1_runtime.cpp
│               └── include/sp1_syscalls.hpp
│
├── prover/                     ← Rust SP1 host (z6m_cpp_prover CLI)
│   ├── Cargo.toml
│   ├── build.rs                ← locates guest-build/z6m_guest.elf
│   └── src/main.rs             ← execute / prove / verify / setup
│
├── ef_test_to_ssz.py           ← convert EF BlockchainTest JSON → SSZ binary
├── gen_mock_input.py           ← generate synthetic SszStatelessInput
├── Makefile                    ← build orchestration
├── Cargo.toml                  ← workspace root
├── Cargo.lock
└── rust-toolchain.toml         ← pins rustc 1.93.0
```

> **`guest-build/`** is the CMake output directory (gitignored). It is created by
> `make guest` and contains `z6m_guest.elf`.

---

## Prerequisites

### 1. Clone (with submodule)

```bash
git clone --recurse-submodules https://github.com/<you>/z6m-sp1-prover.git
cd z6m-sp1-prover

# Or if you cloned without --recurse-submodules:
git submodule update --init --recursive
```

### 2. RISC-V toolchain (for building the C++ guest)

Install the xPack `riscv-none-elf-gcc` which bundles a newlib sysroot
(the Homebrew variant does **not** include one):

```bash
npm install -g xpm
xpm install -g @xpack-dev-tools/riscv-none-elf-gcc@latest
```

Verify:
```bash
riscv-none-elf-gcc --version
# riscv-none-elf-gcc (xPack GNU RISC-V Embedded GCC) 15.2.0
```

### 3. Rust toolchain

```bash
rustup toolchain install 1.93.0
rustup component add rust-src --toolchain 1.93.0
```

### 4. System dependencies

- CMake ≥ 3.28
- Git
- Python 3 (input generators)

---

## Build

### Step 1 — Build the C++ guest ELF

```bash
make guest
```

This runs CMake against `ere-guests/cpp/zkvm/sp1` using the
`riscv64im-sp1.cmake` toolchain file. On the first run, CMake will
`FetchContent` zilkworm from GitHub (~3–5 min). The ELF lands at:

```
guest-build/z6m_guest.elf   (~2.2 MB)
guest-build/z6m_guest.bin   (flat binary, ~1.9 MB)
```

### Step 2 — Build the Rust prover

```bash
make prover
# → target/release/z6m_cpp_prover
```

`prover/build.rs` embeds `guest-build/z6m_guest.elf` into the binary via
`include_elf!("z6m_guest")`. If the ELF is missing, the build fails with
a clear message.

### Step 3 — Build everything

```bash
make          # guest + prover
```

---

## Generate Test Inputs

The guest reads an SSZ-encoded `SszStatelessInput` from the SP1 hint stream.
Two helpers are provided — **no Ethereum node required**.

### Synthetic (mock) input

A structurally valid block with zeroed fields — useful for a quick smoke test:

```bash
make mock-input          # → mock_input.bin  (~620 bytes)
```

### Real block from EF test fixtures

Extracts the first valid block from any EF `BlockchainTest` JSON:

```bash
make real-input          # → real_input.bin  (ShanghaiLove_Cancun, ~725 bytes)

# Custom fixture:
make real-input \
  FIXTURE=ere-guests/cpp/tests/ethereum-tests/BlockchainTests/ValidBlocks/bcExploitTest/ShanghaiLove.json \
  OUT=shanghailove.bin
```

> **Note:** EF fixtures don't include a state witness, so `successful_validation`
> will be `false`. This is expected — the guest still runs the full decode and EVM
> initialisation path.

---

## Running the Pipeline

### Execute (no proof — fast, shows cycle count)

```bash
./target/release/z6m_cpp_prover execute --input mock_input.bin
```

Example output:
```
new_payload_request_root : 0x05787a20ed4cfd16a15603c95d4ee148de7f09df070f002026251b83d3359a6f
successful_validation    : false
total cycles             : 1,347,075,388
vkey hash                : 0x006e0d1cb43201517ca7b7c8f0c7ab6e7c12b53985dc0683b201ace03befec92
```

```bash
./target/release/z6m_cpp_prover execute --input real_input.bin
```
```
new_payload_request_root : 0x7684b54df8d4a25e864e9b3ec20790435ac9ae0e4b24294364e1b35c23671955
successful_validation    : false
total cycles             : 28,727,496,596
vkey hash                : 0x006e0d1cb43201517ca7b7c8f0c7ab6e7c12b53985dc0683b201ace03befec92
```

> The **vkey hash is deterministic** — it uniquely identifies the compiled guest
> program and is stable across executions.

### Prove

```bash
# Core proof — no recursion, least memory, verifiable locally
./target/release/z6m_cpp_prover prove \
    --input mock_input.bin \
    --output proof.bin \
    --mode core

# Compressed proof — recursive, required for Hypercube submission
./target/release/z6m_cpp_prover prove \
    --input mock_input.bin \
    --output proof.bin \
    --mode compressed
```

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

### RAM requirements (CPU prover)

| Proof mode | ~1.3B cycles (mock) | ~28.7B cycles (real block) |
|---|---|---|
| `core` | ~16 GB | > 128 GB |
| `compressed` | > 64 GB | > 512 GB |

For production-scale blocks use GPU proving:

```bash
SP1_PROVER=cuda ./target/release/z6m_cpp_prover prove \
    --input real_input.bin \
    --output proof.bin \
    --mode compressed
```

### SP1 acceleration

The guest is compiled with `-DSP1`, activating precompile acceleration in
zilkworm's SP1-patched evmone:

- **SHA-256** → SP1 native ecall (hardware-accelerated)
- **Keccak-256** → SP1 Keccak ecall

This saves tens of millions of RISC-V cycles vs. software implementations.

---

## Updating the submodule

To pull the latest changes from `ere-guests`:

```bash
cd ere-guests
git fetch origin feat/zilkworm
git checkout origin/feat/zilkworm
cd ..
git add ere-guests
git commit -m "chore: update ere-guests submodule"
make clean && make guest
```

---

## Related

- [`ere-guests`](https://github.com/developeruche/ere-guests/tree/feat/zilkworm/cpp) — canonical C++ guest source (this repo's submodule)
- [`zilkworm`](https://github.com/developeruche/zilkworm) — SP1-patched Ethereum execution library
- [SP1 Hypercube](https://github.com/erigontech/sp1) — Erigon's SP1 fork with CUDA support
