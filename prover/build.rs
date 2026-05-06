use std::path::Path;

fn main() {
    // Point SP1_ELF_z6m_guest at the C++ guest ELF built by `make guest`.
    // The ELF must exist before building the prover.
    let manifest_dir = std::env::var("CARGO_MANIFEST_DIR").unwrap();
    let elf_path = Path::new(&manifest_dir)
        .join("../guest/build/z6m_guest.elf")
        .canonicalize()
        .expect(
            "C++ guest ELF not found — build it first with:\n  make guest"
        );

    println!("cargo:rerun-if-changed={}", elf_path.display());
    println!("cargo:rustc-env=SP1_ELF_z6m_guest={}", elf_path.display());
}
