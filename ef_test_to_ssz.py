#!/usr/bin/env python3
"""
ef_test_to_ssz.py — Convert an EF BlockchainTest JSON fixture to SszStatelessInput binary.

Reads the first valid block from a BlockchainTest fixture and constructs a
SszStatelessInput with:
  - The execution payload populated from the block header + body
  - An empty state witness (state/codes/headers) — the guest will attempt
    stateless execution, validating that the pipeline works end-to-end
  - Chain config set to mainnet (chain_id=1)

The resulting binary can be fed directly to the C++ guest via `make execute`.

Usage:
    python3 ef_test_to_ssz.py --fixture path/to/Test.json --out real_input.bin
    python3 ef_test_to_ssz.py                            # uses ShanghaiLove fixture
"""

import struct
import argparse
import json
import sys
import os

# ── Low-level SSZ primitives ───────────────────────────────────────────────────

def u32le(v): return struct.pack("<I", v & 0xFFFFFFFF)
def u64le(v): return struct.pack("<Q", v & 0xFFFFFFFFFFFFFFFF)

def hex_to_bytes(h, pad=None):
    h = h.lstrip("0x") or "00"
    if len(h) % 2:
        h = "0" + h
    b = bytes.fromhex(h)
    if pad is not None:
        if len(b) < pad:
            b = b.rjust(pad, b"\x00")
        else:
            b = b[-pad:]
    return b

def hex_to_u64(h):
    return int(h, 16)

# ── SSZ container serialisers ─────────────────────────────────────────────────

def ssz_list_of_bytelist(items):
    """Serialize List[ByteList[N], M]: offset vector then concatenated items."""
    if not items:
        return b""
    n = len(items)
    base = 4 * n
    offsets = []
    cur = base
    for item in items:
        offsets.append(cur)
        cur += len(item)
    return b"".join(u32le(o) for o in offsets) + b"".join(items)


def ssz_execution_payload(hdr, txs_rlp_list, withdrawals_list):
    """
    SszExecutionPayload — 18 fields (17 per original spec + block_access_list).
    Field layout (SSZ):
      parent_hash[32], fee_recipient[20], state_root[32], receipts_root[32],
      logs_bloom[256], prev_randao[32],
      block_number u64, gas_limit u64, gas_used u64, timestamp u64,
      extra_data   OFFSET u32,
      base_fee_per_gas[32],
      block_hash[32],
      transactions OFFSET u32,
      withdrawals  OFFSET u32,
      blob_gas_used u64,
      excess_blob_gas u64,
      block_access_list OFFSET u32
    """
    # Fixed-size region length:
    # 32+20+32+32+256+32 = 404
    # 8+8+8+8             = 32
    # 4                   = 4  (extra_data offset)
    # 32+32               = 64 (base_fee + block_hash)
    # 4+4                 = 8  (transactions + withdrawals offsets)
    # 8+8                 = 16 (blob_gas_used + excess_blob_gas)
    # 4                   = 4  (block_access_list offset)
    FIXED = 404 + 32 + 4 + 64 + 8 + 16 + 4  # = 532

    extra_data        = hex_to_bytes(hdr.get("extraData", "0x"))
    base_fee          = hex_to_bytes(hdr.get("baseFeePerGas", "0x00"), pad=32)
    # Note: base_fee_per_gas in SSZ is LE-encoded uint256 (little-endian)
    base_fee_le       = base_fee[::-1]  # reverse for LE

    # Serialise transactions as List[ByteList[MAX_BYTES_PER_TX], MAX_TXS]
    txs_serialised    = ssz_list_of_bytelist(txs_rlp_list)

    # Withdrawals: each is fixed-size 44 bytes
    # [index u64][validator_index u64][address 20][amount u64]
    with_serialised   = b"".join(_encode_withdrawal(w) for w in withdrawals_list)

    block_access_list = b""  # not present in pre-Amsterdam blocks

    off_extra         = FIXED
    off_txs           = off_extra  + len(extra_data)
    off_withs         = off_txs    + len(txs_serialised)
    off_bal           = off_withs  + len(with_serialised)

    blob_gas_used     = hex_to_u64(hdr.get("blobGasUsed",   "0x0"))
    excess_blob_gas   = hex_to_u64(hdr.get("excessBlobGas", "0x0"))

    fixed_part = (
        hex_to_bytes(hdr["parentHash"],    pad=32)  +  # parent_hash
        hex_to_bytes(hdr["coinbase"],      pad=20)  +  # fee_recipient
        hex_to_bytes(hdr["stateRoot"],     pad=32)  +  # state_root
        hex_to_bytes(hdr["receiptTrie"],   pad=32)  +  # receipts_root
        hex_to_bytes(hdr["bloom"],         pad=256) +  # logs_bloom
        hex_to_bytes(hdr["mixHash"],       pad=32)  +  # prev_randao
        u64le(hex_to_u64(hdr["number"]))             +  # block_number
        u64le(hex_to_u64(hdr["gasLimit"]))           +  # gas_limit
        u64le(hex_to_u64(hdr["gasUsed"]))            +  # gas_used
        u64le(hex_to_u64(hdr["timestamp"]))          +  # timestamp
        u32le(off_extra)                              +  # extra_data OFFSET
        base_fee_le                                   +  # base_fee_per_gas LE[32]
        hex_to_bytes(hdr["hash"],          pad=32)   +  # block_hash
        u32le(off_txs)                                +  # transactions OFFSET
        u32le(off_withs)                              +  # withdrawals OFFSET
        u64le(blob_gas_used)                          +  # blob_gas_used
        u64le(excess_blob_gas)                        +  # excess_blob_gas
        u32le(off_bal)                                   # block_access_list OFFSET
    )
    assert len(fixed_part) == FIXED, f"fixed_part size {len(fixed_part)} != {FIXED}"

    var_part = extra_data + txs_serialised + with_serialised + block_access_list
    return fixed_part + var_part


