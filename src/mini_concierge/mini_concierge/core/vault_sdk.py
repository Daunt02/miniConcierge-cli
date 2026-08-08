"""Vault SDK: Implements PII screening, vector cosine similarity checks, and .tubz archive package import/export."""
from __future__ import annotations
import os
import re
import math
import zipfile
from pathlib import Path
from typing import List, Dict, Any

class VaultSDK:
    """Provides SDK methods for secure vault data handling (Items 10 and 12)."""
    
    EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
    SSN_REGEX = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
    PHONE_REGEX = re.compile(r"\b\d{3}-\d{3}-\d{4}\b")

    @classmethod
    def sanitize_pii(cls, content: str) -> str:
        """Scan content and redact emails, SSNs, and phone numbers."""
        sanitized = cls.EMAIL_REGEX.sub("[REDACTED_EMAIL]", content)
        sanitized = cls.SSN_REGEX.sub("[REDACTED_SSN]", sanitized)
        sanitized = cls.PHONE_REGEX.sub("[REDACTED_PHONE]", sanitized)
        return sanitized

    @staticmethod
    def cosine_similarity(v1: List[float], v2: List[float]) -> float:
        """Compute the cosine similarity between two float vectors."""
        if len(v1) != len(v2) or not v1:
            return 0.0
        
        dot_product = sum(a * b for a, b in zip(v1, v2))
        magnitude_v1 = math.sqrt(sum(a * a for a in v1))
        magnitude_v2 = math.sqrt(sum(b * b for b in v2))
        
        if magnitude_v1 == 0.0 or magnitude_v2 == 0.0:
            return 0.0
            
        return dot_product / (magnitude_v1 * magnitude_v2)

    @staticmethod
    def package_tubz(source_dir: str, dest_zip_path: str) -> str:
        """Compress directory into a .tubz archive package (Item 10)."""
        if not os.path.exists(source_dir):
            raise FileNotFoundError(f"Source directory {source_dir} not found.")
            
        with zipfile.ZipFile(dest_zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for root, _, files in os.walk(source_dir):
                for file in files:
                    file_path = os.path.join(root, file)
                    arcname = os.path.relpath(file_path, source_dir)
                    zipf.write(file_path, arcname)
        return dest_zip_path

    @staticmethod
    def extract_tubz(tubz_path: str, extract_to_dir: str) -> None:
        """Extract a .tubz archive package to the target directory (Item 10)."""
        if not os.path.exists(tubz_path):
            raise FileNotFoundError(f"Archive package {tubz_path} not found.")
            
        os.makedirs(extract_to_dir, exist_ok=True)
        destination = Path(extract_to_dir).resolve()
        with zipfile.ZipFile(tubz_path, 'r') as zipf:
            for member in zipf.infolist():
                target = (destination / member.filename).resolve()
                if destination != target and destination not in target.parents:
                    raise ValueError(f"Unsafe archive member path: {member.filename}")
            zipf.extractall(destination)
