"""Analyse statique du code importé (sans IA).

Extrait la structure réelle de chaque fichier (fonctions, classes, imports).
Elle sert à trois choses :
  1. guider le LLM (il reçoit la liste des éléments à documenter) ;
  2. vérifier sa réponse (un élément inventé par le LLM est rejeté) ;
  3. construire le diagramme d'architecture (Mermaid) à partir des vrais imports.
"""
from __future__ import annotations

import ast
import posixpath
import re
from dataclasses import asdict, dataclass, field

LANG_BY_EXT = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".vue": "vue", ".java": "java", ".kt": "kotlin",
    ".go": "go", ".rb": "ruby", ".php": "php", ".cs": "csharp", ".c": "c", ".h": "c",
    ".cpp": "cpp", ".hpp": "cpp", ".cc": "cpp", ".rs": "rust", ".swift": "swift", ".dart": "dart",
}


@dataclass
class CodeElement:
    name: str
    kind: str
    signature: str
    line: int
    doc: str = ""


@dataclass
class FileStructure:
    path: str
    language: str
    lines: int
    elements: list[CodeElement] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    module_doc: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def element_names(self) -> set[str]:
        return {e.name for e in self.elements}


def language_of(path: str) -> str | None:
    return LANG_BY_EXT.get(posixpath.splitext(path.lower())[1])


# ---------------- Python ----------------

def _py_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    try:
        args = ast.unparse(node.args)
    except Exception:  # pragma: no cover
        args = "..."
    ret = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return f"{prefix} {node.name}({args}){ret}"


def _first_line(doc: str | None) -> str:
    return (doc or "").strip().split("\n")[0][:300]


def _parse_python(path: str, src: str) -> FileStructure:
    fs = FileStructure(path, "python", src.count("\n") + 1)
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return _parse_generic(path, src, "python")
    fs.module_doc = _first_line(ast.get_docstring(tree))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fs.elements.append(CodeElement(node.name, "function", _py_signature(node), node.lineno,
                                           _first_line(ast.get_docstring(node))))
        elif isinstance(node, ast.ClassDef):
            bases = ", ".join(ast.unparse(b) for b in node.bases)
            fs.elements.append(CodeElement(node.name, "class", f"class {node.name}({bases})" if bases else f"class {node.name}",
                                           node.lineno, _first_line(ast.get_docstring(node))))
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    fs.elements.append(CodeElement(f"{node.name}.{sub.name}", "method", _py_signature(sub),
                                                   sub.lineno, _first_line(ast.get_docstring(sub))))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                if isinstance(t, ast.Name) and t.id.isupper() and len(t.id) > 1:
                    fs.elements.append(CodeElement(t.id, "constant", t.id, node.lineno))
        elif isinstance(node, ast.Import):
            fs.imports += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                fs.imports.append("." * node.level + node.module)
            else:  # "from . import chat, db" : chaque nom est un module du paquet
                fs.imports += ["." * node.level + a.name for a in node.names]
    return fs


# ---------------- JavaScript / TypeScript ----------------

