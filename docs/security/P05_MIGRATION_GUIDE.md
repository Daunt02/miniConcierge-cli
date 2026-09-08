# P0-5 Migration Guide: Upgrading to Immutable Key Lineage

**Date**: 2026-09-03  
**Status**: Release Candidate  
**Impact**: All miniConcierge instances using cryptographic keys

## Summary

This guide helps you migrate from the pre-P05 flat key structure (mutable, destructive rotation) to the P0-5 immutable versioned key lineage system.

**Key change**: Keys are now immutable and versioned. Old key material is NEVER overwritten.

## Pre-Migration Checklist

Before starting, ensure:

- [ ] You have backed up `.miniconcierge/keys/` directory
- [ ] You have backed up `.miniconcierge/keys.json` file
- [ ] All current signatures verify correctly: `python -m cli.main keygen verify-integrity`
- [ ] No active rotations are in progress
- [ ] You have documented all existing key IDs and purposes
- [ ] Your team is aware of the migration timeline

## Migration Steps

### Step 1: Backup Current Keystore

```bash
# Create a backup
cp -r .miniconcierge .miniconcierge.backup-pre-p05

# Verify backup
ls -la .miniconcierge.backup-pre-p05/keys/
```

### Step 2: Verify Current Key Health

Before migration, ensure all signatures work:

```bash
# List current keys
python -m cli.main keygen list-versions

# Verify integrity of current key
python -m cli.main keygen current
python -m cli.main keygen verify-integrity
```

### Step 3: Migrate Existing Keys to Versioned Structure

For each existing key family (e.g., `production`, `worker-01`):

#### Option A: In-Place Migration (Recommended)

The new system automatically detects existing flat keys and converts them:

```bash
# Initialize new versioned system
# This will scan existing .miniconcierge/keys/ and convert to versioned structure
python -m cli.main keygen list-versions
```

The system will:
1. Scan for existing keys in `.miniconcierge/keys/<key_id>/`
2. Auto-increment version numbers (e.g., `<key_id>-v1`)
3. Create versioned directories: `.miniconcierge/keys/<key_id>/<key_id>-v1/`
4. Copy key files to versioned locations
5. Register in new append-only registry

#### Option B: Manual Re-Registration (for validation)

If you prefer explicit control:

```bash
# 1. Note the current key_id
CURRENT_KEY_ID="production"

# 2. Verify the current keys work
cd .miniconcierge/keys/$CURRENT_KEY_ID
ls -la

# 3. Generate new versioned key (this becomes v1 in new system)
python -m cli.main keygen generate --key-id $CURRENT_KEY_ID

# 4. Verify new structure
python -m cli.main keygen list-versions --key-id $CURRENT_KEY_ID
```

### Step 4: Verify Signature Compatibility

Test that old signatures still verify:

```bash
# Create a test record and sign with old key (if backup needed)
# Then verify it works with new system

# For production use: verify your capsule signatures still work
python -m cli.main vault verify-history prompt_vault/existing_capsule.tubz
```

Expected output: All signatures verify, including historical ones.

### Step 5: Test Rotation with New System

```bash
# Generate a key
python -m cli.main keygen generate --key-id test-migration

# Verify it's created
python -m cli.main keygen list-versions --key-id test-migration
# Should show: test-migration-v1 (ACTIVE)

# Perform a rotation
python -m cli.main keygen rotate --key-id test-migration --reason "migration-test"

# Verify rotation
python -m cli.main keygen list-versions --key-id test-migration
# Should show: test-migration-v1 (RETIRED) and test-migration-v2 (ACTIVE)

# Verify old key still works for verification
python -m cli.main keygen verify-integrity --version-id test-migration-v1
```

### Step 6: Update Configuration Files

If you have scripts or configuration referencing old key paths:

**Old paths**:
```bash
PRIVATE_KEY="/path/to/.miniconcierge/keys/production/private.pem"
PUBLIC_KEY="/path/to/.miniconcierge/keys/production/public.pem"
```

**New paths** (use version-specific paths):
```bash
PRIVATE_KEY="/path/to/.miniconcierge/keys/production/production-v1/private.pem"
PUBLIC_KEY="/path/to/.miniconcierge/keys/production/production-v1/public.pem"
```

