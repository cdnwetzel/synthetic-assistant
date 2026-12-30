"""Runtime configuration.

Defaults are local-only by design (spec section 7): the model endpoint must
resolve to this machine, and the app fails closed if configured otherwise.
Nothing in this file names a real remote host, and CI (G1) scans to keep it
that way.
"""
import os
from dataclasses import dataclass
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1"}


class ConfigError(Exception):
    """Raised on any configuration that would leave the local-only boundary."""


@dataclass(frozen=True)
class Settings:
    model_base_url: str = "http://127.0.0.1:11434/v1"
    model_name: str = "gemma3:4b"
    model_timeout_s: float = 60.0
    receipts_path: str = "data/receipts.jsonl"
    deterministic_only: bool = False

    def require_local(self) -> None:
        host = urlparse(self.model_base_url).hostname or ""
        if host not in LOCAL_HOSTS:
            raise ConfigError(
                f"model_base_url must point at this machine, got host {host!r}"
            )
        # Model names routing to a vendor's cloud (ollama *-cloud tags and
        # friends) would move inference off this machine while every local
        # check stays green. Refuse them at the same boundary.
        if "cloud" in self.model_name.lower():
            raise ConfigError(
                f"model_name must name a local model, got {self.model_name!r}"
            )


def load_settings() -> Settings:
    s = Settings(
        model_base_url=os.environ.get(
            "SYNTHETIC_ASSISTANT_BASE_URL", Settings.model_base_url
        ),
        model_name=os.environ.get(
            "SYNTHETIC_ASSISTANT_MODEL", Settings.model_name
        ),
        deterministic_only=os.environ.get(
            "SYNTHETIC_ASSISTANT_NO_MODEL", ""
        ).lower() in {"1", "true", "yes"},
    )
    s.require_local()
    return s
