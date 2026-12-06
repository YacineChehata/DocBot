# Architecture de DocBot

## 1. Vue d'ensemble

DocBot est une application web en trois couches.

| Couche | Technologie | Rôle |
|---|---|---|
| Présentation | React 19 + Vite, React Router, react-markdown, Mermaid | Portail de documentation, tableau de bord, widget de chat |
| Application | Python 3.12, FastAPI, Pydantic, httpx, PyJWT | API REST, sécurité, deux modules IA, appels au LLM |
| Données | SQLite | Utilisateurs, projets, fichiers filtrés, index RAG, historique des conversations |
| Service externe | API LLM compatible OpenAI (Groq, Gemini, OpenAI, Ollama) | Génération de texte (documentation, réponses) |

```mermaid
flowchart TB
  subgraph Client["Navigateur"]
    UI["React SPA<br/>Dashboard · Portail · ChatPanel"]
    EXT["Site externe<br/>&lt;script widget.js&gt;"] -->|iframe /embed/:id| UI
  end
  subgraph Backend["Back-end FastAPI"]
    API["main.py<br/>routes REST"]
    AUTH["auth.py<br/>PBKDF2 + JWT"]
    ING["ingest.py<br/>zip · dossier · GitHub"]
    SAN["sanitizer.py<br/>filtrage des secrets"]
    PAR["parser.py<br/>analyse statique · Mermaid"]
    DOC["docgen.py<br/>MODULE 1"]
    CHAT["chat.py<br/>MODULE 2"]
    RAG["rag.py<br/>BM25"]
    LLM["llm.py<br/>client · relances · erreurs"]
    VAL["schemas.py<br/>validation Pydantic"]
    PR["prompts.py"]
  end
  DB[("SQLite")]
  EXTLLM[("API LLM")]
  UI -->|HTTP JSON + Bearer JWT| API
  API --> AUTH
  API --> ING --> SAN --> PAR --> DB
  API -->|tâche de fond| DOC
  DOC --> PR
  DOC --> LLM
  DOC --> VAL
  DOC --> DB
  API --> CHAT --> RAG --> DB
  CHAT --> SAN
  CHAT --> LLM
  CHAT --> VAL
  LLM -->|HTTPS| EXTLLM
  AUTH --> DB
```

## 2. Module 1 : documentation automatique

```mermaid
sequenceDiagram
  actor Dev as Développeur
  participant FE as React
  participant API as FastAPI
  participant DB as SQLite
  participant LLM as API LLM
  Dev->>FE: importe un .zip / une URL GitHub
  FE->>API: POST /api/projects/upload (JWT)
  API->>API: filtrage .env, node_modules, zip slip
  API->>API: sanitize() : secrets → [REDACTED_...]
  API->>API: parse_file() : fonctions, classes, imports
  API->>DB: projet + fichiers filtrés
  API-->>FE: 202 Accepted {id}
  loop pour chaque fichier (max 15, réglable)
    API->>LLM: prompt système + structure + code filtré
    LLM-->>API: JSON
    API->>API: validation Pydantic + rejet des éléments inventés
    API->>DB: doc du fichier (JSON + Markdown)
  end
  API->>LLM: résumés des fichiers → README
  API->>DB: README + diagramme + index RAG
  FE->>API: GET /api/projects/{id} (suivi toutes les 2 s)
  FE-->>Dev: portail publié
```

**Choix de conception**
- **Analyse statique avant l'IA.** Le module `ast` de Python (ou des expressions régulières pour JS, TS, Java, Go…) extrait la vraie liste des fonctions et classes. Le LLM reçoit cette liste, et toute fonction qu'il inventerait est retirée de sa réponse.
- **Diagramme sans IA.** Les dépendances viennent des imports réels du code, donc le diagramme est toujours exact.
- **Tâche de fond.** La génération peut durer une minute. L'API répond tout de suite (202), puis le front-end affiche la progression.
- **Échecs isolés.** Si un fichier échoue (sortie invalide), les autres continuent. Si l'erreur est globale (clé absente, quota atteint), la génération s'arrête avec un message clair.

## 3. Module 2 : chatbot web intégré (RAG)

