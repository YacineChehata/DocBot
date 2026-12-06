"""Schémas Pydantic : contrat de sortie imposé au LLM.

Consigne du projet : « sortie validée avant affichage ».
Toute réponse du LLM est parsée en JSON puis validée par ces schémas.
Une réponse invalide est rejetée : le LLM est relancé une fois, puis une erreur est levée.
"""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

ALLOWED_KINDS = {"function", "class", "method", "constant", "component", "other"}


def _clean(text: str) -> str:
    return " ".join(text.split()) if "\n" not in text else text.strip()


class ParamDoc(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=600)


class ElementDoc(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str = "other"
    description: str = Field(min_length=1, max_length=1500)
    params: list[ParamDoc] = Field(default_factory=list, max_length=20)
    returns: str | None = Field(default=None, max_length=600)

    @field_validator("kind", mode="before")
    @classmethod
    def normalize_kind(cls, v: object) -> str:
        v = str(v or "other").lower().strip()
        if "method" in v:
            return "method"
        if "class" in v:
            return "class"
        if "func" in v or v in {"def", "arrow"}:
            return "function"
        if "component" in v:
            return "component"
        if "const" in v or "variable" in v:
            return "constant"
        return v if v in ALLOWED_KINDS else "other"


class FileDoc(BaseModel):
    summary: str = Field(min_length=10, max_length=800)
    responsibilities: list[str] = Field(default_factory=list, max_length=8)
    elements: list[ElementDoc] = Field(default_factory=list, max_length=80)
    usage_notes: str | None = Field(default=None, max_length=1500)

    @field_validator("summary")
    @classmethod
    def strip_summary(cls, v: str) -> str:
        return _clean(v)


class ProjectDoc(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    overview: str = Field(min_length=20, max_length=3000)
    features: list[str] = Field(default_factory=list, max_length=12)
    architecture: str = Field(default="", max_length=3000)
    getting_started: list[str] = Field(default_factory=list, max_length=10)
    tech_stack: list[str] = Field(default_factory=list, max_length=15)


class ChatAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=5000)
    sources: list[str] = Field(default_factory=list, max_length=10)
    found: bool = True


# ---------- Schémas de l'API REST ----------

class GithubImport(BaseModel):
    url: str = Field(min_length=10, max_length=300)
    name: str | None = Field(default=None, max_length=100)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    session_id: str = Field(min_length=4, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=128)


class ProjectUpdate(BaseModel):
    is_public: bool
