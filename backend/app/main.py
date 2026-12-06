"""API REST de DocBot (FastAPI)."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from collections import defaultdict, deque
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import chat, db, docgen
from .auth import create_token, current_user, hash_password, optional_user, verify_password
from .config import get_settings
from .ingest import IngestError, MAX_UPLOAD_BYTES, SourceFile, from_github, from_uploads
from .llm import LLMClient, LLMError
from .parser import parse_file
from .prompts import PROMPT_VERSION
from .sanitizer import sanitize
from .schemas import ChatRequest, GithubImport, LoginRequest, ProjectUpdate, RegisterRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings = get_settings()
@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="DocBot API", version="1.0.0", lifespan=lifespan,
              description="Documentation automatique de code et chatbot intégré, propulsés par un LLM.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(LLMError)
def llm_error_handler(_: Request, exc: LLMError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"error": exc.code, "detail": exc.message})


@app.exception_handler(IngestError)
def ingest_error_handler(_: Request, exc: IngestError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"error": "import_error", "detail": str(exc)})


# ---------- Limiteur de débit simple pour le chatbot (maîtrise de la consommation API) ----------

_hits: dict[str, deque] = defaultdict(deque)


def _rate_limit(key: str) -> None:
    limit = get_settings().chat_rate_limit_per_minute
    now = time.monotonic()
    q = _hits[key]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, f"Trop de questions : {limit} par minute maximum. Patientez un instant.")
    q.append(now)


# ---------- Helpers ----------

def _llm_info() -> dict:
    s = get_settings()
    return {"provider": s.llm_provider, "model": s.llm_model}


def _create(user: dict, name: str, source: str, files: list[SourceFile], background: BackgroundTasks) -> dict:
    """Filtre les secrets, analyse la structure, enregistre, puis lance la génération en arrière-plan."""
    redactions: dict[str, int] = {}
    rows = []
    for f in files:
        clean = sanitize(f.content)
        for label, n in clean.counts.items():
            redactions[label] = redactions.get(label, 0) + n
        structure = parse_file(f.path, clean.text).to_dict() if f.kind == "code" else None
        rows.append({"path": f.path, "kind": f.kind, "language": structure["language"] if structure else None,
                     "content": clean.text, "lines": clean.text.count("\n") + 1, "structure": structure})
    pid = db.create_project(user["id"], name[:100], source, _llm_info())
    db.add_files(pid, rows)
    db.update_project(pid, redactions=redactions)
    background.add_task(docgen.generate_project_docs, pid)
    return {"id": pid, "files": len(rows), "redactions": redactions}


def _project_or_404(pid: str, user: dict | None) -> dict:
    """Un projet n'est visible que par son propriétaire (404 sinon, pour ne rien révéler)."""
    p = db.get_project(pid)
    if not p or user is None or p["user_id"] != user["id"]:
        raise HTTPException(404, "Projet introuvable.")
    return p


def _project_for_chat(pid: str, user: dict | None) -> dict:
    """Le chatbot est accessible au propriétaire, ou à tous si le widget a été rendu public."""
    p = db.get_project(pid)
    if not p or not (p["is_public"] or (user and p["user_id"] == user["id"])):
        raise HTTPException(404, "Projet introuvable ou widget non public.")
    return p


# ---------- Routes : comptes utilisateurs ----------

@app.get("/api/health")
def health() -> dict:
    s = get_settings()
    configured = s.is_mock or s.llm_provider == "ollama" or bool(s.llm_api_key)
    return {"status": "ok", **_llm_info(), "llm_configured": configured, "prompt_version": PROMPT_VERSION}


@app.post("/api/auth/register", status_code=201)
def register(body: RegisterRequest) -> dict:
    uid = db.create_user(body.email, body.name, hash_password(body.password))
    if uid is None:
        raise HTTPException(409, "Un compte existe déjà avec cette adresse e-mail.")
    return {"token": create_token(uid), "user": db.get_user(uid)}


@app.post("/api/auth/login")
def login(body: LoginRequest) -> dict:
    u = db.get_user_by_email(body.email)
    if not u or not verify_password(body.password, u["password_hash"]):
        raise HTTPException(401, "E-mail ou mot de passe incorrect.")
    return {"token": create_token(u["id"]), "user": db.get_user(u["id"])}


@app.get("/api/auth/me")
def me(user: dict = Depends(current_user)) -> dict:
    return user


# ---------- Routes : projets (module 1, documentation) ----------

