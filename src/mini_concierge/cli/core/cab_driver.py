"""
CabDriver Contract Layer - Parses free-form portal name context into strict validated configurations.
"""
from __future__ import annotations

import re
import json
import hashlib
from typing import List, Dict, Any, Optional
from rich.panel import Panel
from rich.markdown import Markdown
from mini_concierge.cli.core.hdc import ChronologicalLedger

class PortalConfig:
    """A portal's capability configuration.

    Declaration is not entitlement: ``requested_*`` fields record what the
    portal *name string* asked for; ``granted_*`` fields record what a
    governance authority actually granted. This build has no governance
    grant mechanism, so ``granted_effect_ceiling`` is always "READ" and
    ``granted_adapters`` is always empty. ``effect_ceiling`` /
    ``allowed_adapters`` expose the GRANTED values -- never the request --
    so downstream consumers cannot be elevated by a self-chosen name.
    """
    GRANT_AUTHORITY_BASIS = "none: no governance grant mechanism exists in this build"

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
        # Requested (declared) values parsed from the portal name -- NOT authority.
        self.requested_chat_only = chat_only
        self.requested_web_allowed = web_allowed
        self.requested_tools_allowed = tools_allowed
        self.requested_scrape_allowed = scrape_allowed
        self.requested_effect_ceiling = effect_ceiling
        self.requested_adapters = list(allowed_adapters)
        # Granted (effective) values. No grant authority exists in this
        # build, so requests are never elevated to grants.
        self.granted_effect_ceiling = "READ"
        self.granted_adapters: List[str] = []
        self.authority_basis = self.GRANT_AUTHORITY_BASIS
        self.request_elevated = (
            effect_ceiling != "READ" or bool(allowed_adapters)
        )

    # Backward-compatible accessors expose GRANTED authority only.
    @property
    def effect_ceiling(self) -> str:
        return self.granted_effect_ceiling

    @property
    def allowed_adapters(self) -> List[str]:
        return list(self.granted_adapters)

    @property
    def chat_only(self) -> bool:
        return True

    @property
    def web_allowed(self) -> bool:
        return False

    @property
    def tools_allowed(self) -> bool:
        return False

    @property
    def scrape_allowed(self) -> bool:
        return False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "requested": {
                "chat_only": self.requested_chat_only,
                "web_allowed": self.requested_web_allowed,
                "tools_allowed": self.requested_tools_allowed,
                "scrape_allowed": self.requested_scrape_allowed,
                "effect_ceiling": self.requested_effect_ceiling,
                "allowed_adapters": self.requested_adapters,
            },
            "granted": {
                "effect_ceiling": self.granted_effect_ceiling,
                "allowed_adapters": self.granted_adapters,
                "authority_basis": self.authority_basis,
            },
            "request_elevated": self.request_elevated,
            # Legacy flat keys: GRANTED values only (never the request).
            "chat_only": self.chat_only,
            "web_allowed": self.web_allowed,
            "tools_allowed": self.tools_allowed,
            "scrape_allowed": self.scrape_allowed,
            "effect_ceiling": self.effect_ceiling,
            "allowed_adapters": self.allowed_adapters,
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


class CabDriverEducator:
    """
    Senses uneducated user intents or incomplete goals, and provides
    miniSLM & miniHDC aware educational guidance through miniConcierge CLI.
    """
    EDUCATIONAL_KEYWORDS = re.compile(
        r"\b(hello|hi|help|what|explain|tutorial|dag|capsule|dunno|how|start|onboard|welcome|info|guide)\b",
        re.IGNORECASE
    )

    @classmethod
    def is_uneducated_or_incomplete(cls, intent: str) -> bool:
        """
        Determines if the user intent indicates lack of training/education
        or is too vague/short to form a valid execution DAG.
        """
        clean_intent = intent.strip()
        if not clean_intent:
            return True
        if len(clean_intent) < 8:
            return True
        # If it matches any general helper questions or keywords
        if cls.EDUCATIONAL_KEYWORDS.search(clean_intent):
            return True
        return False

    @classmethod
    def generate_guidance_panel(cls, user_intent: str) -> Panel:
        """
        Generates a beautifully formatted Rich Panel with educational guidance,
        aware of miniHDC (ledger status) and miniSLM (friendly translation).
        """
        # 1. Fetch miniHDC state details
        ledger_blocks = 0
        genesis_hash = "N/A"
        try:
            ledger = ChronologicalLedger()
            blocks = ledger.list_blocks()
            ledger_blocks = len(blocks)
            if ledger_blocks > 0:
                genesis_hash = blocks[0].get("hash", "N/A")[:16] + "..."
        except Exception:
            pass

        # 2. Simulate miniSLM translation of user intent
        slm_interpretation = (
            f"The user submitted intent: '{user_intent}'. This intent is fuzzy/incomplete.\n"
            f"Translating to system-safe actions: NO_OP triggered to prevent unintended drift."
        )

        # 3. Build help text
        help_markdown = f"""
# [CabDriver-ED] miniConcierge CLI Explorer Guide

Hello! It looks like you're getting started or need a hand with **miniConcierge**. No worries—here is how the system works:

### 🧩 Core Concepts
- **DAG (Directed Acyclic Graph)**: A plan of execution steps (actions like `pack_publish`, `hvm_execute`).
- **WORM Capsule (`.tubz`)**: A sealed package containing target code, manifests, and signatures to ensure zero-drift integrity.
- **HVM (Holographic Virtual Machine)**: The secure execution sandbox.
- **miniHDC Ledger**: The append-only chain that tracks everything cryptographically.

### 📊 Real-time miniHDC Status
- **Current Blocks**: `{ledger_blocks}`
- **Genesis Block Hash**: `{genesis_hash}`
- **miniSLM Analysis**: *{slm_interpretation}*

### 🚀 Recommended Next Commands to Try:
1. **Interactive Portal Wizard**: Create a capability boundary.
   `python -m mini_concierge.cli_main portal create`
2. **Translate Intent & Run Gates**: Compile a query into a sealed DAG plan.
   `python -m mini_concierge.cli_main civ chat "pack_publish + hvm_execute"`
3. **Run Minitest Suite**: Verify everything works.
   `python -m mini_concierge.cli_main minitest run`
4. **Interactive Dossier Update**: View high-resolution status files.
   `python -m mini_concierge.cli_main dossier update`

*Need deeper technical details? Run:* `python -m mini_concierge.cli_main docs build`
"""
        return Panel(
            Markdown(help_markdown),
            title="[bold #D0A9F5]🧭 CabDriver Educator Onboarding[/bold #D0A9F5]",
            border_style="#D0A9F5",
            expand=False
        )

