# Hardening Checklist

Operations-grade production recommendations for running miniConcierge safely.

## Keys and secrets

- Never check `.miniconcierge/keys/` or `keys.json` changes into version control.
- Add `.miniconcierge/` to `.gitignore`.
- Use environment variables or OS secret stores in production.
- Store backup of key material in an air-gapped location before rotation.

## Execution boundaries

- Treat HVM sandbox as boundary enforcement only; limit CPU and memory via OS-level container controls if available.
- Validate TUBz manifests before extraction.
- Verify `pack verify`, `vault validate`, and `civ verify` before production deployment.

## Logging and observability

- Send structured JSON logs to central logging if available.
- Record every `ledger log`, `civ audit-export`, and `worker audit-log` run.
- Verify that `matrix diagnostics` runs at least daily.

## Windows-specific recommendations

- Use NTFS permissions to limit access to `.miniconcierge` folder.
- Install the Python venv outside repository roots when possible.
- Avoid enabling `--no-color` in production to retain rich visual signals in human review.

## Backup policy

- Copy `.system_generated/ledgers/*.json` to backup storage daily.
- Archive sealed `.tubz` capsules with `pack publish-all` or `system build-pipeline --minibuild-all`.
- Version retained capsules using semantic tags via `tag` or git tags.

## Incident response

If drift, tamper, or unexpected replay output is detected:
1. Pause production execution immediately.
2. Keep original artifacts untouched; never delete `.system_generated/ledgers/*.json`.
3. Run `ledger log` and `matrix diagnostics`.
4. Rebuild the compromised component from source and reseal with `pack publish`.
5. Record the incident with `civ audit-export` and rotate affected keys with `vault sign-capsule` using a new key id.
