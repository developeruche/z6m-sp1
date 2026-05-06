# Z6M C++ Guest for SP1 Hypercube

This is a test pipeline for testing [SP1 zkVM](https://github.com/succinctlabs/sp1) hypercube prover with a C++ evm guest.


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


## Build

### 1. Build the C++ guest ELF

```bash
make guest
```

### 2. Build the Rust host prover

```bash
make prover
```

### 3. Build everything

```bash
make
```

## Generate Test Inputs

The guest expects an SSZ-encoded `SszStatelessInput` binary on stdin. Two helpers
are provided — no Ethereum node required.

### Synthetic (mock) input

A structurally valid but synthetic block with zeroed fields:

```bash
make mock-input
```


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

CPU proving for production block sizes requires substantial RAM. Use a machine
with a GPU and set `SP1_PROVER=cuda` to use the CUDA prover:

```bash
SP1_PROVER=cuda ./target/release/z6m_cpp_prover prove \
    --input real_input.bin \
    --output proof.bin \
    --mode compressed
```