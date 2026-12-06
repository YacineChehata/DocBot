"""MODULE 1 — Documentation automatique.

Pipeline (exécuté en tâche de fond) :
  1. pour chaque fichier de code : structure réelle + code filtré -> LLM -> FileDoc validé ;
  2. synthèse du projet (README) à partir des résumés -> LLM -> ProjectDoc validé ;
  3. diagramme d'architecture construit depuis les imports réels (sans IA) ;
  4. rendu Markdown publié sur le portail + indexation pour le chatbot (module 2).
"""
from __future__ import annotations

import logging

from . import db
from .llm import FATAL_ERRORS, LLMClient, LLMError
from .parser import FileStructure, CodeElement, mermaid_diagram
from .prompts import (FILE_DOC_SYSTEM, FILE_DOC_USER, PROJECT_DOC_SYSTEM, PROJECT_DOC_USER,
                      format_structure, to_json)
from .rag import chunk_code, chunk_markdown
from .schemas import FileDoc, ProjectDoc

log = logging.getLogger("docbot.docgen")

LANG_NAMES = {"python": "Python", "javascript": "JavaScript", "typescript": "TypeScript", "java": "Java",
              "go": "Go", "php": "PHP", "csharp": "C#", "cpp": "C++", "c": "C", "rust": "Rust",
              "ruby": "Ruby", "kotlin": "Kotlin", "vue": "Vue", "swift": "Swift", "dart": "Dart"}


def _structure(f: dict) -> FileStructure:
    s = f["structure"] or {}
    return FileStructure(path=s.get("path", f["path"]), language=s.get("language", f["language"] or "text"),
                         lines=s.get("lines", f["lines"]),
                         elements=[CodeElement(**e) for e in s.get("elements", [])],
                         imports=s.get("imports", []), module_doc=s.get("module_doc", ""))


# ---------- Vérification des sorties (anti-hallucination) ----------

def keep_known_elements(doc: FileDoc, structure: dict) -> FileDoc:
    """Retire les éléments que le LLM aurait inventés (absents du code réel)."""
    known = {e["name"] for e in structure.get("elements", [])}
    if not known:
        return doc
    short = {n.split(".")[-1]: n for n in known}
    kept = []
    for el in doc.elements:
        if el.name in known:
            kept.append(el)
        elif el.name in short:  # le LLM a écrit "methode" au lieu de "Classe.methode"
            kept.append(el.model_copy(update={"name": short[el.name]}))
        else:
            log.info("Élément inventé ignoré : %s", el.name)
    return doc.model_copy(update={"elements": kept})


# ---------- Réponses simulées (tests automatisés uniquement) ----------

def _mock_file_doc(structure: dict) -> dict:
    els = structure.get("elements", [])
    return {
        "summary": structure.get("module_doc") or f"Fichier {structure.get('language', '')} contenant {len(els)} élément(s).",
        "responsibilities": [f"Définir {e['name']}" for e in els[:3]],
        "elements": [{"name": e["name"], "kind": e["kind"], "description": e.get("doc") or f"Élément {e['name']}.",
                      "params": [], "returns": None} for e in els],
        "usage_notes": None,
    }


def _mock_project_doc(name: str, summaries: list[str]) -> dict:
    return {"title": name, "overview": f"Projet {name} documenté automatiquement par DocBot ({len(summaries)} fichiers).",
            "features": summaries[:3], "architecture": "Voir le diagramme des dépendances.",
            "getting_started": ["Installer les dépendances", "Lancer l'application"], "tech_stack": []}


# ---------- Appels LLM ----------

def document_file(client: LLMClient, f: dict, language: str, max_chars: int) -> FileDoc:
    structure = f["structure"] or {}
    code = f["content"]
    if len(code) > max_chars:
        code = code[:max_chars] + "\n... [fichier tronqué pour respecter la taille de contexte]"
    return client.complete_json(
        system=FILE_DOC_SYSTEM.format(language=language),
        user=FILE_DOC_USER.format(path=f["path"], language_name=LANG_NAMES.get(f["language"], f["language"]),
                                  structure=format_structure(structure), code=code),
        model_cls=FileDoc,
        mock=lambda: _mock_file_doc(structure),
        validate=lambda d: keep_known_elements(d, structure),
    )


def document_project(client: LLMClient, name: str, file_docs: list[tuple[str, FileDoc]],
                     config_files: list[dict], language: str) -> ProjectDoc:
    files_txt = "\n".join(f"- {path} : {doc.summary}" for path, doc in file_docs)[:12000]
    config_txt = "\n\n".join(f"### {c['path']}\n{c['content'][:2500]}" for c in config_files)[:8000] or "(aucun)"
    return client.complete_json(
        system=PROJECT_DOC_SYSTEM.format(language=language),
        user=PROJECT_DOC_USER.format(name=name, files=files_txt, config=config_txt),
        model_cls=ProjectDoc,
        mock=lambda: _mock_project_doc(name, [d.summary for _, d in file_docs]),
        temperature=0.3,
    )


# ---------- Rendu Markdown ----------

