"""
WebAllowed Adapters - Provides search, fetch, and extraction services for WebAllowed capabilities.
"""
from __future__ import annotations

import os
import re
import json
import hashlib
import urllib.request
import urllib.parse
import urllib.error
from pathlib import Path
from html.parser import HTMLParser
from typing import Dict, List, Any, Optional

class SimpleHTMLStripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.reset()
        self.fed: List[str] = []
        self.in_ignored_tag = False
        self.ignored_tags = {"script", "style", "head", "meta", "link"}

    def handle_starttag(self, tag: str, attrs: List[tuple[str, Optional[str]]]) -> None:
        if tag in self.ignored_tags:
            self.in_ignored_tag = True

    def handle_endtag(self, tag: str) -> None:
        if tag in self.ignored_tags:
            self.in_ignored_tag = False

    def handle_data(self, data: str) -> None:
        if not self.in_ignored_tag:
            self.fed.append(data)

    def get_data(self) -> str:
        return "".join(self.fed)


class ProviderUnavailableError(RuntimeError):
    """Raised when a web adapter has no configured provider and therefore
    cannot serve real results. Per project policy, a provider-less adapter
    reports UNAVAILABLE instead of returning fabricated SUCCESS data."""


class WebSearchAdapter:
    """Handles querying search APIs (Brave Search / SerpAPI).

    MUSE-COMPLETION-001: the previous "fallback to stub" behavior returned
    fabricated "high-fidelity" results (pointing at example.com) that were
    indistinguishable from real search results, and callers marked the run
    as verified. A provider-less search adapter now raises
    ``ProviderUnavailableError`` (UNAVAILABLE) instead of fabricating
    results (SUCCESS).
    """

    @staticmethod
    def search(query: str) -> List[Dict[str, Any]]:
        # Check for Brave Search API Key
        brave_key = os.environ.get("BRAVE_SEARCH_API_KEY")
        if not brave_key:
            raise ProviderUnavailableError(
                "web:search UNAVAILABLE: no search provider configured. "
                "Set the BRAVE_SEARCH_API_KEY environment variable to enable real search."
            )
        try:
            url = f"https://api.search.brave.com/res/v1/web/search?q={urllib.parse.quote(query)}"
            req = urllib.request.Request(url, headers={"Accept": "application/json", "X-Subscription-Token": brave_key})
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
                results = []
                for item in data.get("web", {}).get("results", []):
                    results.append({
                        "title": item.get("title"),
                        "url": item.get("url"),
                        "snippet": item.get("description")
                    })
                return results
        except Exception as exc:
            # An API failure is also UNAVAILABLE: falling back to fabricated
            # results here is exactly what produced false-success runs.
            raise ProviderUnavailableError(
                f"web:search UNAVAILABLE: search provider call failed: {exc}"
            ) from exc


class WebFetchAdapter:
    """Fetches raw web page content and returns it along with response details."""
    
    @staticmethod
    def fetch(url: str, timeout: int = 10) -> Dict[str, Any]:
        if not (url.startswith("http://") or url.startswith("https://")):
            raise ValueError("Invalid URL scheme. Only http:// or https:// is allowed.")

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) miniConcierge/2.35"
        }
        req = urllib.request.Request(url, headers=headers)
        
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                status_code = response.getcode()
                raw_bytes = response.read()
                content = raw_bytes.decode("utf-8", errors="replace")
                return {
                    "status_code": status_code,
                    "content": content,
                    "bytes_received": len(raw_bytes),
                    "url": response.geturl()
                }
        except urllib.error.HTTPError as e:
            # An HTTP error response IS a response: surface it with its status.
            return {
                "status_code": e.code,
                "content": str(e),
                "bytes_received": 0,
                "url": url,
                "error": str(e)
            }
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            # Transport failure (DNS, refused, timeout, network down) is not
            # content: raise so callers can distinguish failure from a page.
            raise ConnectionError(f"WebFetchAdapter transport failure for {url}: {e}") from e


class WebExtractAdapter:
    """Extracts structured and cleaned text or data from fetched content."""
    
    @staticmethod
    def extract(content: str, query: str = "text") -> Dict[str, Any]:
        # Simple HTML stripping to obtain text content
        stripper = SimpleHTMLStripper()
        try:
            stripper.feed(content)
            text = stripper.get_data()
        except Exception:
            text = content
            
        # Clean text
        lines = (line.strip() for line in text.splitlines())
        chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
        clean_text = "\n".join(chunk for chunk in chunks if chunk)
        
        # PII dynamic redaction policy (scans and redacts emails and phone numbers)
        email_regex = re.compile(r"[\w\.-]+@[\w\.-]+\.\w+")
        phone_regex = re.compile(r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b")
        
        redacted_text = email_regex.sub("[REDACTED_EMAIL]", clean_text)
        redacted_text = phone_regex.sub("[REDACTED_PHONE]", redacted_text)
        
        return {
            "extracted_text": redacted_text,
            "query": query,
            "pii_redacted": redacted_text != clean_text
        }


class WebSnapshotManager:
    """Manages deterministic snapshots of web content for $\Delta$Determinism (UM-2.36)."""
    
    def __init__(self, snapshot_dir: str | Path = ".system_generated/snapshots/web"):
        self.snapshot_dir = Path(snapshot_dir)
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)

    def save_snapshot(self, url: str, content: str) -> str:
        """Saves content to a deterministic file and returns the snapshot hash."""
        url_hash = hashlib.sha256(url.encode('utf-8')).hexdigest()
        snapshot_path = self.snapshot_dir / f"{url_hash}.snap"
        
        # Canonicalize content
        raw_bytes = content.encode('utf-8')
        content_hash = hashlib.sha256(raw_bytes).hexdigest()
        
        snapshot_path.write_bytes(raw_bytes)
        return content_hash

    def get_snapshot(self, snapshot_hash: str) -> str | None:
        """Retrieves content based on hash (scans directory)."""
        for snap_file in self.snapshot_dir.glob("*.snap"):
            if hashlib.sha256(snap_file.read_bytes()).hexdigest() == snapshot_hash:
                return snap_file.read_text(encoding='utf-8')
        return None

