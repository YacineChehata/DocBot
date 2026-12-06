from app.docgen import keep_known_elements, render_file_markdown
from app.rag import BM25Index, chunk_code, chunk_markdown, tokenize
from app.schemas import ElementDoc, FileDoc


def test_hallucinated_elements_are_removed():
    structure = {"elements": [{"name": "Calculator.total", "kind": "method", "signature": "def total(self)", "line": 3}]}
    doc = FileDoc(summary="Une calculatrice simple.", elements=[
        ElementDoc(name="total", kind="method", description="Somme."),           # nom court -> corrigé
        ElementDoc(name="inventee", kind="function", description="N'existe pas."),  # inventé -> retiré
    ])
    cleaned = keep_known_elements(doc, structure)
    assert [e.name for e in cleaned.elements] == ["Calculator.total"]


def test_kind_normalization():
    assert ElementDoc(name="f", kind="async function", description="x").kind == "function"
    assert ElementDoc(name="f", kind="React Component", description="x").kind == "component"
    assert ElementDoc(name="f", kind="weird", description="x").kind == "other"


def test_markdown_rendering_contains_signature():
    structure = {"language": "python", "lines": 10,
                 "elements": [{"name": "add", "kind": "function", "signature": "def add(a, b)", "line": 2}]}
    doc = FileDoc(summary="Fonctions utilitaires.", elements=[ElementDoc(name="add", description="Additionne.")])
    md = render_file_markdown("utils.py", structure, doc)
    assert "# `utils.py`" in md and "def add(a, b)" in md and "Additionne." in md


def test_tokenize_splits_identifiers():
    tokens = tokenize("getUserProfile load_config")
    assert {"getuserprofile", "user", "profile", "load", "config"} <= set(tokens)


def test_bm25_finds_relevant_chunk():
    chunks = (chunk_code("auth/login.py", "def login(user, password):\n    return check_password(user, password)")
              + chunk_code("billing/invoice.py", "def create_invoice(order):\n    return Invoice(order)")
              + chunk_markdown("README.md", "# Projet\n\n## Installation\n\npip install -r requirements.txt"))
    index = BM25Index(chunks)
    assert index.search("comment fonctionne le login ?")[0].chunk["path"] == "auth/login.py"
    assert index.search("installation des dépendances")[0].chunk["path"] == "README.md"
    assert index.search("météo à Tunis") == []


def test_code_chunks_overlap():
    content = "\n".join(f"line {i}" for i in range(120))
    chunks = chunk_code("big.py", content, max_lines=50, overlap=8)
    assert len(chunks) == 3
    assert "lignes 43-92" in chunks[1]["title"]


def test_search_ignores_accents_and_word_variants():
    chunks = (chunk_markdown("README.md", "# Projet\n\n## Démarrage\n\n1. Installer les dépendances\n2. Lancer le serveur")
              + chunk_code("auth/login.py", "def login(user, password):\n    return True"))
    index = BM25Index(chunks)
    assert index.search("demarrage")[0].chunk["path"] == "README.md"
    assert index.search("installation")[0].chunk["path"] == "README.md"
