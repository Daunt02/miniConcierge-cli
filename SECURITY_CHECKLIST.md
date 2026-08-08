# Security Hardening Checklist

**Owner:** Benjamin Clark  
**Status:** Active  

This checklist defines mandatory security controls and review gates for all components across the miniConcierge platform.

---

## 1. Data Privacy & Telemetry
- [ ] Ensure telemetry collects zero personally identifiable information (PII).
- [ ] Validate anonymization flags and user consent requirements on telemetry event structures.
- [ ] Enforce schema validation (`telemetry_schema.json`) on all outgoing telemetry events.

## 2. Authentication & Vault Controls
- [ ] Confirm secret keys and credentials are saved using safe system keyring / vault mechanisms.
- [ ] Ensure local TOML configuration files do not expose plaintext sensitive secrets.
- [ ] Audit permission levels on local cache and configuration folders (`~/.miniBuild/cache`, `~/.miniTest/snapshots`, `~/.miniHDC`).

## 3. Dependency & Binary Hardening
- [ ] Perform platform and architecture validation on binary cache entries (`minibuild/cache.py`) to prevent cross-platform binary injection.
- [ ] Pin model version hashes (`model_sha`) in `miniSLM/config.toml` to guard against model tampered artifacts.
- [ ] Scan third-party Python dependencies for known vulnerability CVEs.

## 4. Execution & Input Validation
- [ ] Sanitize command arguments passed through Typer subcommands.
- [ ] Enforce exception boundaries on daemon loops (`telemetry/daemon.py`, `hdc/scheduler.py`) to prevent crash-loops.
