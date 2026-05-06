SHELL  = /bin/bash
.SHELLFLAGS = -o pipefail -c

NPROC := $(shell nproc 2>/dev/null || sysctl -n hw.logicalcpu)
ROOT  := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))

.PHONY: all guest prover execute prove verify setup clean

all: guest prover

# ── Step 1: Build the RISC-V C++ guest ELF ────────────────────────────────────
guest:
	cmake -S $(ROOT)/guest -B $(ROOT)/guest/build \
		-DCMAKE_TOOLCHAIN_FILE=$(ROOT)/guest/cmake/riscv64im-sp1.cmake \
		-DCMAKE_BUILD_TYPE=Release
	cmake --build $(ROOT)/guest/build -j$(NPROC)
	@echo "Guest ELF: $(ROOT)/guest/build/z6m_guest.elf"

# ── Step 2: Build the Rust SP1 prover host ────────────────────────────────────
# Requires the guest ELF to already exist (build.rs will fail otherwise).
prover: guest
	cargo build --release --manifest-path $(ROOT)/Cargo.toml
	@echo "Prover binary: $(ROOT)/target/release/z6m_cpp_prover"

# ── Convenience targets ────────────────────────────────────────────────────────

# Run guest in SP1 executor (no proof — just cycle count + output)
# Usage: make execute INPUT=path/to/input.bin
execute: prover
	$(ROOT)/target/release/z6m_cpp_prover execute --input $(INPUT)

# Generate a proof
# Usage: make prove INPUT=path/to/input.bin [OUTPUT=proof.bin] [PROOF_TYPE=compressed]
prove: prover
	$(ROOT)/target/release/z6m_cpp_prover prove \
		--input $(INPUT) \
		--output $(or $(OUTPUT),proof.bin) \
		--proof-type $(or $(PROOF_TYPE),compressed)

# Verify a proof
# Usage: make verify [PROOF=proof.bin] [VK=vk.bin]
verify: prover
	$(ROOT)/target/release/z6m_cpp_prover verify \
		--proof $(or $(PROOF),proof.bin) \
		--vk $(or $(VK),vk.bin)

# Generate + save proving and verifying keys
setup: prover
	$(ROOT)/target/release/z6m_cpp_prover setup

clean:
	rm -rf $(ROOT)/guest/build $(ROOT)/target