def _encode_withdrawal(w):
    """Encode a single withdrawal as 44 fixed bytes."""
    return (
        u64le(hex_to_u64(w["index"]))           +
        u64le(hex_to_u64(w["validatorIndex"]))  +
        hex_to_bytes(w["address"],   pad=20)    +
        u64le(hex_to_u64(w["amount"]))
    )


def ssz_execution_requests():
    """SszExecutionRequests — all empty (no deposit/withdrawal/consolidation requests)."""
    FIXED = 12
    return u32le(FIXED) + u32le(FIXED) + u32le(FIXED)


def ssz_new_payload_request(ep_bytes, parent_beacon_block_root=None):
    """
    SszNewPayloadRequest:
      execution_payload      OFFSET u32
      versioned_hashes       OFFSET u32
      parent_beacon_block_root[32]
      execution_requests     OFFSET u32
    Fixed = 4+4+32+4 = 44
    """
    FIXED = 44
    vh = b""          # empty versioned hashes list
    er = ssz_execution_requests()
    pbr = parent_beacon_block_root or bytes(32)

    off_ep = FIXED
    off_vh = off_ep + len(ep_bytes)
    off_er = off_vh + len(vh)

    fixed = (
        u32le(off_ep) +
        u32le(off_vh) +
        pbr           +
        u32le(off_er)
    )
    return fixed + ep_bytes + vh + er


def ssz_execution_witness():
    """SszExecutionWitness — empty state/codes/headers lists."""
    FIXED = 12
    return u32le(FIXED) + u32le(FIXED) + u32le(FIXED)


def ssz_chain_config(chain_id=1):
    """SszChainConfig — fixed 8 bytes."""
    return u64le(chain_id)


def build_ssz_stateless_input(new_payload_bytes, witness_bytes, chain_id=1):
    """
    SszStatelessInput:
      new_payload_request  OFFSET u32
      witness              OFFSET u32
      chain_config         INLINE u64  (fixed field, no offset)
      public_keys          OFFSET u32
    Fixed header = 4+4+8+4 = 20
    """
    FIXED = 20
    cc = ssz_chain_config(chain_id)
    pk = b""  # empty public_keys list

    off_npr = FIXED
    off_wit = off_npr + len(new_payload_bytes)
    off_pk  = off_wit + len(witness_bytes)

    header = (
        u32le(off_npr) +
        u32le(off_wit) +
        cc             +  # inline (fixed u64)
        u32le(off_pk)
    )
    return header + new_payload_bytes + witness_bytes + pk


# ── EF Fixture → SSZ ──────────────────────────────────────────────────────────

def extract_raw_txs_from_block_rlp(block_rlp_hex):
    """
    Decode the block RLP to extract raw signed transaction RLP bytes.
    Block RLP = RLP([header, transactions, uncles, withdrawals?])
    We use a minimal RLP decoder to get the tx list items.
    """
    data = bytes.fromhex(block_rlp_hex.lstrip("0x"))
    return _rlp_decode_block_txs(data)


def _rlp_decode_len(data, pos):
    """Returns (length, header_length) of the RLP item at pos."""
    b = data[pos]
    if b < 0x80:
        return 1, 0  # single byte
    elif b < 0xB8:
        return b - 0x80, 1
    elif b < 0xC0:
        nl = b - 0xB7
        length = int.from_bytes(data[pos+1:pos+1+nl], "big")
        return length, 1 + nl
    elif b < 0xF8:
        return b - 0xC0, 1
    else:
        nl = b - 0xF7
        length = int.from_bytes(data[pos+1:pos+1+nl], "big")
        return length, 1 + nl


