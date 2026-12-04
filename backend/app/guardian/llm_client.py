"""Single configurable local LLM client for optional Guardian AI reasoning (Ollama default, cloud OFF)."""
from __future__ import annotations

import os
from typing import Any, Dict, Optional

import httpx


class GuardianLLMClient:
    """Lightweight single-provider reasoning client. Routine monitoring never calls an LLM."""

    def __init__(self) -> None:
        self.provider = os.getenv("GUARDIAN_LLM_PROVIDER", "ollama").lower()
        self.ollama_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
        self.ollama_model = os.getenv("GUARDIAN_OLLAMA_MODEL", "llama3.1:8b")
        self.allow_cloud_fallback = os.getenv("GUARDIAN_ALLOW_CLOUD_LLM", "false").lower() == "true"

    def get_config(self) -> Dict[str, Any]:
        return {
            "provider": self.provider,
            "ollamaBaseUrl": self.ollama_url,
            "ollamaModel": self.ollama_model,
            "cloudFallbackEnabled": self.allow_cloud_fallback,
            "routineMonitoringUsesLLM": False,
        }

    async def reason(self, prompt: str, require_reasoning: bool = False) -> Dict[str, Any]:
        """Optional reasoning call; returns deterministic skip unless explicitly requested."""
        if not require_reasoning:
            return {"usedLLM": False, "provider": "deterministic", "text": None}

        if self.provider == "ollama":
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.post(
                        f"{self.ollama_url}/api/generate",
                        json={"model": self.ollama_model, "prompt": prompt, "stream": False},
                    )
                    if resp.status_code == 200:
                        return {
                            "usedLLM": True,
                            "provider": "ollama",
                            "model": self.ollama_model,
                            "text": (resp.json().get("response") or "").strip(),
                        }
            except Exception as e:
                if not self.allow_cloud_fallback:
                    return {
                        "usedLLM": False,
                        "provider": "ollama_unavailable_cloud_disabled",
                        "error": str(e),
                        "text": None,
                    }

        if not self.allow_cloud_fallback:
            return {
                "usedLLM": False,
                "provider": "cloud_disabled_by_policy",
                "text": None,
            }

        return {"usedLLM": False, "provider": "no_authorized_cloud_key", "text": None}