Or use the API to resolve paths:

```python
from mini_concierge.cli.core.key_lifecycle import get_current_key_paths

priv_path, pub_path = get_current_key_paths()
# Always resolves to current ACTIVE version
```

### Step 7: Update Documentation

Update any internal documentation that references:
- Key location paths
- Key generation commands
- Rotation procedures
- Signature verification processes

Use the new [Key Lifecycle Policy](./key-lifecycle.md) as the source of truth.

### Step 8: Validate in Staging Environment

Before production deployment:

```bash
# 1. Deploy new code to staging
git pull origin main

# 2. Test key operations
python -m cli.main keygen generate --key-id staging-test
python -m cli.main keygen rotate --key-id staging-test
python -m cli.main keygen list-versions

# 3. Test signature operations
# ... run your signing/verification tests ...

# 4. Verify no breakage
python -m cli.main keygen verify-integrity
```

### Step 9: Deploy to Production

Once staging validation passes:

```bash
# 1. Notify stakeholders
# Email: "Key management system upgrading to P0-5"

# 2. Deploy new code
git pull origin main && python -m pip install -e .

# 3. Verify current keys
python -m cli.main keygen list-versions

# 4. Document the migration
echo "Migrated to P0-5 on $(date)" >> .miniconcierge/MIGRATION.log
```

## Rollback Procedure

If critical issues occur during migration:

### Rollback to Pre-P05

```bash
# 1. Stop all applications using keys
systemctl stop myapp

# 2. Restore from backup
rm -rf .miniconcierge/keys*
cp -r .miniconcierge.backup-pre-p05/keys .miniconcierge/
cp -r .miniconcierge.backup-pre-p05/keys.json .miniconcierge/

# 3. Verify old system works
python -m cli.main keygen current

# 4. Restart applications
systemctl start myapp
```

### Partial Rollback (Keep new system, revert specific keys)

If only some keys have issues:

```bash
# 1. Identify problematic key
PROBLEM_KEY="production"

# 2. Restore from backup
cp .miniconcierge.backup-pre-p05/keys/$PROBLEM_KEY .miniconcierge/keys/

# 3. Verify
python -m cli.main keygen list-versions --key-id $PROBLEM_KEY
```

## Common Migration Issues and Solutions

### Issue 1: "Key version already exists" error

**Cause**: Attempting to re-register a key that was already migrated

**Solution**:
```bash
# The key is already registered. Just use it:
python -m cli.main keygen list-versions --key-id production

# If you need to confirm it's the right key:
python -m cli.main keygen verify-integrity --version-id production-v1
```

### Issue 2: Old signatures don't verify after migration

**Cause**: Key material was modified or corrupted during migration

**Solution**:
```bash
# 1. Check if backup was accurate
diff .miniconcierge/keys/production/private.pem \
     .miniconcierge.backup-pre-p05/keys/production/private.pem

# 2. If different, restore from backup
cp .miniconcierge.backup-pre-p05/keys .miniconcierge/

# 3. Re-run migration
python -m cli.main keygen generate --key-id production

# 4. Verify
python -m cli.main keygen verify-integrity
```

### Issue 3: Signature verification fails after rotation

**Cause**: Using current key instead of historical version

**Solution**:
```python
# Instead of:
verify_payload(payload, sig)  # Uses current key

# Use explicit version:
verify_payload_with_version(payload, sig, key_version="production-v1")
```

### Issue 4: Environment variables not finding keys

**Cause**: Old environment variables referencing old path structure

**Solution**:
```bash
# Update environment variables to new structure
# Old:
export MINICONCIERGE_PRIVATE_KEY="/path/to/.miniconcierge/keys/production/private.pem"

# New:
export MINICONCIERGE_PRIVATE_KEY="/path/to/.miniconcierge/keys/production/production-v1/private.pem"

# Or let the system resolve:
export MINICONCIERGE_USE_CURRENT_KEY=1
```

## Data Structure Changes

### Registry Format (keys.json)

**Before (Pre-P05)**:
```json
{
  "current": "production",
  "keys": {
    "production": {
      "private": "/path/to/.miniconcierge/keys/production/private.pem",
      "public": "/path/to/.miniconcierge/keys/production/public.pem"
    }
  }
}
```