def _rlp_is_list(data, pos):
    return data[pos] >= 0xC0


def _rlp_list_items(data, pos):
    """Yield (start, end) byte ranges of top-level items in an RLP list at pos."""
    b = data[pos]
    if b < 0xC0:
        raise ValueError("not a list")
    if b < 0xF8:
        total = b - 0xC0
        hdr = 1
    else:
        nl = b - 0xF7
        total = int.from_bytes(data[pos+1:pos+1+nl], "big")
        hdr = 1 + nl
    end = pos + hdr + total
    cur = pos + hdr
    while cur < end:
        item_b = data[cur]
        if item_b < 0x80:
            yield cur, cur + 1
            cur += 1
        elif item_b < 0xB8:
            l = item_b - 0x80
            yield cur, cur + 1 + l
            cur += 1 + l
        elif item_b < 0xC0:
            nl = item_b - 0xB7
            l = int.from_bytes(data[cur+1:cur+1+nl], "big")
            yield cur, cur + 1 + nl + l
            cur += 1 + nl + l
        elif item_b < 0xF8:
            l = item_b - 0xC0
            yield cur, cur + 1 + l
            cur += 1 + l
        else:
            nl = item_b - 0xF7
            l = int.from_bytes(data[cur+1:cur+1+nl], "big")
            yield cur, cur + 1 + nl + l
            cur += 1 + nl + l


def _rlp_decode_block_txs(data):
    """Return list of raw RLP-encoded transaction bytes from a block RLP."""
    # Block = [header, txs_list, uncles_list, ...]
    block_items = list(_rlp_list_items(data, 0))
    if len(block_items) < 2:
        return []
    # txs_list is the second item
    txs_start, txs_end = block_items[1]
    tx_items = list(_rlp_list_items(data, txs_start))
    result = []
    for s, e in tx_items:
        result.append(data[s:e])
    return result


def ef_fixture_to_ssz(fixture_path):
    with open(fixture_path) as f:
        doc = json.load(f)

    # Take the first test case in the file
    test_name = list(doc.keys())[0]
    tc = doc[test_name]

    print(f"Converting: {test_name}")
    print(f"  network : {tc.get('network', 'unknown')}")
    print(f"  blocks  : {len(tc.get('blocks', []))}")

    # Find the first valid block
    block = None
    for b in tc.get("blocks", []):
        if not b.get("expectException"):
            block = b
            break

    if block is None:
        raise ValueError("No valid block found in fixture")

    hdr = block["blockHeader"]
    block_rlp_hex = block["rlp"]

    # Extract raw transaction RLP bytes from the block RLP
    txs_raw = extract_raw_txs_from_block_rlp(block_rlp_hex)
    print(f"  txs     : {len(txs_raw)}")

    # Withdrawals
    withdrawals = block.get("withdrawals", []) or []
    print(f"  withdrawals: {len(withdrawals)}")

    # Parent beacon block root (Prague/Cancun)
    pbr_hex = hdr.get("parentBeaconBlockRoot") or "0x" + "00" * 32
    pbr = hex_to_bytes(pbr_hex, pad=32)

    # Build SSZ pieces
    ep    = ssz_execution_payload(hdr, txs_raw, withdrawals)
    npr   = ssz_new_payload_request(ep, pbr)
    wit   = ssz_execution_witness()  # empty — no witness in EF fixtures
    ssz   = build_ssz_stateless_input(npr, wit, chain_id=1)

    return ssz, test_name


# ── Entry point ───────────────────────────────────────────────────────────────

DEFAULT_FIXTURE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "../ere-guests/cpp/tests/ethereum-tests/BlockchainTests/ValidBlocks"
    "/bcExploitTest/ShanghaiLove.json"
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", default=DEFAULT_FIXTURE,
                        help="Path to EF BlockchainTest JSON fixture")
    parser.add_argument("--out", default="real_input.bin",
                        help="Output SSZ binary path")
    args = parser.parse_args()

    if not os.path.exists(args.fixture):
        print(f"ERROR: fixture not found: {args.fixture}", file=sys.stderr)
        sys.exit(1)

    ssz_bytes, name = ef_fixture_to_ssz(args.fixture)

    with open(args.out, "wb") as f:
        f.write(ssz_bytes)

    print(f"\nWritten {len(ssz_bytes)} bytes → {args.out}")
    print(f"Use with: make execute INPUT={args.out}")


if __name__ == "__main__":
    main()
