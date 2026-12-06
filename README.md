# 📘 DocBot — Documentation automatique de code et chatbot intégré

> Mini-projet **AI for Software Engineering** (A.U. 2026-2027): application web (front-end + back-end) qui intègre **deux modules d'IA générative** appliqués au génie logiciel.

| Module IA | Exemple du sujet | Ce que fait DocBot |
|---|---|---|
| **1. Documentation automatique** | « Web app de documentation automatique » | Importe un code source (.zip, dossier ou dépôt GitHub). Le LLM génère puis publie un portail avec le README, la documentation de chaque fichier, fonction et classe, et un diagramme d'architecture. |
| **2. Chatbot web intégré** | « Chatbot web intégré » | Assistant qui répond aux questions sur le projet documenté (RAG). Il s'intègre comme **widget** dans n'importe quel site avec une seule balise `<script>`. |

Les deux modules **consomment une API de LLM réelle** : Groq, Google Gemini, OpenAI ou Ollama en local.

---

## ✅ Respect des consignes

| Consigne (pièce jointe) | Mise en œuvre dans DocBot |
|---|---|
| Application web front-end + back-end | Front-end **React (Vite)**, back-end **FastAPI** (API REST) |
| Appel API vers un LLM | `backend/app/llm.py` : client unique compatible OpenAI (Groq, Gemini, OpenAI, Ollama) |
| Base de données | **SQLite**, 5 tables : `users`, `projects`, `files`, `chunks`, `messages` |
| Profils utilisateurs | Inscription et connexion, mots de passe hachés (PBKDF2-SHA256), jetons **JWT**, chaque utilisateur ne voit que ses projets |
| *Jamais de données personnelles brutes envoyées au LLM* | `sanitizer.py` retire clés API, mots de passe, jetons, e-mails, IP et téléphones **avant** chaque appel. Les `.env` et clés privées ne sont jamais importés. Seul le code filtré est stocké. |
| *Sortie validée avant affichage* | JSON imposé au LLM et validé par **Pydantic** (`schemas.py`). Une relance corrective est faite en cas de sortie invalide. Les éléments **inventés** par le LLM sont rejetés (comparaison avec l'analyse statique du code). Le Markdown est affiché **sans HTML brut**, ce qui protège contre le XSS. |
| *Gestion des erreurs API (timeout, quota, clé absente)* | Exceptions typées et relances avec backoff exponentiel. Messages clairs : clé absente → 503, clé refusée → 502, quota → 429, timeout → 504. |
| Code versionné (Git) | Dépôt Git avec intégration continue (`.github/workflows/ci.yml`) |
| Démonstration dans le navigateur, idéalement déployée | `Dockerfile` (un seul service) et `render.yaml` (déploiement Render) |
| Présentation des prompts | `backend/app/prompts.py` et [`docs/PROMPTS.md`](docs/PROMPTS.md) |
| Rapport : architecture, frameworks, API, modèles, prompts | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/PROMPTS.md`](docs/PROMPTS.md) |

---

## 🏗️ Architecture (résumé)

```mermaid
flowchart LR
  U[Navigateur<br/>React] -->|REST + JWT| API[FastAPI]
  W[Site externe<br/>widget.js] -->|iframe /embed| U
  API --> S[Filtre des secrets]
  S --> P[Analyse statique<br/>ast / regex]
  P --> D[Module 1<br/>Documentation]
  API --> C[Module 2<br/>Chatbot RAG]
  C --> R[Recherche BM25]
  D --> L[Client LLM<br/>relances, erreurs]
  C --> L
  L -->|HTTPS| LLM[(API LLM<br/>Groq / Gemini / OpenAI)]
  D --> V[Validation<br/>Pydantic]
  C --> V
  API --- DB[(SQLite)]
```

Le détail est dans [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 🚀 Installation et lancement

### Prérequis
- Python 3.11 ou plus récent, Node.js 20 ou plus récent
- Une clé API **gratuite** : [Groq](https://console.groq.com/keys) (recommandé) ou [Google AI Studio](https://aistudio.google.com/apikey)

### 1. Back-end (FastAPI)
```bash
cd backend
python -m venv .venv
# Windows : .venv\Scripts\activate    |    Linux/macOS : source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env        # puis renseigner LLM_API_KEY et JWT_SECRET
uvicorn app.main:app --reload --port 8000
```
La documentation interactive de l'API (Swagger) est sur http://localhost:8000/docs.

### 2. Front-end (React)
```bash
cd frontend
npm install
npm run dev
```
Ouvrir ensuite http://localhost:5173. Créer un compte, puis importer un projet en .zip, en dossier ou par une URL GitHub.

### Variante Docker (un seul service)
```bash
cp backend/.env.example backend/.env   # renseigner la clé
docker compose up --build
```
L'application est alors sur http://localhost:8000.

### Changer de fournisseur IA (`backend/.env`)
| Fournisseur | `LLM_PROVIDER` | Modèle par défaut | Gratuit |
|---|---|---|---|
| Groq | `groq` | `openai/gpt-oss-20b` | ✅ |
| Google Gemini | `gemini` | `gemini-2.5-flash` | ✅ (avec limites) |
| OpenAI | `openai` | `gpt-4.1-mini` | ❌ |
| Ollama (local) | `ollama` | `llama3.1` | ✅ (sans clé) |

`LLM_MODEL` permet de choisir un autre modèle du même fournisseur.

---

## 🧪 Tests

```bash
cd backend
pytest -v
```
**45 tests automatisés** couvrent :
- le filtrage des secrets ;
- l'analyse du code et l'import (zip slip, fichiers sensibles) ;
- la gestion des erreurs de l'API LLM (timeout, quota, clé absente ou refusée, panne réseau) ;
- la validation et la correction des sorties JSON, et le rejet des éléments inventés ;
- la recherche BM25 ;
- le parcours complet de l'API (inscription, import, documentation, chat, droits d'accès).

Les tests utilisent un **LLM simulé** (`LLM_PROVIDER=mock`) : ils tournent sans clé et sans consommer de quota, y compris dans la CI GitHub Actions.

---

## 🔌 Intégrer le chatbot dans un site existant

Dans le portail, aller dans **Intégrer le chatbot**, rendre le widget public, puis copier la balise :
```html
<script src="https://VOTRE-SERVEUR/widget.js" data-project="ID_DU_PROJET" defer></script>
```

---

## ☁️ Déploiement (Render)
1. Pousser le dépôt sur GitHub.
2. Sur [Render](https://render.com), aller dans **New → Blueprint** et sélectionner le dépôt (`render.yaml` est détecté).
3. Saisir `LLM_API_KEY` dans les variables d'environnement, puis adapter `CORS_ORIGINS` à l'URL obtenue.

> Avec l'offre gratuite de Render, le disque n'est pas persistant : la base SQLite est réinitialisée à chaque redéploiement. Cela suffit pour une démonstration.

---

## 📁 Structure du dépôt
```
docbot/
├── backend/
│   ├── app/
│   │   ├── main.py        # routes REST (FastAPI)
│   │   ├── auth.py        # comptes : hachage des mots de passe + JWT
│   │   ├── db.py          # base SQLite (users, projects, files, chunks, messages)
│   │   ├── ingest.py      # import zip / dossier / GitHub
│   │   ├── sanitizer.py   # filtrage des données sensibles
│   │   ├── parser.py      # analyse statique + diagramme Mermaid
│   │   ├── llm.py         # client LLM, relances, erreurs typées
│   │   ├── prompts.py     # prompts système (prompt engineering)
│   │   ├── schemas.py     # schémas de validation des sorties
│   │   ├── docgen.py      # MODULE 1 : documentation automatique
│   │   ├── rag.py         # recherche BM25
│   │   ├── chat.py        # MODULE 2 : chatbot RAG
│   │   └── widget.js      # widget intégrable
│   ├── tests/             # 45 tests pytest
│   └── .env.example
├── frontend/src/          # React : pages, portail, ChatPanel, Mermaid
├── docs/                  # ARCHITECTURE.md, PROMPTS.md
├── Dockerfile · docker-compose.yml · render.yaml
└── .github/workflows/ci.yml
```
