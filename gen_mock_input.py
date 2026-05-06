#!/usr/bin/env python3
"""
gen_mock_input.py — Generate a minimal synthetic SszStatelessInput binary for testing.

This produces a structurally valid SSZ file that the C++ guest can decode without
crashing. The block has no transactions, no withdrawals, and an empty state witness.
It will fail stateless validation (the state root won't match) but it fully exercises
the prover plumbing: SSZ decode → EVM setup → halt with output.

Usage:
    python3 gen_mock_input.py                   # writes mock_input.bin
    python3 gen_mock_input.py --out my_input.bin
"""

import struct
import argparse

def u8(v):   return bytes([v & 0xFF])
def u32le(v): return struct.pack("<I", v)
def u64le(v): return struct.pack("<Q", v)
def b32():   return bytes(32)   # 32 zero bytes
def b20():   return bytes(20)   # 20 zero bytes

# SSZ helpers
def ssz_offset(v): return u32le(v)

def ssz_serialize_list_of_bytelist(items):
    """Serialize List[ByteList[N], M]: offset vector + concatenated items."""
    if not items:
        return b""
    n = len(items)
    offsets = []
    cur = 4 * n
    for item in items:
        offsets.append(cur)
        cur += len(item)
    return b"".join(u32le(o) for o in offsets) + b"".join(items)

def ssz_serialize_execution_payload():
    """
    SszExecutionPayload (all fixed + variable fields per spec):
      parent_hash[32], fee_recipient[20], state_root[32], receipts_root[32],
      logs_bloom[256], prev_randao[32], block_number u64, gas_limit u64,
      gas_used u64, timestamp u64, extra_data offset u32, base_fee_per_gas[32],
      block_hash[32], transactions offset u32, withdrawals offset u32,
      blob_gas_used u64, excess_blob_gas u64, block_access_list offset u32
    """
    # Fixed part size:
    # 32+20+32+32+256+32 = 404 (fixed bytes)
    # 8+8+8+8 = 32 (u64s before extra_data)
    # 4 (extra_data offset)
    # 32 (base_fee_per_gas)
    # 32 (block_hash)
    # 4+4 (transactions + withdrawals offsets)
    # 8+8 (blob_gas_used + excess_blob_gas)
    # 4 (block_access_list offset)
    # Total fixed = 404 + 32 + 4 + 32 + 32 + 8 + 8 + 4 = 524
    FIXED_SIZE = 404 + 32 + 4 + 32 + 32 + 8 + 8 + 4

    extra_data   = b""       # empty ByteList
    transactions = b""       # empty List[ByteList]  → serialize as empty
    withdrawals  = b""       # empty List[SszWithdrawal] → zero bytes
    block_access_list = b""  # empty ByteList

    # Variable offsets (from start of variable part = FIXED_SIZE)
    off_extra_data        = FIXED_SIZE
    off_transactions      = off_extra_data + len(extra_data)
    off_withdrawals       = off_transactions + len(transactions)
    off_block_access_list = off_withdrawals + len(withdrawals)

    fixed = (
        b32()              +  # parent_hash
        b20()              +  # fee_recipient
        b32()              +  # state_root
        b32()              +  # receipts_root
        bytes(256)         +  # logs_bloom
        b32()              +  # prev_randao
        u64le(1)           +  # block_number = 1
        u64le(30_000_000)  +  # gas_limit
        u64le(0)           +  # gas_used
        u64le(1_700_000_000) +  # timestamp
        u32le(off_extra_data)        +  # extra_data offset
        bytes(32)          +  # base_fee_per_gas (LE uint256)
        b32()              +  # block_hash
        u32le(off_transactions)      +  # transactions offset
        u32le(off_withdrawals)       +  # withdrawals offset
        u64le(0)           +  # blob_gas_used
        u64le(0)           +  # excess_blob_gas
        u32le(off_block_access_list)    # block_access_list offset
    )

    variable = extra_data + transactions + withdrawals + block_access_list
    return fixed + variable


def ssz_serialize_versioned_hashes():
    return b""  # empty list

def ssz_serialize_execution_requests():
    """
    SszExecutionRequests: deposits offset, withdrawals offset, consolidations offset
    + variable parts (all empty)
    """
    FIXED = 12  # 3 × u32le offsets
    return (
        u32le(FIXED) +   # deposits offset (points to start of variable part)
        u32le(FIXED) +   # withdrawals offset (same — all empty)
        u32le(FIXED)     # consolidations offset
        # variable part: empty
    )

def ssz_serialize_new_payload_request():
    """
    SszNewPayloadRequest:
      execution_payload offset u32
      versioned_hashes  offset u32
      parent_beacon_block_root[32]
      execution_requests offset u32
    Fixed size = 4+4+32+4 = 44
    """
    FIXED = 44
    ep    = ssz_serialize_execution_payload()
    vh    = ssz_serialize_versioned_hashes()
    er    = ssz_serialize_execution_requests()

    off_ep = FIXED
    off_vh = off_ep + len(ep)
    off_er = off_vh + len(vh)

    fixed = (
        u32le(off_ep) +
        u32le(off_vh) +
        b32()         +  # parent_beacon_block_root
        u32le(off_er)
    )
    return fixed + ep + vh + er

def ssz_serialize_execution_witness():
    """
    SszExecutionWitness:
      state   offset u32
      codes   offset u32
      headers offset u32
    + variable (all empty lists)
    """
    FIXED = 12
    return (
        u32le(FIXED) +  # state offset
        u32le(FIXED) +  # codes offset (same — empty)
        u32le(FIXED)    # headers offset (same — empty)
        # variable: empty
    )

def ssz_serialize_chain_config():
    """SszChainConfig: chain_id u64le (mainnet = 1)"""
    return u64le(1)

def ssz_serialize_public_keys():
    """empty List[ByteList[65], 2^20]"""
    return b""

def build_ssz_stateless_input():
    """
    SszStatelessInput:
      new_payload_request offset u32
      witness             offset u32
      chain_config        (fixed u64 — 8 bytes, no offset)
      public_keys         offset u32
    Fixed header = 4+4+8+4 = 20 bytes
    """
    FIXED = 20

    npr = ssz_serialize_new_payload_request()
    wit = ssz_serialize_execution_witness()
    cc  = ssz_serialize_chain_config()   # 8 bytes, fixed — included in variable area
    pk  = ssz_serialize_public_keys()

    # chain_config is fixed-size → it goes inline, not as offset
    # Per SSZ spec: fixed fields (no offset), variable fields (offset)
    # SszChainConfig is fixed (u64) → goes inline at its position
    # new_payload_request and witness are variable → offsets
    # public_keys is variable → offset

    # Layout: [off_npr u32][off_wit u32][chain_id u64][off_pk u32] [npr][wit][pk]
    off_npr = FIXED
    off_wit = off_npr + len(npr)
    off_pk  = off_wit + len(wit)

    header = (
        u32le(off_npr) +
        u32le(off_wit) +
        cc             +  # chain_config inline (fixed u64)
        u32le(off_pk)
    )

    return header + npr + wit + pk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="mock_input.bin")
    args = parser.parse_args()

    data = build_ssz_stateless_input()
    with open(args.out, "wb") as f:
        f.write(data)

    print(f"Written {len(data)} bytes → {args.out}")
    print("Use with: make execute INPUT=" + args.out)


if __name__ == "__main__":
    main()