_JS_PATTERNS = [
    ("class", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)", re.M)),
    ("function", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*(\([^)]*\))?", re.M)),
    ("function", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?(\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=>", re.M)),
    ("function", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?function", re.M)),
]
_JS_IMPORT = re.compile(r"""(?:import\s+(?:[^'"]*?\s+from\s+)?|require\(\s*|import\(\s*)['"]([^'"]+)['"]""")


def _parse_js(path: str, src: str, language: str) -> FileStructure:
    fs = FileStructure(path, language, src.count("\n") + 1)
    seen: set[str] = set()
    for kind, pattern in _JS_PATTERNS:
        for m in pattern.finditer(src):
            name = m.group(1)
            if name in seen:
                continue
            seen.add(name)
            line = src.count("\n", 0, m.start()) + 1
            if kind == "function" and name[:1].isupper() and path.endswith((".jsx", ".tsx")):
                kind_final = "component"
            else:
                kind_final = kind
            fs.elements.append(CodeElement(name, kind_final, m.group(0).strip()[:200], line))
    fs.elements.sort(key=lambda e: e.line)
    fs.imports = _JS_IMPORT.findall(src)
    return fs


# ---------------- Générique (Java, Go, PHP, ...) ----------------

_GENERIC = [
    ("class", re.compile(r"^\s*(?:public\s+|private\s+|protected\s+|abstract\s+|final\s+|export\s+)*(?:class|interface|struct|enum|trait)\s+([A-Za-z_]\w*)", re.M)),
    ("function", re.compile(r"^\s*(?:func|fn|def|function)\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(", re.M)),
    ("method", re.compile(r"^\s+(?:public|private|protected|static|\s)+[\w<>\[\],\s]+\s+([a-zA-Z_]\w*)\s*\([^;]*\)\s*(?:throws [\w,\s]+)?\{", re.M)),
]


def _parse_generic(path: str, src: str, language: str) -> FileStructure:
    fs = FileStructure(path, language, src.count("\n") + 1)
    seen: set[str] = set()
    for kind, pattern in _GENERIC:
        for m in pattern.finditer(src):
            name = m.group(1)
            if name in seen or name in {"if", "for", "while", "switch", "catch", "return"}:
                continue
            seen.add(name)
            fs.elements.append(CodeElement(name, kind, m.group(0).strip()[:200], src.count("\n", 0, m.start()) + 1))
    fs.elements.sort(key=lambda e: e.line)
    fs.imports = re.findall(r"^\s*(?:import|using|use|#include)\s+[\"<]?([\w./\\:-]+)", src, re.M)
    return fs


def parse_file(path: str, src: str) -> FileStructure:
    language = language_of(path) or "text"
    if language == "python":
        return _parse_python(path, src)
    if language in {"javascript", "typescript", "vue"}:
        return _parse_js(path, src, language)
    return _parse_generic(path, src, language)


# ---------------- Dépendances et diagramme ----------------

def _resolve(imp: str, source: str, paths: set[str], language: str) -> str | None:
    if language == "python":
        level = len(imp) - len(imp.lstrip("."))
        mod = imp.lstrip(".")
        if level:
            base = posixpath.dirname(source)
            for _ in range(level - 1):
                base = posixpath.dirname(base)
            cand = posixpath.join(base, *mod.split(".")) if mod else base
        else:
            cand = mod.replace(".", "/")
        options = [cand + ".py", cand + "/__init__.py"]
        # Les imports absolus peuvent être relatifs à un sous-dossier (ex. backend/app/...)
        for opt in options:
            if opt in paths:
                return opt
            matches = [p for p in paths if p.endswith("/" + opt)]
            if len(matches) == 1:
                return matches[0]
        return None
    if language in {"javascript", "typescript", "vue"}:
        if not imp.startswith("."):
            return None
        cand = posixpath.normpath(posixpath.join(posixpath.dirname(source), imp))
        exts = ["", ".js", ".jsx", ".ts", ".tsx", ".vue", ".mjs", "/index.js", "/index.jsx", "/index.ts", "/index.tsx"]
        for ext in exts:
            if cand + ext in paths:
                return cand + ext
    return None


def dependency_edges(structures: list[FileStructure]) -> list[tuple[str, str]]:
    paths = {s.path for s in structures}
    edges: set[tuple[str, str]] = set()
    for s in structures:
        for imp in s.imports:
            target = _resolve(imp, s.path, paths, s.language)
            if target and target != s.path:
                edges.add((s.path, target))
    return sorted(edges)


def mermaid_diagram(structures: list[FileStructure], max_nodes: int = 40) -> str:
    """Diagramme des dépendances internes, construit à partir du code réel (fiable, sans IA)."""
    edges = dependency_edges(structures)
    connected = {p for e in edges for p in e}
    nodes = [s.path for s in structures if s.path in connected] or [s.path for s in structures]
    nodes = nodes[:max_nodes]
    ids = {p: f"n{i}" for i, p in enumerate(nodes)}
    lines = ["graph LR"]
    groups: dict[str, list[str]] = {}
    for p in nodes:
        groups.setdefault(posixpath.dirname(p) or "racine", []).append(p)
    for i, (folder, members) in enumerate(sorted(groups.items())):
        label = folder.replace('"', "'")
        lines.append(f'  subgraph g{i}["{label}/"]')
        for p in members:
            lines.append(f'    {ids[p]}["{posixpath.basename(p).replace(chr(34), chr(39))}"]')
        lines.append("  end")
    for a, b in edges:
        if a in ids and b in ids:
            lines.append(f"  {ids[a]} --> {ids[b]}")
    return "\n".join(lines)
