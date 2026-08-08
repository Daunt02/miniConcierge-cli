"""
CabDriver Contract Layer - Parses free-form portal name context into strict validated configurations.
"""
from __future__ import annotations

import re
import json
import hashlib
from typing import List, Dict, Any, Optional

class PortalConfig:
    def __init__(
        self,
        name: str,
        version: str,
        chat_only: bool,
        web_allowed: bool,
        tools_allowed: bool,
        scrape_allowed: bool,
        effect_ceiling: str,
        allowed_adapters: List[str]
    ):
        self.name = name
        self.version = version
        self.chat_only = chat_only
        self.web_allowed = web_allowed
        self.tools_allowed = tools_allowed
        self.scrape_allowed = scrape_allowed
        self.effect_ceiling = effect_ceiling  # READ, WRITE, TRANSACT
        self.allowed_adapters = allowed_adapters

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "chat_only": self.chat_only,
            "web_allowed": self.web_allowed,
            "tools_allowed": self.tools_allowed,
            "scrape_allowed": self.scrape_allowed,
            "effect_ceiling": self.effect_ceiling,
            "allowed_adapters": self.allowed_adapters
        }

    def get_config_hash(self) -> str:
        """Generates a stable, deterministic configuration hash."""
        serialized = json.dumps(self.to_dict(), sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


class PortalParser:
    # Expected format: "miniConcierge v2.35 ChatOnly + ToolsAllowed"
    PORTAL_REGEX = re.compile(
        r"^miniConcierge\s+v(?P<ver>\d+\.\d+)\s+(?P<flags>.+)$",
        re.IGNORECASE
    )

    @classmethod
    def parse(cls, portal_name: str) -> PortalConfig:
        """
        Parses a free-form canonical portal name and returns a validated PortalConfig.
        """
        match = cls.PORTAL_REGEX.match(portal_name.strip())
        if not match:
            # Fallback/Default configuration if naming pattern is mismatched
            return PortalConfig(
                name=portal_name,
                version="1.0",
                chat_only=True,
                web_allowed=False,
                tools_allowed=False,
                scrape_allowed=False,
                effect_ceiling="READ",
                allowed_adapters=[]
            )

        version = match.group("ver")
        flags_str = match.group("flags").lower()

        # Extract flags
        chat_only = "chatonly" in flags_str
        web_allowed = "weballowed" in flags_str
        tools_allowed = "toolsallowed" in flags_str
        scrape_allowed = "scrapeallowed" in flags_str

        # Determine effect ceilings & allowed adapters based on capabilities
        effect_ceiling = "READ"
        allowed_adapters = []

        if tools_allowed or scrape_allowed:
            effect_ceiling = "WRITE"
            if tools_allowed:
                allowed_adapters.append("agent_executor")
            if scrape_allowed:
                allowed_adapters.append("http_scraper")

        if "transact" in flags_str:
            effect_ceiling = "TRANSACT"
            allowed_adapters.append("ledger_blockchain")

        if web_allowed:
            if "http_scraper" not in allowed_adapters:
                allowed_adapters.append("http_scraper")
            allowed_adapters.append("browser_driver")
            allowed_adapters.append("web_search")
            allowed_adapters.append("web_fetch")
            allowed_adapters.append("web_extract")

        return PortalConfig(
            name=portal_name,
            version=version,
            chat_only=chat_only,
            web_allowed=web_allowed,
            tools_allowed=tools_allowed,
            scrape_allowed=scrape_allowed,
            effect_ceiling=effect_ceiling,
            allowed_adapters=sorted(allowed_adapters)
        )
