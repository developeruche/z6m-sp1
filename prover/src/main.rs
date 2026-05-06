//! SP1 Hypercube prover for the C++ stateless guest.
//!
//! Commands:
//!   execute  --input <file.bin>          # simulate without proof
//!   prove    --input <file.bin>          # generate SP1 proof
//!   verify   --proof <proof.bin>         # verify an existing proof
//!   setup                                # generate + save pk/vk

#![allow(clippy::redundant_field_names)]

use clap::{Parser, Subcommand};
use eyre::{eyre, Result};
use sp1_sdk::{
    include_elf, ProverClient, SP1ProofWithPublicValues, SP1Stdin, SP1VerifyingKey,
};
use std::path::PathBuf;
use tracing_subscriber::{fmt, EnvFilter};

// The C++ guest ELF built by `make guest`.
// SP1_ELF_z6m_guest is set by build.rs.
const Z6M_GUEST_ELF: &[u8] = include_elf!("z6m_guest");

#[derive(Parser, Debug)]
#[command(name = "z6m_cpp_prover", about = "SP1 prover for the C++ stateless guest")]
struct Args {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand, Debug)]
enum Command {
    /// Execute the guest program without generating a proof (fast sanity check)
    Execute {
        /// Path to SSZ-encoded SszStatelessInput binary
        #[arg(long)]
        input: PathBuf,
    },

    /// Generate an SP1 proof for the given input
    Prove {
        /// Path to SSZ-encoded SszStatelessInput binary
        #[arg(long)]
        input: PathBuf,

        /// Output path for the proof file (default: proof.bin)
        #[arg(long, default_value = "proof.bin")]
        output: PathBuf,

        /// Proof type: core | compressed | groth16 | plonk (default: compressed)
        #[arg(long, default_value = "compressed")]
        proof_type: String,

        /// Path to pre-generated proving key (skips setup if provided)
        #[arg(long)]
        pk: Option<PathBuf>,
    },

    /// Verify a previously generated proof
    Verify {
        /// Proof file (default: proof.bin)
        #[arg(long, default_value = "proof.bin")]
        proof: PathBuf,

        /// Verifying key file (default: vk.bin)
        #[arg(long, default_value = "vk.bin")]
        vk: PathBuf,
    },

    /// Generate and save proving + verifying keys
    Setup {
        /// Output path for proving key (default: pk.bin)
        #[arg(long, default_value = "pk.bin")]
        pk: PathBuf,

        /// Output path for verifying key (default: vk.bin)
        #[arg(long, default_value = "vk.bin")]
        vk: PathBuf,
    },
}

// ── Helpers ───────────────────────────────────────────────────────────────────

fn build_stdin(input_path: &PathBuf) -> Result<SP1Stdin> {
    let raw = std::fs::read(input_path)
        .map_err(|e| eyre!("Failed to read input file {}: {}", input_path.display(), e))?;

    let mut stdin = SP1Stdin::new();
    // Write the raw SSZ bytes directly; the guest reads them via read_vec_raw()
    stdin.write_slice(&raw);
    Ok(stdin)
}

fn load_vk(path: &PathBuf) -> Result<SP1VerifyingKey> {
    let bytes = std::fs::read(path)
        .map_err(|e| eyre!("Failed to read vk from {}: {}", path.display(), e))?;
    let vk: SP1VerifyingKey = bincode::deserialize(&bytes)
        .map_err(|e| eyre!("Failed to deserialize vk: {}", e))?;
    Ok(vk)
}

// ── Main ──────────────────────────────────────────────────────────────────────

#[tokio::main]
async fn main() -> Result<()> {
    let filter = EnvFilter::try_from_default_env()
        .unwrap_or_else(|_| EnvFilter::new("info"));
    fmt().with_env_filter(filter).init();

    let args = Args::parse();
    let client = ProverClient::from_env();

    match args.command {
        // ── Execute (no proof) ─────────────────────────────────────────────
        Command::Execute { input } => {
            let stdin = build_stdin(&input)?;
            let (pk, _vk) = client.setup(Z6M_GUEST_ELF);
            let (mut public_values, report) = client.execute(Z6M_GUEST_ELF, &stdin).run()?;

            // Parse public output: 32-byte block_hash + 1-byte valid flag
            let block_hash: [u8; 32] = public_values.read();
            let valid: u8 = public_values.read();

            println!("block_hash : 0x{}", hex::encode(block_hash));
            println!("valid      : {}", valid != 0);
            println!("cycles     : {}", report.total_instruction_count());
            println!("vkey       : {}", hex::encode(&pk.vk.bytes32()));
        }

        // ── Prove ─────────────────────────────────────────────────────────
        Command::Prove { input, output, proof_type, pk: pk_path } => {
            let stdin = build_stdin(&input)?;
            let (pk, vk) = client.setup(Z6M_GUEST_ELF);

            let proof = match proof_type.as_str() {
                "core"       => client.prove(&pk, &stdin).run()?,
                "compressed" => client.prove(&pk, &stdin).compressed().run()?,
                "groth16"    => client.prove(&pk, &stdin).groth16().run()?,
                "plonk"      => client.prove(&pk, &stdin).plonk().run()?,
                other        => return Err(eyre!("Unknown proof type: {}", other)),
            };

            // Verify locally before saving
            client.verify(&proof, &vk)?;
            println!("Proof verified locally ✓");

            // Save proof
            proof.save(&output)?;
            println!("Proof saved to {}", output.display());

            // Print public output
            let mut pv = proof.public_values.clone();
            let block_hash: [u8; 32] = pv.read();
            let valid: u8 = pv.read();
            println!("block_hash : 0x{}", hex::encode(block_hash));
            println!("valid      : {}", valid != 0);
            println!("vkey       : {}", hex::encode(&vk.bytes32()));

            let _ = pk_path; // pk_path currently unused; reserved for pre-generated key loading
        }

        // ── Verify ────────────────────────────────────────────────────────
        Command::Verify { proof, vk } => {
            let proof_bytes = std::fs::read(&proof)?;
            let proof: SP1ProofWithPublicValues = bincode::deserialize(&proof_bytes)?;
            let vk = load_vk(&vk)?;
            let client = ProverClient::from_env();
            client.verify(&proof, &vk)?;
            println!("Proof verified ✓");
        }

        // ── Setup ─────────────────────────────────────────────────────────
        Command::Setup { pk, vk } => {
            let (pk_val, vk_val) = client.setup(Z6M_GUEST_ELF);
            let pk_bytes = bincode::serialize(&pk_val)?;
            let vk_bytes = bincode::serialize(&vk_val)?;
            std::fs::write(&pk, &pk_bytes)?;
            std::fs::write(&vk, &vk_bytes)?;
            println!("Proving key  → {}", pk.display());
            println!("Verifying key → {}", vk.display());
            println!("vkey hash    : {}", hex::encode(&vk_val.bytes32()));
        }
    }

    Ok(())
}