@app.post("/api/projects/upload", status_code=202)
async def upload_project(background: BackgroundTasks, files: list[UploadFile] = File(...),
                         name: str | None = Form(None), user: dict = Depends(current_user)) -> dict:
    uploads, total = [], 0
    for up in files:
        data = await up.read()
        total += len(data)
        if total > MAX_UPLOAD_BYTES:
            raise IngestError("Envoi trop volumineux (20 Mo maximum).")
        uploads.append((up.filename or "fichier", data))
    source_files = from_uploads(uploads)
    first = files[0].filename or "Projet"
    default = first.split("/")[0] if "/" in first else (first.rsplit(".", 1)[0] if len(files) == 1 else "Projet")
    return _create(user, name or default, "upload", source_files, background)


@app.post("/api/projects/github", status_code=202)
def import_github(body: GithubImport, background: BackgroundTasks, user: dict = Depends(current_user)) -> dict:
    repo, source_files = from_github(body.url, token=get_settings().github_token)
    return _create(user, body.name or repo, body.url, source_files, background)


@app.get("/api/projects")
def projects(user: dict = Depends(current_user)) -> list[dict]:
    return db.list_projects(user["id"])


@app.get("/api/projects/{pid}")
def project(pid: str, user: dict = Depends(current_user)) -> dict:
    p = _project_or_404(pid, user)
    files = db.get_files(pid, with_content=False)
    p["files"] = [{"id": f["id"], "path": f["path"], "kind": f["kind"], "language": f["language"],
                   "lines": f["lines"], "doc_status": f["doc_status"],
                   "summary": (f.get("doc") or {}).get("summary")} for f in files]
    return p


@app.patch("/api/projects/{pid}")
def update(pid: str, body: ProjectUpdate, user: dict = Depends(current_user)) -> dict:
    _project_or_404(pid, user)
    db.update_project(pid, is_public=int(body.is_public))
    return {"id": pid, "is_public": body.is_public}


@app.get("/api/projects/{pid}/files/{file_id}")
def project_file(pid: str, file_id: int, user: dict = Depends(current_user)) -> dict:
    _project_or_404(pid, user)
    f = db.get_file(pid, file_id)
    if not f:
        raise HTTPException(404, "Fichier introuvable.")
    return f


@app.get("/api/projects/{pid}/readme")
def readme(pid: str, user: dict = Depends(current_user)) -> Response:
    p = _project_or_404(pid, user)
    if not p.get("readme"):
        raise HTTPException(409, "La documentation n'est pas encore prête.")
    return Response(p["readme"], media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="README.md"'})


@app.post("/api/projects/{pid}/regenerate", status_code=202)
def regenerate(pid: str, background: BackgroundTasks, user: dict = Depends(current_user)) -> dict:
    p = _project_or_404(pid, user)
    if p["status"] in ("pending", "processing"):
        raise HTTPException(409, "Une génération est déjà en cours.")
    db.update_project(pid, status="pending", progress=0, error=None, llm=_llm_info())
    chat.invalidate(pid)
    background.add_task(docgen.generate_project_docs, pid)
    return {"id": pid}


@app.delete("/api/projects/{pid}", status_code=204)
def delete(pid: str, user: dict = Depends(current_user)) -> Response:
    _project_or_404(pid, user)
    db.delete_project(pid)
    chat.invalidate(pid)
    return Response(status_code=204)


# ---------- Routes : chatbot (module 2) ----------

@app.get("/api/chat/{pid}/info")
def chat_info(pid: str, user: dict | None = Depends(optional_user)) -> dict:
    p = _project_for_chat(pid, user)
    return {"id": p["id"], "name": p["name"], "status": p["status"]}


@app.post("/api/chat/{pid}")
def ask(pid: str, body: ChatRequest, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    p = _project_for_chat(pid, user)
    if p["status"] != "done":
        raise HTTPException(409, "Le chatbot sera disponible quand la documentation sera générée.")
    _rate_limit(request.client.host if request.client else "anon")
    r = chat.answer_question(pid, p["name"], body.question, body.session_id, LLMClient())
    return {"answer": r.answer, "sources": r.sources, "found": r.found, "redacted": r.redacted}


@app.get("/api/chat/{pid}/history/{session_id}")
def history(pid: str, session_id: str, user: dict | None = Depends(optional_user)) -> list[dict]:
    _project_for_chat(pid, user)
    return [{"role": m["role"], "content": m["content"], "sources": m.get("sources") or []}
            for m in db.get_messages(pid, session_id)]


# ---------- Widget intégrable dans n'importe quel site ----------

WIDGET_JS = Path(__file__).with_name("widget.js")


@app.get("/widget.js")
def widget() -> FileResponse:
    return FileResponse(WIDGET_JS, media_type="application/javascript")


# ---------- Front-end compilé (déploiement en un seul service) ----------

STATIC = Path(__file__).resolve().parent.parent / "static"
if STATIC.exists():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(404)
        candidate = STATIC / full_path
        if full_path and candidate.is_file() and STATIC in candidate.resolve().parents:
            return FileResponse(candidate)
        return FileResponse(STATIC / "index.html")
