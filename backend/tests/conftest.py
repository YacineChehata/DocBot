import io
import os
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Les tests n'appellent jamais l'API réelle : mode simulé, aucune clé ni quota consommé.
os.environ["LLM_PROVIDER"] = "mock"
os.environ["CHAT_RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ["JWT_SECRET"] = "secret-de-test-suffisamment-long-pour-hs256-0123456789"


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    from app import db
    db.init_db()
    yield


SAMPLE_PROJECT = {
    "demo/app/main.py": '''"""Point d'entrée de l'application de démonstration."""
from .utils import add, Calculator

API_KEY = "sk-proj-abcdefghijklmnopqrstuvwxyz123456"
ADMIN_EMAIL = "admin@exemple.com"


def run() -> int:
    """Lance le calcul principal."""
    calc = Calculator()
    return calc.total([add(1, 2), 3])
''',
    "demo/app/utils.py": '''"""Fonctions utilitaires."""


def add(a: int, b: int) -> int:
    """Additionne deux entiers."""
    return a + b


class Calculator:
    """Calculatrice simple."""

    def total(self, values: list[int]) -> int:
        """Somme d'une liste de valeurs."""
        return sum(values)
''',
    "demo/app/__init__.py": "",
    "demo/README.md": "# Démo\n\nProjet de démonstration pour DocBot.\n",
    "demo/.env": "SECRET=ne_doit_jamais_etre_importe\n",
    "demo/node_modules/lib/index.js": "module.exports = 1;\n",
}


def make_zip(files: dict[str, str] = SAMPLE_PROJECT) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()
