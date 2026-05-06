# z6m C++ Guest Prover

SP1 Hypercube prover for the C++ stateless Ethereum guest program.

## Structure

```
cppguest-test/
├── guest/              # C++ RISC-V bare-metal guest (produces z6m_guest.elf)
│   ├── CMakeLists.txt
│   ├── cmake/
│   │   └── riscv64im-sp1.cmake   # Cross-compilation toolchain
│   ├── elf64lriscv.xn            # Linker script
│   └── src/
│       ├── main.cpp              # Guest entry point
│       ├── sp1_entrypoint.S      # RISC-V _start
│       ├── sp1_runtime.cpp       # SP1 syscalls + halt/write/read
│       ├── memmove.cpp
│       └── include/
│           └── sp1_syscalls.hpp  # Accelerated ecall wrappers
├── prover/             # Rust SP1 host (loads ELF, drives proving)
│   ├── Cargo.toml
│   ├── build.rs        # Locates z6m_guest.elf for include_elf!()
│   └── src/
│       └── main.rs     # execute / prove / verify / setup CLI
├── .cargo/
│   └── config.toml     # rv64im cross-compile settings
├── Cargo.toml          # Rust workspace
├── rust-toolchain.toml
└── Makefile
```

## Prerequisites

1. **SP1 Hypercube toolchain** (erigontech fork):
   ```bash
   git clone https://github.com/succinctlabs/sp1-wip
   cd sp1-wip/crates/cli && cargo install --locked --path .
   cargo prove install-toolchain
   ```

2. **RISC-V GCC toolchain** (xPack riscv-none-elf-gcc):
   ```bash
   npm install --location=global xpm@latest
   xpm install @xpack-dev-tools/riscv-none-elf-gcc@latest --global
   ```

## Building

```bash
# Build the C++ guest ELF
make guest

# Build the Rust prover host
make prover

# Or both at once
make
```

## Usage

### Execute (fast — no proof, just cycles + output)
```bash
make execute INPUT=path/to/input.bin
# or directly:
./target/release/z6m_cpp_prover execute --input input.bin
```

### Generate a proof
```bash
make prove INPUT=input.bin OUTPUT=proof.bin PROOF_TYPE=compressed
```

### Verify a proof
```bash
make verify PROOF=proof.bin VK=vk.bin
```

### Generate proving + verifying keys
```bash
make setup
# → pk.bin, vk.bin
```

## Input format

The input file must be an SSZ-encoded `SszStatelessInput` binary as defined
by the Amsterdam fork specification. Use the Rust `z6m_common::fetch_block_and_witness`
to fetch and encode a real block, or generate a test input from the EF test fixtures.

## Environment variables

| Variable | Description |
|---|---|
| `SP1_PROVER=mock` | Skip actual proving (useful for CI) |
| `SP1_PROVER=cuda` | GPU proving |
| `RUST_LOG=info` | Enable tracing output |

```bash
SP1_PROVER=mock make execute INPUT=input.bin
RUST_LOG=info SP1_PROVER=cuda make prove INPUT=input.bin
```
