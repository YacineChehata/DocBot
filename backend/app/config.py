"""Configuration de DocBot, lue depuis les variables d'environnement (.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# Fournisseurs compatibles avec l'API "OpenAI Chat Completions".
# Un seul client HTTP suffit donc pour tous les fournisseurs.
PROVIDERS: dict[str, tuple[str, str]] = {
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-20b"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash"),
    "openai": ("https://api.openai.com/v1", "gpt-4.1-mini"),
    "ollama": ("http://localhost:11434/v1", "llama3.1"),
    "mock": ("", "mock"),
}


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    llm_api_key: str
    llm_model: str
    llm_base_url: str
    llm_timeout: float
    llm_max_retries: int
    llm_retry_base_delay: float
    llm_json_mode: bool
    llm_max_tokens: int
    llm_reasoning_effort: str
    doc_language: str
    database_path: str
    cors_origins: list[str]
    max_doc_files: int
    max_chars_per_file: int
    chat_rate_limit_per_minute: int
    github_token: str

    @property
    def is_mock(self) -> bool:
        return self.llm_provider == "mock"


def get_settings() -> Settings:
    """Relit l'environnement à chaque appel (utile pour les tests)."""
    # Par défaut : vraie API (Groq). "mock" est réservé aux tests automatisés.
    provider = os.getenv("LLM_PROVIDER", "groq").strip().lower()
    if provider not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER inconnu : {provider}. Valeurs : {', '.join(PROVIDERS)}")
    default_url, default_model = PROVIDERS[provider]
    return Settings(
        llm_provider=provider,
        llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
        llm_model=os.getenv("LLM_MODEL", "").strip() or default_model,
        llm_base_url=(os.getenv("LLM_BASE_URL", "").strip() or default_url).rstrip("/"),
        llm_timeout=float(os.getenv("LLM_TIMEOUT", "60")),
        llm_max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")),
        llm_retry_base_delay=float(os.getenv("LLM_RETRY_BASE_DELAY", "1.5")),
        llm_json_mode=_bool("LLM_JSON_MODE", True),
        llm_max_tokens=int(os.getenv("LLM_MAX_TOKENS", "4096")),
        # Modèles à raisonnement (ex. openai/gpt-oss sur Groq) : low | medium | high. Vide = non envoyé.
        llm_reasoning_effort=os.getenv("LLM_REASONING_EFFORT", "").strip().lower(),
        doc_language=os.getenv("DOC_LANGUAGE", "français"),
        database_path=os.getenv("DATABASE_PATH", str(Path(__file__).resolve().parent.parent / "data" / "docbot.db")),
        cors_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()],
        max_doc_files=int(os.getenv("MAX_DOC_FILES", "40")),
        max_chars_per_file=int(os.getenv("MAX_CHARS_PER_FILE", "12000")),
        chat_rate_limit_per_minute=int(os.getenv("CHAT_RATE_LIMIT_PER_MINUTE", "20")),
        github_token=os.getenv("GITHUB_TOKEN", "").strip(),
    )
