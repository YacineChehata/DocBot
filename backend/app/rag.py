"""Recherche d'extraits pertinents (RAG) avec l'algorithme BM25.

Le chatbot n'envoie pas tout le projet au LLM (coût, limite de contexte) :
il sélectionne les extraits les plus proches de la question et n'envoie que ceux-là.
BM25 est implémenté ici sans dépendance externe ; il gère bien les identifiants
de code (camelCase, snake_case sont découpés).
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

STOPWORDS = set("""
le la les un une des du de d l et ou à au aux en dans pour par sur avec sans est sont que qui quoi quel quelle
quels quelles comment pourquoi ce cet cette ces il elle on nous vous ils elles ne pas plus se sa son ses leur
y a être fait faire fonction fichier projet code the a an of to in for on with is are be this that what how why
which do does it as by from or and not can
""".split())

STOPWORDS = {"".join(c for c in unicodedata.normalize("NFKD", w) if not unicodedata.combining(c)) for w in STOPWORDS}

_TOKEN = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def strip_accents(text: str) -> str:
    """« Démarrage » -> « Demarrage » : la recherche ignore les accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


STEM_LEN = 6  # racine simple : « installation », « installer » -> « instal »


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in _TOKEN.findall(strip_accents(text).replace("_", " ")):
        parts = _CAMEL.split(raw)
        candidates = [raw] + (parts if len(parts) > 1 else [])
        for t in candidates:
            t = t.lower()
            if len(t) >= 2 and t not in STOPWORDS:
                tokens.append(t)
                if len(t) > STEM_LEN and not t.isdigit():
                    tokens.append(t[:STEM_LEN] + "~")  # forme racine, distincte des mots courts
    return tokens


def chunk_code(path: str, content: str, max_lines: int = 50, overlap: int = 8) -> list[dict]:
    lines = content.split("\n")
    chunks, start = [], 0
    while start < len(lines):
        end = min(start + max_lines, len(lines))
        text = "\n".join(lines[start:end]).strip()
        if text:
            chunks.append({"source_type": "code", "path": path, "title": f"{path} (lignes {start + 1}-{end})",
                           "text": text})
        if end == len(lines):
            break
        start = end - overlap
    return chunks


def chunk_markdown(path: str, markdown: str, source_type: str = "doc", max_chars: int = 2500) -> list[dict]:
    chunks, title, buf = [], path, []

    def flush() -> None:
        text = "\n".join(buf).strip()
        while text:
            chunks.append({"source_type": source_type, "path": path, "title": title, "text": text[:max_chars]})
            text = text[max_chars:]

    for line in markdown.split("\n"):
        if re.match(r"^#{1,4}\s", line) and buf:
            flush()
            buf = []
        if re.match(r"^#{1,4}\s", line):
            title = f"{path} — {line.lstrip('#').strip()}"
        buf.append(line)
    flush()
    return chunks


@dataclass
class Hit:
    chunk: dict
    score: float


class BM25Index:
    def __init__(self, chunks: list[dict], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        # Le chemin du fichier et le titre sont indexés avec le texte (poids supplémentaire).
        self.docs = [Counter(tokenize(f"{c['path']} {c['title']} {c['title']} {c['text']}")) for c in chunks]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avgdl = (sum(self.lengths) / len(self.lengths)) if self.lengths else 0
        df: Counter = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query: str, k: int = 6, min_score: float = 0.5) -> list[Hit]:
        terms = set(tokenize(query))
        if not terms or not self.docs:
            return []
        scores = []
        for i, doc in enumerate(self.docs):
            s = 0.0
            for t in terms:
                f = doc.get(t)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * self.lengths[i] / (self.avgdl or 1))
                s += self.idf.get(t, 0) * f * (self.k1 + 1) / denom
            if s >= min_score:
                scores.append((s, i))
        scores.sort(reverse=True)
        return [Hit(self.chunks[i], s) for s, i in scores[:k]]
