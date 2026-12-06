"""MODULE 2 — Chatbot web intégré (RAG : Retrieval-Augmented Generation).

  question -> filtrage des secrets -> recherche BM25 des extraits pertinents
           -> prompt (contexte + historique) -> LLM -> ChatAnswer validé -> réponse + sources
Si aucun extrait n'est pertinent, on répond sans appeler l'API (économie de quota,
et pas de réponse inventée).
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from . import db
from .llm import LLMClient
from .prompts import CHAT_SYSTEM, CHAT_USER
from .rag import BM25Index, Hit
from .sanitizer import sanitize
from .schemas import ChatAnswer

MAX_CONTEXT_CHARS = 12000
NOT_FOUND = ("Je n'ai trouvé aucun passage du projet en lien avec cette question. "
             "Essayez de reformuler, ou de citer un nom de fichier, de fonction ou de classe.")

_cache: dict[str, tuple[int, BM25Index]] = {}
_lock = threading.Lock()


def get_index(project_id: str) -> BM25Index:
    chunks = db.get_chunks(project_id)
    with _lock:
        cached = _cache.get(project_id)
        if cached and cached[0] == len(chunks):
            return cached[1]
        index = BM25Index(chunks)
        _cache[project_id] = (len(chunks), index)
        return index


def invalidate(project_id: str) -> None:
    with _lock:
        _cache.pop(project_id, None)


def build_context(hits: list[Hit]) -> str:
    parts, total = [], 0
    for i, h in enumerate(hits, 1):
        block = f"[Extrait {i}] Fichier : {h.chunk['path']} | {h.chunk['title']}\n{h.chunk['text']}\n"
        if total + len(block) > MAX_CONTEXT_CHARS:
            break
        parts.append(block)
        total += len(block)
    return "\n".join(parts)


def _base_path(path: str) -> str:
    return path.replace(" (doc)", "")


@dataclass
class ChatResult:
    answer: str
    sources: list[dict]
    found: bool
    redacted: int


def answer_question(project_id: str, project_name: str, question: str, session_id: str,
                    client: LLMClient | None = None) -> ChatResult:
    client = client or LLMClient()
    clean = sanitize(question)  # l'utilisateur peut coller un secret dans sa question
    q = clean.text.strip()

    hits = get_index(project_id).search(q, k=6)
    history = db.get_messages(project_id, session_id, limit=6)
    if not hits:
        result = ChatResult(NOT_FOUND, [], False, clean.total)
    else:
        allowed = {h.chunk["path"] for h in hits} | {_base_path(h.chunk["path"]) for h in hits}

        def validate(ans: ChatAnswer) -> ChatAnswer:
            # Sources vérifiées : on ne garde que les fichiers réellement fournis au LLM.
            return ans.model_copy(update={"sources": [s for s in ans.sources if s in allowed]})

        def mock() -> dict:
            top = hits[0].chunk
            return {"answer": f"D'après `{top['path']}` :\n\n```\n{top['text'][:400]}\n```",
                    "sources": [top["path"]], "found": True}

        def fallback(raw: str) -> ChatAnswer:
            # Le modèle a répondu en Markdown au lieu du JSON : on garde le texte, validé par le schéma.
            text = re.sub(r"^```(?:json|markdown)?\s*|\s*```$", "", raw.strip())
            return ChatAnswer(answer=text[:5000], sources=[], found=True)

        hist_txt = "\n".join(f"{m['role']}: {m['content'][:500]}" for m in history) or "(début de conversation)"
        ans = client.complete_json(
            system=CHAT_SYSTEM.format(project=project_name, language=client.settings.doc_language),
            user=CHAT_USER.format(context=build_context(hits), history=hist_txt, question=q),
            model_cls=ChatAnswer, mock=mock, validate=validate, temperature=0.2, fallback=fallback,
        )
        cited = ans.sources or ([] if not ans.found else [hits[0].chunk["path"]])
        sources = []
        for path in dict.fromkeys(_base_path(p) for p in cited):
            hit = next((h for h in hits if _base_path(h.chunk["path"]) == path), None)
            sources.append({"path": path, "title": hit.chunk["title"] if hit else path,
                            "excerpt": hit.chunk["text"][:300] if hit else ""})
        result = ChatResult(ans.answer, sources, ans.found, clean.total)

    db.add_message(project_id, session_id, "user", q)
    db.add_message(project_id, session_id, "assistant", result.answer, result.sources)
    return result
