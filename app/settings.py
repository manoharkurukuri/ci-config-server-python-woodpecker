import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    public_key_file: Path
    defaults_file: Path
    allowed_repos: frozenset[str]
    max_request_bytes: int = 1048576
    jsonnet_timeout_seconds: int = 5
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        allowed_repos = frozenset(
            repo.strip()
            for repo in os.getenv("ALLOWED_REPOS", "").split(",")
            if repo.strip()
        )

        settings = cls(
            public_key_file=Path(
                os.getenv(
                    "PUBLIC_KEY_FILE",
                    "keys/woodpecker-public.pem",
                )
            ),
            defaults_file=Path(
                os.getenv(
                    "DEFAULTS_FILE",
                    "config/defaults.yaml",
                )
            ),
            allowed_repos=allowed_repos,
            max_request_bytes=int(
                os.getenv("MAX_REQUEST_BYTES", "1048576")
            ),
            jsonnet_timeout_seconds=int(
                os.getenv("JSONNET_TIMEOUT_SECONDS", "5")
            ),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        )

        if settings.max_request_bytes <= 0:
            raise ValueError("Invalid request size limit")

        if not 1 <= settings.jsonnet_timeout_seconds <= 10:
            raise ValueError("Invalid Jsonnet timeout")

        return settings