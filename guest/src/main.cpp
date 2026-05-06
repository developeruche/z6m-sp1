// guest/src/main.cpp — SP1 Hypercube C++ stateless guest entry point
//
// Reads SSZ-encoded SszStatelessInput from the SP1 hint stream, runs the
// full stateless validation pipeline, and commits the 33-byte output
// (32-byte hash_tree_root + 1-byte valid flag) as public values.

#include <z6m/stateless.hpp>
#include "include/sp1_syscalls.hpp"

#include <cstdint>

extern "C" int main() {
    // Read raw SSZ bytes from the hint stream
    ReadVecResult input = read_vec_raw();

    sys_println("z6m_guest: stateless validation start");

    // Run the full spec pipeline: decode → EVM execute → hash_tree_root
    z6m::StatelessValidatorOutput out =
        z6m::run_stateless_guest(input.ptr, input.len);

    // Commit 32-byte new_payload_request_root (the public commitment)
    syscall_write(SP1_FD_PUBLIC_VALUES,
                  out.new_payload_request_root,
                  sizeof(out.new_payload_request_root));

    // Commit 1-byte success flag
    uint8_t success = out.successful_validation ? 1u : 0u;
    syscall_write(SP1_FD_PUBLIC_VALUES, &success, 1);

    sys_println(out.successful_validation
                ? "z6m_guest: validation SUCCESS"
                : "z6m_guest: validation FAILED (expected for empty witness)");
    return 0;
}
