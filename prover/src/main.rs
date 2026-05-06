//! SP1 Hypercube prover for the C++ stateless guest.
//!
//! Commands:
//!   execute --input <file.bin>     simulate without proof (prints cycles + output)
//!   prove   --input <file.bin>     generate SP1 compressed proof
//!   verify  --proof <proof.bin>    verify an existing proof

use clap::{Parser, Subcommand};
use eyre::{eyre, Result};
use sp1_sdk::{
    include_elf, CpuProver, Elf, HashableKey, Prover, ProverClient,
    ProveRequest, ProvingKey, SP1ProofWithPublicValues, SP1Stdin,
};
use std::path::PathBuf;
use tracing_subscriber::{fmt, EnvFilter};

const Z6M_ELF: Elf = include_elf!("z6m_guest");

#[derive(Parser, Debug)]
#[command(name = "z6m_cpp_prover", about = "SP1 prover for the C++ stateless guest")]
struct Args {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand, Debug)]
enum Command {
    Execute { #[arg(long)] input: PathBuf },
    Prove   { #[arg(long)] input: PathBuf,
               #[arg(long, default_value = "proof.bin")] output: PathBuf,
               /// Proof mode: core | compressed | groth16 | plonk
               #[arg(long, default_value = "core")] mode: String },
    Verify  { #[arg(long, default_value = "proof.bin")] proof: PathBuf },
}

fn build_stdin(path: &PathBuf) -> Result<SP1Stdin> {
    let raw = std::fs::read(path)
        .map_err(|e| eyre!("cannot read {}: {}", path.display(), e))?;
    let mut stdin = SP1Stdin::new();
    stdin.write_slice(&raw);
    Ok(stdin)
}

fn print_public_values(proof: &SP1ProofWithPublicValues) {
    let mut pv = proof.public_values.clone();
    let root: [u8; 32] = pv.read();
    let valid: u8 = pv.read();
    println!("new_payload_request_root : 0x{}", hex::encode(root));
    println!("successful_validation    : {}", valid != 0);
}

async fn make_cpu_prover() -> CpuProver {
    ProverClient::builder().cpu().build().await
}

#[tokio::main]
async fn main() -> Result<()> {
    let filter = EnvFilter::try_from_default_env()
        .unwrap_or_else(|_| EnvFilter::new("info"));
    fmt().with_env_filter(filter).init();

    let args = Args::parse();

    match args.command {
        // ── Execute (no proof) ─────────────────────────────────────────────
        Command::Execute { input } => {
            let stdin = build_stdin(&input)?;
            let prover = make_cpu_prover().await;

            let pk = prover.setup(Z6M_ELF).await
                .map_err(|e| eyre!("setup: {e}"))?;

            let (mut output, report) = prover
                .execute(Z6M_ELF, stdin)
                .await
                .map_err(|e| eyre!("execute: {e}"))?;

            let root: [u8; 32] = output.read();
            let valid: u8 = output.read();
            println!("new_payload_request_root : 0x{}", hex::encode(root));
            println!("successful_validation    : {}", valid != 0);
            println!("total cycles             : {}", report.total_instruction_count());
            // bytes32() returns a hex String (e.g. "0xabcd...")
            println!("vkey hash                : {}", pk.verifying_key().bytes32());
        }

        // ── Prove ──────────────────────────────────────────────────────────
        Command::Prove { input, output, mode } => {
            let stdin = build_stdin(&input)?;
            let prover = make_cpu_prover().await;
            let pk = prover.setup(Z6M_ELF).await
                .map_err(|e| eyre!("setup: {e}"))?;

            println!("Generating {} proof …", mode);
            let proof = match mode.as_str() {
                "core"       => prover.prove(&pk, stdin).core().await
                                    .map_err(|e| eyre!("prove: {e}"))?,
                "compressed" => prover.prove(&pk, stdin).compressed().await
                                    .map_err(|e| eyre!("prove: {e}"))?,
                "groth16"    => prover.prove(&pk, stdin).groth16().await
                                    .map_err(|e| eyre!("prove: {e}"))?,
                "plonk"      => prover.prove(&pk, stdin).plonk().await
                                    .map_err(|e| eyre!("prove: {e}"))?,
                other        => return Err(eyre!("Unknown proof mode: {other}")),
            };

            prover.verify(&proof, pk.verifying_key(), None)
                .map_err(|e| eyre!("local verify: {e}"))?;
            println!("Proof verified locally ✓");

            proof.save(&output)
                .map_err(|e| eyre!("save: {e}"))?;
            println!("Proof saved → {}", output.display());
            print_public_values(&proof);
            println!("vkey hash : {}", pk.verifying_key().bytes32());
        }

        // ── Verify ────────────────────────────────────────────────────────
        Command::Verify { proof } => {
            let proof = SP1ProofWithPublicValues::load(&proof)
                .map_err(|e| eyre!("load proof: {e}"))?;
            let prover = make_cpu_prover().await;
            let pk = prover.setup(Z6M_ELF).await
                .map_err(|e| eyre!("setup: {e}"))?;
            prover.verify(&proof, pk.verifying_key(), None)
                .map_err(|e| eyre!("verify: {e}"))?;
            println!("Proof verified ✓");
            print_public_values(&proof);
        }
    }

    Ok(())
}
