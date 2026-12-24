"""Settings from the environment or a local .env file."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent.parent


@dataclass(frozen=True)
class Settings:
    data: Path
    google_key: str
    model: str
    fallbacks: tuple[str, ...]
    thinking: str
    approvers: tuple[str, ...]
    demo: bool
    google_client: str
    google_hosts: tuple[str, ...]
    mail_user: str
    mail_password: str
    qdrant_url: str
    qdrant_key: str
    lyzr_key: str
    lyzr_agent: str

    @property
    def has_model(self) -> bool:
        """Gemini needs a key. Other providers read their own."""
        return bool(self.google_key) or not self.model.startswith("google_genai:")

    @property
    def model_label(self) -> str:
        return self.model.partition(":")[2] or self.model


def load() -> Settings:
    load_dotenv(ROOT / ".env")
    get = lambda name, default="": os.environ.get(name, "").strip() or default  # noqa: E731
    return Settings(
        data=Path(get("DATA_DIR", str(ROOT / "var"))),
        google_key=get("GOOGLE_API_KEY"),
        model=get("LLM_MODEL", "google_genai:gemini-3.5-flash-lite"),
        fallbacks=tuple(get("LLM_FALLBACK", "google_genai:gemini-4-hydrogen,google_genai:gemini-3.1-flash-lite").replace(",", " ").split()),
        thinking=get("LLM_THINKING", "low"),
        approvers=tuple(name for n in get("APPROVERS", "Aniketan, Dibyansh, Mayank, Vedant, Viswas").split(",") if (name := n.strip())),
        demo=get("DEMO", "on").lower() not in ("off", "0", "no", "false"),
        google_client=get("GOOGLE_CLIENT_ID"),
        google_hosts=("localhost:8000", "localhost:8001", *get("GOOGLE_HOSTS").replace(",", " ").split()),
        mail_user=get("MAIL_USER"),
        mail_password=get("MAIL_PASSWORD").replace(" ", ""),
        qdrant_url=get("QDRANT_URL"),
        qdrant_key=get("QDRANT_API_KEY"),
        lyzr_key=get("LYZR_API_KEY"),
        lyzr_agent=get("LYZR_AGENT_ID"),
    )
