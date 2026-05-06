SHELL  = /bin/bash
.SHELLFLAGS = -o pipefail -c

NPROC   := $(shell nproc 2>/dev/null || sysctl -n hw.logicalcpu)
PYTHON  := python3
ROOT  := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))

.PHONY: all guest prover execute prove verify setup mock-input real-input clean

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

# ── Test input generation ─────────────────────────────────────────────────────

# Minimal synthetic SSZ input (no Ethereum node needed)
mock-input:
	$(PYTHON) $(ROOT)/gen_mock_input.py --out $(ROOT)/mock_input.bin
	@echo "Generated mock_input.bin"

# Real block from EF BlockchainTest fixtures (no Ethereum node needed)
# Usage: make real-input [FIXTURE=path/to/Test.json] [OUT=real_input.bin]
real-input:
	$(PYTHON) $(ROOT)/ef_test_to_ssz.py \
		$(if $(FIXTURE),--fixture $(FIXTURE)) \
		--out $(or $(OUT),$(ROOT)/real_input.bin)

clean:
	rm -rf $(ROOT)/guest/build $(ROOT)/target
	rm -f $(ROOT)/mock_input.bin $(ROOT)/real_input.bin