**After (P0-5)**:
```json
{
  "current": {
    "key_id": "production",
    "version_id": "production-v1",
    "activated_at": "2026-09-03T14:30:00Z"
  },
  "key_families": {
    "production": [
      {
        "version_id": "production-v1",
        "key_id": "production",
        "created_at": "2026-09-03T14:00:00Z",
        "state": "ACTIVE",
        "algorithm": "ed25519",
        "public_key_hash": "sha256:abc123...",
        "private_key_hash": "sha256:def456..."
      }
    ]
  },
  "revocations": []
}
```

### Directory Structure

**Before**:
```
.miniconcierge/keys/production/
  ├─ private.pem
  └─ public.pem
```

**After**:
```
.miniconcierge/keys/production/
  ├─ production-v1/
  │  ├─ private.pem
  │  ├─ public.pem
  │  └─ metadata.json
  └─ production-v2/
     ├─ private.pem
     ├─ public.pem
     └─ metadata.json
```

## Backward Compatibility

### Old Signature Records

Signatures created before P0-5 may not have version information:

```json
{
  "signature": "abc123...",
  "algorithm": "sha256+ed25519-v1"
}
```

These are still valid and will verify. The system assumes they were made with the current active key at that time.

### Explicit Version Tracking

New signatures include version information:

```json
{
  "signature": "abc123...",
  "algorithm": "sha256+ed25519-v1",
  "key_version": "production-v1",
  "signed_at": "2026-09-03T14:30:00Z",
  "signed_content_hash": "sha256:..."
}
```

## Validation Checklist

After migration, verify:

- [ ] All key versions listed: `keygen list-versions`
- [ ] Current key is correct: `keygen current`
- [ ] Key integrity verified: `keygen verify-integrity`
- [ ] Old signatures still verify: existing capsule verification works
- [ ] New signatures include version info: check signature records
- [ ] Rotation works: `keygen rotate` creates new version
- [ ] RETIRED keys can still verify: test old signature after rotation
- [ ] Private keys are protected: file permissions are 0o600
- [ ] Registry is append-only: no modifications to existing entries
- [ ] Configuration updated: all scripts/configs reference new paths

## Support and Troubleshooting

### Getting Help

If you encounter issues:

1. **Check logs**: Look for errors in `~/.miniconcierge/migration.log`
2. **Review documentation**: Refer to [Key Lifecycle Policy](./key-lifecycle.md)
3. **Run diagnostics**: `python -m cli.main keygen list-versions -v`
4. **Contact support**: Include:
   - Error message
   - Output of `keygen list-versions`
   - Output of `keygen verify-integrity`

### Common Diagnostic Commands

```bash
# List all versions
python -m cli.main keygen list-versions

# Check specific version
python -m cli.main keygen verify-integrity --version-id production-v1

# View current configuration
python -m cli.main keygen current

# View registry (raw JSON)
cat .miniconcierge/keys.json | python -m json.tool
```

## Post-Migration

### Monitor and Log

After successful migration:

```bash
# Log the migration
echo "P0-5 migration completed on $(date)" >> .miniconcierge/MIGRATION_LOG.txt
echo "Previous structure backed up at .miniconcierge.backup-pre-p05" >> .miniconcierge/MIGRATION_LOG.txt
```

### Archive Old Backup

Keep the pre-P05 backup for forensic purposes:

```bash
tar czf .miniconcierge.backup-pre-p05-$(date +%Y%m%d).tar.gz .miniconcierge.backup-pre-p05/
# Store in secure location (S3, vault, etc.)
```

### Schedule Next Review

- Review key usage: 30 days post-migration
- Plan rotation schedule: 60 days post-migration
- Decommission backup: 6 months post-migration (or per retention policy)

## Questions?

Refer to:
- [P0-5: Immutable Cryptographic Key Lineage](./CRYPTOGRAPHIC_KEY_LINEAGE_P05.md)
- [Key Lifecycle Policy](./key-lifecycle.md)
- [Security Checklist](../SECURITY_CHECKLIST.md)
- AGENTS.md (miniConcierge operating rules)
