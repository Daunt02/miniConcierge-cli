"""
TPM 2.0 Wrapper with Software Cryptographic Fallback (v3.0).

Truthfulness note (MUSE-COMPLETION-001): TPM *detection* is real (the
tpm2_pytss library is probed and an ESYS context is attempted), but
hardware-backed key generation and hardware-backed DEK sealing are NOT
implemented in the recovered contract. Even with an active TPM context,
keypairs are generated as software Ed25519 and ``seal_dek`` raises
``NotImplementedError``. The software backend seals DEKs with a
passphrase-derived key (PBKDF2-HMAC-SHA256, ``SW_SEALED_V2:`` blobs).
``backend_report`` exposes exactly which backend served each operation;
nothing here claims hardware protection it does not provide.
"""

import os
import logging
from typing import Tuple, Optional
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

logger = logging.getLogger("miniConcierge.tpm")

# Try to import tpm2_pytss, but expect fallback in environments without TPM hardware/drivers
try:
    import tpm2_pytss
    from tpm2_pytss import ESYS_CONTEXT, TPM2B_PUBLIC, TPM2B_SENSITIVE
    HAS_TPM = True
except ImportError:
    HAS_TPM = False

_SEAL_V2_MAGIC = b"SW_SEALED_V2:"
_SEAL_V1_MAGIC = b"SW_SEALED:"
_PBKDF2_ITERATIONS = 200_000


def _derive_kek(passphrase: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=_PBKDF2_ITERATIONS,
    )
    return kdf.derive(passphrase.encode("utf-8"))

