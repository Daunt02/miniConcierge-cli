"""ScrapeAdapter handles network fetches within Sentinel boundaries."""
from __future__ import annotations

import urllib.request
import urllib.error
from typing import Dict, Any

from mini_concierge.mini_concierge.core.sentinel import SentinelC3, SentinelPolicyException
from mini_concierge.mini_concierge.core.sealer import VaultSealer

class ScrapeAdapter:
    """Executes scraping tasks governed by C3 and sealed by C4."""
    
    def __init__(self, sentinel: SentinelC3, sealer: VaultSealer):
        self.sentinel = sentinel
        self.sealer = sealer

    def execute_fetch(self, step_id: str, url: str) -> Dict[str, Any]:
        """Runs the scrape step, adhering to C3 Sentinel checks."""
        # Check C3 limit
        self.sentinel.request_permission(step_id, "scrape:fetch", url)
        
        try:
            # Simulated timeout and limits enforced by Python's urllib
            req = urllib.request.Request(
                url, 
                headers={'User-Agent': 'miniConcierge/2.35 (ScrapeAllowed; +https://example.com/bot)'}
            )
            with urllib.request.urlopen(req, timeout=10.0) as response:
                status_code = response.getcode()
                content = response.read()
                
            bytes_received = len(content)
            
            # C4 Seal Evidence
            artifact_id = f"SRC-SCRP-{step_id}"
            manifest = self.sealer.seal_evidence(artifact_id, f"Scrape DOM for {url}", content)
            
            # Report C3 Success
            self.sentinel.report_success(step_id, "scrape:fetch", url, status_code, bytes_received, manifest['checksum'])
            
            return {"status": "SUCCESS", "manifest": manifest, "bytes_received": bytes_received}
            
        except urllib.error.URLError as e:
            # Handle standard errors by logging them to sentinel if needed
            self.sentinel._log_receipt(step_id, "scrape:fetch", url, "FAILED", 0, 0, "None", reason=str(e.reason))
            return {"status": "FAILED", "error": str(e.reason)}
        except SentinelPolicyException as e:
            # Handled internally or re-raised to caller
            raise e