def render_file_markdown(path: str, structure: dict, doc: FileDoc | None) -> str:
    lang = LANG_NAMES.get(structure.get("language", ""), structure.get("language", ""))
    out = [f"# `{path}`", "", f"*{lang} — {structure.get('lines', 0)} lignes*", ""]
    if doc is None:
        out += ["> ⚠️ La documentation IA n'a pas pu être générée pour ce fichier. Structure détectée :", ""]
        out += [f"- `{e['signature']}` (ligne {e['line']})" for e in structure.get("elements", [])]
        return "\n".join(out)
    out += [doc.summary, ""]
    if doc.responsibilities:
        out += ["## Responsabilités", ""] + [f"- {r}" for r in doc.responsibilities] + [""]
    signatures = {e["name"]: e for e in structure.get("elements", [])}
    if doc.elements:
        out += ["## Éléments", ""]
        for el in doc.elements:
            meta = signatures.get(el.name, {})
            out += [f"### `{el.name}`" + (f" · {el.kind}" if el.kind else ""), ""]
            if meta.get("signature"):
                out += ["```" + structure.get("language", ""), meta["signature"], "```", ""]
            out += [el.description, ""]
            if el.params:
                out += ["**Paramètres**", ""] + [f"- `{p.name}` : {p.description}" for p in el.params] + [""]
            if el.returns:
                out += [f"**Retour** : {el.returns}", ""]
            if meta.get("line"):
                out += [f"*Défini à la ligne {meta['line']}.*", ""]
    if doc.usage_notes:
        out += ["## Notes d'utilisation", "", doc.usage_notes, ""]
    return "\n".join(out).strip() + "\n"


def render_readme(pd: ProjectDoc, diagram: str, file_docs: list[tuple[str, FileDoc]]) -> str:
    out = [f"# {pd.title}", "", pd.overview, ""]
    if pd.features:
        out += ["## Fonctionnalités", ""] + [f"- {f}" for f in pd.features] + [""]
    if pd.tech_stack:
        out += ["## Technologies", ""] + [f"- {t}" for t in pd.tech_stack] + [""]
    out += ["## Architecture", "", pd.architecture, "", "```mermaid", diagram, "```", ""]
    if pd.getting_started:
        out += ["## Démarrage", ""] + [f"{i}. {s}" for i, s in enumerate(pd.getting_started, 1)] + [""]
    if file_docs:
        out += ["## Fichiers", "", "| Fichier | Rôle |", "|---|---|"]
        out += [f"| `{p}` | {d.summary.replace('|', '/')} |" for p, d in file_docs]
        out.append("")
    out += ["---", "*Documentation générée automatiquement par DocBot. À relire avant publication.*", ""]
    return "\n".join(out)


# ---------- Pipeline complet ----------

def generate_project_docs(project_id: str, client: LLMClient | None = None) -> None:
    client = client or LLMClient()
    settings = client.settings
    project = db.get_project(project_id)
    if not project:
        return
    try:
        db.update_project(project_id, status="processing", progress=0, step="Analyse du code", error=None)
        files = db.get_files(project_id)
        code_files = [f for f in files if f["kind"] == "code"]
        config_files = [f for f in files if f["kind"] == "text"]
        structures = [_structure(f) for f in code_files]
        diagram = mermaid_diagram(structures)
        db.update_project(project_id, diagram=diagram)

        to_document = code_files[: settings.max_doc_files]
        file_docs: list[tuple[str, FileDoc]] = []
        failures = 0
        last_error = ""
        for i, f in enumerate(to_document, 1):
            db.update_project(project_id, step=f"Documentation de {f['path']}",
                              progress=int(90 * (i - 1) / max(len(to_document), 1)))
            try:
                doc = document_file(client, f, settings.doc_language, settings.max_chars_per_file)
                db.update_file(f["id"], doc.model_dump(), render_file_markdown(f["path"], f["structure"] or {}, doc), "done")
                file_docs.append((f["path"], doc))
            except FATAL_ERRORS:
                raise
            except LLMError as exc:  # sortie invalide pour CE fichier : on continue avec les autres
                failures += 1
                last_error = exc.message
                log.warning("Échec documentation %s : %s", f["path"], exc.message)
                db.update_file(f["id"], None, render_file_markdown(f["path"], f["structure"] or {}, None), "error")
        for f in code_files[settings.max_doc_files:]:
            db.update_file(f["id"], None, render_file_markdown(f["path"], f["structure"] or {}, None), "skipped")

        if not file_docs:
            raise LLMError(f"Aucun fichier n'a pu être documenté par l'IA. Dernière erreur : {last_error or 'inconnue'}")

        db.update_project(project_id, step="Rédaction du README", progress=92)
        pd = document_project(client, project["name"], file_docs, config_files, settings.doc_language)
        readme = render_readme(pd, diagram, file_docs)

        db.update_project(project_id, step="Indexation pour le chatbot", progress=97)
        chunks = chunk_markdown("README.md (généré)", readme)
        for f in db.get_files(project_id):
            if f["kind"] == "code":
                chunks += chunk_code(f["path"], f["content"])
                if f.get("doc_markdown"):
                    chunks += chunk_markdown(f"{f['path']} (doc)", f["doc_markdown"])
            else:
                chunks += chunk_markdown(f["path"], f["content"], source_type="text")
        db.replace_chunks(project_id, chunks)

        note = f"{failures} fichier(s) non documenté(s)" if failures else None
        db.update_project(project_id, status="done", progress=100, step="Terminé", project_doc=pd.model_dump(),
                          readme=readme, error=note)
    except LLMError as exc:
        log.error("Génération interrompue pour %s : %s", project_id, exc.message)
        db.update_project(project_id, status="error", step="Erreur", error=exc.message)
    except Exception as exc:  # garde-fou : ne jamais laisser un projet bloqué en "processing"
        log.exception("Erreur inattendue")
        db.update_project(project_id, status="error", step="Erreur", error=f"Erreur interne : {exc.__class__.__name__}")
