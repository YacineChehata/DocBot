"""Import du code source : archive .zip, fichiers isolés ou dépôt GitHub public."""
from __future__ import annotations

import io
import posixpath
import re
import zipfile
from dataclasses import dataclass

import httpx

from .parser import language_of
from .sanitizer import is_sensitive_file

MAX_UPLOAD_BYTES = 20 * 1024 * 1024        # taille max de l'archive envoyée
MAX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024  # protection « zip bomb »
MAX_FILES = 200
MAX_FILE_BYTES = 200_000

IGNORED_DIRS = {
    "node_modules", ".git", ".svn", "venv", ".venv", "env", "__pycache__", "dist", "build", ".next",
    ".nuxt", "target", "vendor", "coverage", ".idea", ".vscode", ".pytest_cache", ".mypy_cache",
    "bin", "obj", ".gradle", "migrations",
}
TEXT_FILES = {"readme.md", "readme.txt", "readme", "requirements.txt", "package.json", "pyproject.toml",
              "dockerfile", "docker-compose.yml", "docker-compose.yaml", "pom.xml", "go.mod", "cargo.toml",
              "composer.json", "setup.py"}
TEXT_EXT = {".md"}


class IngestError(ValueError):
    """Erreur d'import présentée telle quelle à l'utilisateur (HTTP 400)."""


@dataclass
class SourceFile:
    path: str
    content: str
    kind: str  # "code" (documenté par l'IA) ou "text" (contexte pour le chatbot)


def classify(path: str) -> str | None:
    name = posixpath.basename(path).lower()
    if is_sensitive_file(path):
        return None
    if language_of(path):
        return "code"
    if name in TEXT_FILES or posixpath.splitext(name)[1] in TEXT_EXT:
        return "text"
    return None


def _clean_path(raw: str) -> str | None:
    path = raw.replace("\\", "/")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        return None
    norm = posixpath.normpath(path)
    if norm.startswith("..") or norm in {".", ""}:  # protection « zip slip »
        return None
    parts = norm.split("/")
    if any(p in IGNORED_DIRS or (p.startswith(".") and p not in {".github"}) for p in parts[:-1]):
        return None
    return norm


def _decode(data: bytes) -> str | None:
    if b"\x00" in data[:4096]:
        return None  # fichier binaire
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("latin-1")
        except UnicodeDecodeError:  # pragma: no cover
            return None


def _strip_common_root(files: list[SourceFile]) -> list[SourceFile]:
    """Les archives GitHub ont un dossier racine unique (repo-main/) : on le retire."""
    if not files:
        return files
    firsts = {f.path.split("/")[0] for f in files}
    if len(firsts) == 1 and all("/" in f.path for f in files):
        root = firsts.pop() + "/"
        for f in files:
            f.path = f.path[len(root):]
    return files


def _add(files: list[SourceFile], raw_path: str, data: bytes) -> None:
    path = _clean_path(raw_path)
    if not path or len(data) > MAX_FILE_BYTES:
        return
    kind = classify(path)
    if not kind:
        return
    text = _decode(data)
    if text is None or not text.strip():
        return
    files.append(SourceFile(path, text, kind))


def _finalize(files: list[SourceFile]) -> list[SourceFile]:
    files = _strip_common_root(files)
    if not any(f.kind == "code" for f in files):
        raise IngestError("Aucun fichier de code source reconnu (.py, .js, .ts, .java, .go, ...) n'a été trouvé.")
    files.sort(key=lambda f: (f.kind != "code", f.path))
    return files[:MAX_FILES]


def from_zip(data: bytes) -> list[SourceFile]:
    if len(data) > MAX_UPLOAD_BYTES:
        raise IngestError("Archive trop volumineuse (20 Mo maximum).")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise IngestError("Le fichier envoyé n'est pas une archive .zip valide.")
    total = 0
    files: list[SourceFile] = []
    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            total += info.file_size
            if total > MAX_UNCOMPRESSED_BYTES:
                raise IngestError("Contenu décompressé trop volumineux (40 Mo maximum).")
            if info.file_size > MAX_FILE_BYTES:
                continue
            _add(files, info.filename, zf.read(info))
    return _finalize(files)


def from_uploads(uploads: list[tuple[str, bytes]]) -> list[SourceFile]:
    if len(uploads) == 1 and uploads[0][0].lower().endswith(".zip"):
        return from_zip(uploads[0][1])
    files: list[SourceFile] = []
    for name, data in uploads:
        if name.lower().endswith(".zip"):
            raise IngestError("Envoyez une seule archive .zip, ou des fichiers de code séparés, mais pas les deux.")
        _add(files, name, data)
    return _finalize(files)


_GH = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/tree/([\w./-]+))?/?$")


def parse_github_url(url: str) -> tuple[str, str, str | None]:
    m = _GH.match(url.strip())
    if not m:
        raise IngestError("URL GitHub invalide. Format attendu : https://github.com/utilisateur/depot")
    return m.group(1), m.group(2), m.group(3)


def from_github(url: str, token: str = "", transport: httpx.BaseTransport | None = None) -> tuple[str, list[SourceFile]]:
    owner, repo, ref = parse_github_url(url)
    api = f"https://api.github.com/repos/{owner}/{repo}/zipball" + (f"/{ref}" if ref else "")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "DocBot"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx.Client(timeout=45, follow_redirects=True, transport=transport) as http:
            resp = http.get(api, headers=headers)
    except httpx.TimeoutException:
        raise IngestError("GitHub n'a pas répondu à temps. Réessayez plus tard.")
    except httpx.TransportError:
        raise IngestError("Impossible de joindre GitHub.")
    if resp.status_code == 404:
        raise IngestError("Dépôt introuvable ou privé (seuls les dépôts publics sont pris en charge).")
    if resp.status_code in (403, 429):
        raise IngestError("Limite de requêtes GitHub atteinte. Réessayez plus tard ou configurez GITHUB_TOKEN.")
    if resp.status_code >= 400:
        raise IngestError(f"Erreur GitHub (HTTP {resp.status_code}).")
    return repo, from_zip(resp.content)
