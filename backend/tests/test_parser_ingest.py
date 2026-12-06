import pytest

from app.ingest import IngestError, from_uploads, from_zip, parse_github_url
from app.parser import dependency_edges, mermaid_diagram, parse_file

from .conftest import SAMPLE_PROJECT, make_zip


def test_parse_python_structure():
    fs = parse_file("app/utils.py", SAMPLE_PROJECT["demo/app/utils.py"])
    names = fs.element_names
    assert {"add", "Calculator", "Calculator.total"} <= names
    add = next(e for e in fs.elements if e.name == "add")
    assert add.signature == "def add(a: int, b: int) -> int"
    assert add.doc == "Additionne deux entiers."


def test_parse_javascript_structure():
    src = """import React from 'react';
import { api } from './api';
export default function App() { return null; }
export const fetchData = async (id) => api(id);
class Store {}
"""
    fs = parse_file("src/App.jsx", src)
    kinds = {e.name: e.kind for e in fs.elements}
    assert kinds == {"App": "component", "fetchData": "function", "Store": "class"}
    assert fs.imports == ["react", "./api"]


def test_dependency_edges_and_diagram():
    files = [parse_file(p.removeprefix("demo/"), c) for p, c in SAMPLE_PROJECT.items() if p.endswith(".py")]
    assert ("app/main.py", "app/utils.py") in dependency_edges(files)
    diagram = mermaid_diagram(files)
    assert diagram.startswith("graph LR") and "-->" in diagram


def test_zip_import_filters_sensitive_and_vendor_files():
    files = from_zip(make_zip())
    paths = {f.path for f in files}
    assert "app/main.py" in paths  # dossier racine "demo/" retiré
    assert "README.md" in paths
    assert ".env" not in paths
    assert not any("node_modules" in p for p in paths)


def test_zip_slip_is_blocked():
    files = from_zip(make_zip({"../evil.py": "x = 1", "ok.py": "y = 2"}))
    assert [f.path for f in files] == ["ok.py"]


def test_rejects_archive_without_code():
    with pytest.raises(IngestError):
        from_zip(make_zip({"notes.md": "# rien"}))


def test_rejects_invalid_zip():
    with pytest.raises(IngestError):
        from_uploads([("projet.zip", b"pas un zip")])


def test_github_url_parsing():
    assert parse_github_url("https://github.com/pallets/flask") == ("pallets", "flask", None)
    assert parse_github_url("github.com/a/b.git") == ("a", "b", None)
    assert parse_github_url("https://github.com/a/b/tree/dev") == ("a", "b", "dev")
    with pytest.raises(IngestError):
        parse_github_url("https://gitlab.com/a/b")
