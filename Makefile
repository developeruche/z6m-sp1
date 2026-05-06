SHELL  = /bin/bash
.SHELLFLAGS = -o pipefail -c

NPROC   := $(shell nproc 2>/dev/null || sysctl -n hw.logicalcpu)
PYTHON  := python3
ROOT    := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))

# ── Guest source (ere-guests submodule) ────────────────────────────────────────
GUEST_SRC  := $(ROOT)/ere-guests/cpp/zkvm/sp1
GUEST_BLD  := $(ROOT)/guest-build
GUEST_ELF  := $(GUEST_BLD)/z6m_guest.elf

# ── Toolchain file (from the submodule) ────────────────────────────────────────
TOOLCHAIN  := $(GUEST_SRC)/cmake/riscv64im-sp1.cmake

.PHONY: all guest prover execute prove verify setup mock-input real-input clean

all: guest prover

# ── Build the C++ guest ELF ────────────────────────────────────────────────────
#
# Sources are taken directly from the ere-guests submodule:
#   ere-guests/cpp/zkvm/sp1/   (CMakeLists.txt, src/, cmake/, linker/)
#
# The ELF lands at guest-build/z6m_guest.elf and is embedded by the Rust
# prover via include_elf!("z6m_guest") in prover/build.rs.
guest:
	@if [ ! -f "$(GUEST_SRC)/CMakeLists.txt" ]; then \
	    echo "ERROR: submodule not initialised. Run:"; \
	    echo "  git submodule update --init --recursive"; \
	    exit 1; \
	fi
	cmake -S $(GUEST_SRC) -B $(GUEST_BLD) \
		-DCMAKE_TOOLCHAIN_FILE=$(TOOLCHAIN) \
		-DCMAKE_BUILD_TYPE=Release
	cmake --build $(GUEST_BLD) -j$(NPROC)
	@echo "Guest ELF: $(GUEST_ELF)"

# ── Build the Rust SP1 host prover ─────────────────────────────────────────────
prover: guest
	cargo build --release --manifest-path $(ROOT)/prover/Cargo.toml
	@echo "Prover binary: $(ROOT)/target/release/z6m_cpp_prover"

# ── Convenience targets ────────────────────────────────────────────────────────

# Run guest in SP1 executor (no proof — just cycle count + output)
# Usage: make execute INPUT=path/to/input.bin
execute: prover
	$(ROOT)/target/release/z6m_cpp_prover execute --input $(INPUT)

# Generate a proof
# Usage: make prove INPUT=path/to/input.bin [OUTPUT=proof.bin] [PROOF_TYPE=core]
prove: prover
	$(ROOT)/target/release/z6m_cpp_prover prove \
		--input $(INPUT) \
		--output $(or $(OUTPUT),proof.bin) \
		--mode $(or $(PROOF_TYPE),core)

# Verify a proof
# Usage: make verify [PROOF=proof.bin]
verify: prover
	$(ROOT)/target/release/z6m_cpp_prover verify \
		--proof $(or $(PROOF),proof.bin)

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
	rm -rf $(GUEST_BLD) $(ROOT)/target
	rm -f $(ROOT)/mock_input.bin $(ROOT)/real_input.bin
