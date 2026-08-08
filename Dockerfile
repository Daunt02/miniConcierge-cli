# ─────────────────────────────────────────────────────────────────────────────
# miniConcierge — Deterministic Build Container
# Base: rust:1.78 (pinned — NEVER use `latest`)
# Provides: cabdriver release binary
# ─────────────────────────────────────────────────────────────────────────────
FROM rust:1.78

# Install OpenSSL development libraries required by the p256 / cryptography crate.
# Using --no-install-recommends keeps the image lean.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       libssl-dev \
       pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Cache dependencies layer: copy manifest first, build deps, then copy source.
WORKDIR /cabdriver
COPY cabdriver/Cargo.toml cabdriver/Cargo.lock* ./

# Create a stub main so `cargo build` can cache dependencies without the full source.
RUN mkdir -p src && echo 'fn main(){}' > src/main.rs \
    && cargo build --release \
    && rm -rf src

# Copy full source and do the real release build.
COPY cabdriver/ .
RUN cargo build --release

# Default entrypoint for interactive use.
ENTRYPOINT ["target/release/cabdriver"]
CMD ["--help"]
