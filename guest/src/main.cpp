// guest/src/main.cpp — SP1 Hypercube C++ guest entry point
//
// Reads a single SSZ-encoded SszStatelessInput from the SP1 hint stream,
// executes stateless block validation, and commits the 32-byte
// hash_tree_root output as public values.

#include <z6m/stateless.hpp>
#include <z6m/stateless_types.hpp>
#include "include/sp1_syscalls.hpp"

#include <cstdint>
#include <cstring>

extern "C" int main() {
    // Read SSZ-encoded SszStatelessInput from the hint stream
    ReadVecResult input = read_vec_raw();

    sys_println("z6m_guest: stateless validation start");

    // Decode and execute
    SszStatelessInput si{};
    bool ok = ssz_decode_stateless_input(si, input.ptr, input.len);

    if (!ok) {
        sys_println("z6m_guest: SSZ decode failed");
        syscall_halt(1);
    }

    StatelessOutput out = run_stateless_guest(si);

    // Commit 32-byte hash_tree_root as public output
    syscall_write(SP1_FD_PUBLIC_VALUES,
                  out.block_hash.bytes,
                  sizeof(out.block_hash.bytes));

    // Commit 1-byte success flag
    uint8_t success = out.valid ? 1u : 0u;
    syscall_write(SP1_FD_PUBLIC_VALUES, &success, 1);

    sys_println(out.valid ? "z6m_guest: validation SUCCESS"
                          : "z6m_guest: validation FAILED");
    return 0;
}
