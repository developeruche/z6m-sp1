use std::path::Path;

fn main() {
    // The C++ guest ELF is built from the ere-guests submodule by `make guest`.
    // It lands at <repo-root>/guest-build/z6m_guest.elf.
    //
    // Build order:
    //   1. git submodule update --init --recursive
    //   2. make guest      ← produces guest-build/z6m_guest.elf
    //   3. make prover     ← this build.rs runs, embeds the ELF
    let manifest_dir = std::env::var("CARGO_MANIFEST_DIR").unwrap();
    let elf_path = Path::new(&manifest_dir)
        .join("../guest-build/z6m_guest.elf")
        .canonicalize()
        .expect(
            "\n\nC++ guest ELF not found.\n\
             Build it first with:\n\
             \n\
             \  git submodule update --init --recursive\n\
             \  make guest\n\
             \n\
             Then re-run `make prover` or `cargo build --release`.\n"
        );

    println!("cargo:rerun-if-changed={}", elf_path.display());
    println!("cargo:rustc-env=SP1_ELF_z6m_guest={}", elf_path.display());
}