class TPMWrapper:
    """
    Manages cryptographic operations utilizing TPM 2.0 or software fallback.
    """

    def __init__(self, use_tpm: bool = True):
        self.tpm_requested = bool(use_tpm)
        self.tpm_library_present = HAS_TPM
        self.tpm_ctx_active = False
        self._tpm_ctx = None

        if self.tpm_requested and self.tpm_library_present:
            try:
                # Attempt to initialize ESYS context
                self._tpm_ctx = ESYS_CONTEXT()
                self.tpm_ctx_active = True
                logger.info("TPM 2.0 context successfully initialized.")
            except Exception as e:
                logger.warning(f"Failed to initialize TPM context: {e}. Falling back to software cryptography.")

        # Hardware-backed key generation is NOT implemented in the recovered
        # contract: even with an active TPM context, keypairs are generated
        # in software. This attribute keeps the degradation observable
        # instead of silent.
        self.keygen_backend = "software"

    @property
    def backend_report(self) -> dict:
        """Observable report of which backends actually served requests.

        ``seal_backend`` never claims ``"tpm"``: TPM-backed sealing raises
        NotImplementedError (see seal_dek), so reporting "tpm" would be a
        false readiness claim. When a TPM context is active, sealing is
        UNAVAILABLE, not hardware-backed.
        """
        if self.tpm_ctx_active:
            seal_backend = "UNAVAILABLE (tpm sealing not implemented in recovered contract)"
        else:
            seal_backend = "software-passphrase"
        return {
            "tpm_requested": self.tpm_requested,
            "tpm_library_present": self.tpm_library_present,
            "tpm_ctx_active": self.tpm_ctx_active,
            "keygen_backend": self.keygen_backend,
            "seal_backend": seal_backend,
        }

    def generate_keypair(self) -> Tuple[bytes, bytes]:
        """
        Generates a keypair. Returns (private_key_bytes, public_key_bytes).

        Truthfulness note: hardware-backed generation is not implemented in
        the recovered contract, so this ALWAYS uses software Ed25519 --
        even when a TPM context is active. ``keygen_backend`` reports
        ``"software"`` so callers never mistake this for a hardware key.
        """
        if self.tpm_ctx_active:
            logger.warning(
                "TPM context is active but hardware key generation is not "
                "implemented in the recovered contract; generating a "
                "software Ed25519 keypair instead."
            )

        # Software fallback: Ed25519 keypair
        private_key = ed25519.Ed25519PrivateKey.generate()
        public_key = private_key.public_key()

        priv_bytes = private_key.private_bytes_raw()
        pub_bytes = public_key.public_bytes_raw()

        return priv_bytes, pub_bytes

    def sign(self, private_key_bytes: bytes, data: bytes) -> bytes:
        """
        Signs data using the private key.
        """
        # Software execution
        try:
            private_key = ed25519.Ed25519PrivateKey.from_private_bytes(private_key_bytes)
            return private_key.sign(data)
        except Exception as e:
            logger.error(f"Signing operation failed: {e}")
            raise

    def verify(self, public_key_bytes: bytes, signature: bytes, data: bytes) -> bool:
        """
        Verifies signature against public key and data.
        """
        try:
            public_key = ed25519.Ed25519PublicKey.from_public_bytes(public_key_bytes)
            public_key.verify(signature, data)
            return True
        except Exception:
            return False

    def seal_dek(self, dek: bytes, passphrase: Optional[str] = None) -> bytes:
        """
        Seals a Data Encryption Key (DEK).

        Software backend: the DEK is encrypted with a key-encrypting key
        derived via PBKDF2-HMAC-SHA256 from ``passphrase`` (or the
        ``MINICONCIERE_VAULT_PASSWORD`` environment variable). The blob
        format is ``SW_SEALED_V2:`` + salt(16) + nonce(12) + ciphertext.

        Fail-closed: if no TPM context is active and no passphrase is
        available, this RAISES instead of producing a fake seal. A seal
        whose wrapping key ships inside the blob is not a seal.
        """
        if self.tpm_ctx_active:
            raise NotImplementedError(
                "TPM-backed sealing is not implemented in the recovered contract."
            )
        pw = passphrase or os.environ.get("MINICONCIERE_VAULT_PASSWORD")
        if not pw:
            raise RuntimeError(
                "Cannot seal DEK: no TPM context is active and no passphrase "
                "was provided (set MINICONCIERE_VAULT_PASSWORD). Refusing to "
                "produce an unprotected seal."
            )
        salt = os.urandom(16)
        kek = _derive_kek(pw, salt)
        aesgcm = AESGCM(kek)
        nonce = os.urandom(12)
        encrypted = aesgcm.encrypt(nonce, dek, None)
        return _SEAL_V2_MAGIC + salt + nonce + encrypted

    def unseal_dek(self, sealed_dek: bytes, passphrase: Optional[str] = None) -> bytes:
        """
        Unseals a Data Encryption Key (DEK).

        Legacy ``SW_SEALED:`` (v1) blobs are REJECTED: they stored the
        wrapping key inside the blob, so they were never real seals.
        Re-seal the DEK with a passphrase to migrate.
        """
        if sealed_dek.startswith(_SEAL_V1_MAGIC) and not sealed_dek.startswith(_SEAL_V2_MAGIC):
            raise ValueError(
                "Legacy SW_SEALED v1 blobs are not real seals (the wrapping key "
                "was stored inside the blob). Re-seal with a passphrase."
            )
        if not sealed_dek.startswith(_SEAL_V2_MAGIC):
            raise ValueError("Invalid sealed DEK format or missing TPM hardware module during unseal.")
        payload = sealed_dek[len(_SEAL_V2_MAGIC):]
        salt, nonce, encrypted = payload[:16], payload[16:28], payload[28:]
        pw = passphrase or os.environ.get("MINICONCIERE_VAULT_PASSWORD")
        if not pw:
            raise RuntimeError(
                "Cannot unseal DEK: no passphrase provided "
                "(set MINICONCIERE_VAULT_PASSWORD)."
            )
        kek = _derive_kek(pw, salt)
        aesgcm = AESGCM(kek)
        return aesgcm.decrypt(nonce, encrypted, None)

_GLOBAL_TPM_WRAPPER: Optional[TPMWrapper] = None

def get_tpm_wrapper() -> TPMWrapper:
    global _GLOBAL_TPM_WRAPPER
    if _GLOBAL_TPM_WRAPPER is None:
        _GLOBAL_TPM_WRAPPER = TPMWrapper()
    return _GLOBAL_TPM_WRAPPER