1. La question est filtrée par `sanitize()`, car un utilisateur peut y coller un secret.
2. L'algorithme **BM25** cherche les 6 extraits les plus pertinents parmi le code, la documentation générée et le README. Les identifiants `camelCase` et `snake_case` sont découpés pour mieux correspondre.
3. **Si aucun extrait n'est pertinent, l'API n'est pas appelée.** On économise le quota et on évite une réponse inventée.
4. Le prompt contient les extraits, les 6 derniers messages et la question. Le LLM répond en JSON `{answer, sources, found}`.
5. Seules les sources réellement fournies au LLM sont conservées. L'échange est enregistré dans la table `messages`.

Le widget (`/widget.js`) injecte un bouton et une iframe vers `/embed/:id`. Le chatbot est réservé au propriétaire tant que celui-ci ne rend pas le widget public.

## 4. Modèle de données (SQLite)

```mermaid
erDiagram
  users ||--o{ projects : possède
  projects ||--o{ files : contient
  projects ||--o{ chunks : indexe
  projects ||--o{ messages : conversations
  users { int id PK
    text email UK
    text name
    text password_hash
    text created_at }
  projects { text id PK
    int user_id FK
    text name
    int is_public
    text status
    int progress
    text readme
    text diagram
    text project_doc
    text redactions }
  files { int id PK
    text project_id FK
    text path
    text kind
    text content
    text structure
    text doc
    text doc_markdown }
  chunks { int id PK
    text project_id FK
    text source_type
    text path
    text text }
  messages { int id PK
    text project_id FK
    text session_id
    text role
    text content
    text sources }
```

## 5. API REST

| Méthode | Route | Rôle | Auth |
|---|---|---|---|
| GET | `/api/health` | État du serveur et fournisseur IA configuré | — |
| POST | `/api/auth/register` · `/api/auth/login` | Inscription, connexion (renvoie un JWT) | — |
| GET | `/api/auth/me` | Profil connecté | JWT |
| POST | `/api/projects/upload` · `/api/projects/github` | Import du code et lancement du module 1 | JWT |
| GET | `/api/projects` · `/api/projects/{id}` | Liste des projets, détail et progression | JWT (propriétaire) |
| GET | `/api/projects/{id}/files/{fid}` | Documentation et code filtré d'un fichier | JWT (propriétaire) |
| GET | `/api/projects/{id}/readme` | Téléchargement du README.md | JWT (propriétaire) |
| PATCH | `/api/projects/{id}` | Rendre le widget public ou privé | JWT (propriétaire) |
| POST | `/api/projects/{id}/regenerate` | Relancer la génération | JWT (propriétaire) |
| DELETE | `/api/projects/{id}` | Supprimer un projet | JWT (propriétaire) |
| POST | `/api/chat/{id}` | Question au chatbot (module 2) | propriétaire ou widget public |
| GET | `/api/chat/{id}/history/{session}` | Historique d'une conversation | propriétaire ou widget public |
| GET | `/widget.js` | Script du widget intégrable | — |

## 6. Sécurité et maîtrise des coûts

| Risque | Mesure |
|---|---|
| Fuite de secrets ou de données personnelles vers le LLM | `sanitizer.py` (13 types de motifs + affectations `password=`…). Fichiers `.env`, `*.pem`, `id_rsa` ignorés. Seul le code filtré est stocké. |
| Injection de prompt cachée dans le code importé | Le code est placé entre balises `<code>` et le prompt système précise que c'est une donnée à ignorer en tant qu'instruction |
| Hallucinations | Analyse statique servant de référence, `found=false` autorisé, sources vérifiées, température 0,2 |
| XSS via la sortie du LLM | Markdown affiché sans HTML brut, Mermaid en `securityLevel: strict` |
| Archive malveillante | Protection zip slip et zip bomb, limites de taille et de nombre de fichiers |
| Accès aux projets d'autrui | JWT + contrôle du propriétaire (404 si ce n'est pas le sien) |
| Mots de passe | PBKDF2-SHA256 (310 000 itérations, sel aléatoire) |
| Consommation de l'API | 15 fichiers et 5 000 caractères par fichier (réglables) au maximum, 20 questions par minute, pas d'appel si le RAG ne trouve rien |
| Panne ou lenteur du fournisseur | Délai maximal par appel, 2 relances avec backoff, prise en compte de `Retry-After`, erreurs HTTP explicites |

## 7. Tests et intégration continue

- **45 tests pytest**, avec un LLM simulé et des transports HTTP simulés (`httpx.MockTransport`) pour reproduire les erreurs du fournisseur.
- **GitHub Actions** exécute les tests du back-end et compile le front-end à chaque push.
