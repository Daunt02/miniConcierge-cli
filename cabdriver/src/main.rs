use clap::{Parser, Subcommand};
use std::process;

mod capsule;
mod commands;
mod crypto;
mod diff;
mod executor;
mod manifest;
mod policy;
mod receipt;

#[derive(Parser, Debug)]
#[command(
    name = "cabdriver",
    version = "0.1.0",
    about = "miniConcierge execution engine and deterministic seal CLI"
)]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand, Debug)]
enum Commands {
    /// Validate manifest schema, version, acyclicity, and size limits
    Lint {
        /// Path to the AlpOmega manifest JSON file
        #[arg(required = true)]
        manifest: String,
    },
    /// Run execution nodes in topological order and produce signed receipt
    Run {
        /// Path to the AlpOmega manifest JSON file
        #[arg(short, long, required = true)]
        manifest: String,
        /// Output path for the signed receipt
        #[arg(short, long, default_value = "receipt.json")]
        output: String,
        /// Path to the ECDSA-P256 signing private key
        #[arg(short, long, default_value = "signing.key")]
        key: String,
        /// X-Correlation-Id header correlation token override
        #[arg(long)]
        correlation_id: Option<String>,
    },
    /// Seal manifest and signed receipt into a tamper-evident capsule
    Seal {
        /// Path to the AlpOmega manifest JSON file
        #[arg(short, long, required = true)]
        manifest: String,
        /// Path to the signed receipt JSON file
        #[arg(short, long, required = true)]
        receipt: String,
        /// Output path for the sealed capsule
        #[arg(short, long, default_value = "capsule.json")]
        output: String,
        /// Path to the ECDSA-P256 public key for verification and fingerprint extraction
        #[arg(short, long, default_value = "signing.pub")]
        pubkey: String,
    },
    /// Replay execution trace within a sealed capsule and check for drift
    Replay {
        /// Path to the sealed capsule JSON file
        #[arg(short, long, required = true)]
        capsule: String,
        /// Path to the ECDSA-P256 public key for verification
        #[arg(short, long, default_value = "signing.pub")]
        pubkey: String,
    },
    /// Diff two sealed capsules structurally field by field
    Diff {
        /// Path to first sealed capsule
        #[arg(required = true)]
        capsule_a: String,
        /// Path to second sealed capsule
        #[arg(required = true)]
        capsule_b: String,
    },
    /// Inspect or print version-controlled C0-C4 gate policies and sandbox configs
    Policy {
        /// Path to policy configuration file
        #[arg(short, long, default_value = "policy.toml")]
        policy_file: String,
    },
    /// Generate a fresh ECDSA-P256 keypair for receipt signing
    Keygen {
        /// Output path for private key file
        #[arg(short, long, default_value = "signing.key")]
        private: String,
        /// Output path for public key file
        #[arg(short, long, default_value = "signing.pub")]
        public: String,
        /// Optional path to policy.toml to update with the new fingerprint
        #[arg(long, default_value = "policy.toml")]
        update_policy: Option<String>,
    },
}

fn main() {
    let cli = Cli::parse();

    let result = match cli.command {
        Commands::Lint { manifest } => commands::lint::execute(&manifest),
        Commands::Run {
            manifest,
            output,
            key,
            correlation_id,
        } => commands::run::execute(&manifest, &output, &key, correlation_id),
        Commands::Seal {
            manifest,
            receipt,
            output,
            pubkey,
        } => commands::seal::execute(&manifest, &receipt, &output, &pubkey),
        Commands::Replay { capsule, pubkey } => commands::replay::execute(&capsule, &pubkey),
        Commands::Diff {
            capsule_a,
            capsule_b,
        } => commands::diff::execute(&capsule_a, &capsule_b),
        Commands::Policy { policy_file } => commands::policy::execute(&policy_file),
        Commands::Keygen {
            private,
            public,
            update_policy,
        } => commands::keygen::execute(&private, &public, update_policy),
    };

    if let Err(err) = result {
        eprintln!("Error: {}", err);
        process::exit(1);
    }
}
