import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api.js";
import Header from "../components/Header.jsx";

const STATUS = { pending: "En attente", processing: "En cours", done: "Prêt", error: "Erreur" };

export default function Dashboard() {
  const navigate = useNavigate();
  const [projects, setProjects] = useState(null);
  const [tab, setTab] = useState("zip");
  const [github, setGithub] = useState("");
  const [name, setName] = useState("");
  const [files, setFiles] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const fileInput = useRef(null);

  const load = () => api("/api/projects").then(setProjects).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function submit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      let created;
      if (tab === "github") {
        created = await api("/api/projects/github", { method: "POST", body: { url: github.trim(), name: name || null } });
      } else {
        if (!files.length) throw new Error("Sélectionnez une archive .zip ou des fichiers.");
        const form = new FormData();
        // Pour un dossier, on conserve le chemin relatif (webkitRelativePath).
        files.forEach((f) => form.append("files", f, f.webkitRelativePath || f.name));
        if (name) form.append("name", name);
        created = await api("/api/projects/upload", { method: "POST", form });
      }
      navigate(`/projets/${created.id}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function remove(p) {
    if (!window.confirm(`Supprimer le projet « ${p.name} » et sa documentation ?`)) return;
    try { await api(`/api/projects/${p.id}`, { method: "DELETE" }); load(); } catch (e) { setError(e.message); }
  }

  return (
    <>
      <Header />
      <main className="container">
        <section className="card import-card">
          <h1>Documenter un projet</h1>
          <p className="muted">L'IA analyse votre code, génère la documentation, puis un chatbot répond aux questions sur le projet.</p>

          <div className="tabs">
            <button className={tab === "zip" ? "active" : ""} onClick={() => { setTab("zip"); setFiles([]); }}>Archive .zip</button>
            <button className={tab === "folder" ? "active" : ""} onClick={() => { setTab("folder"); setFiles([]); }}>Dossier</button>
            <button className={tab === "github" ? "active" : ""} onClick={() => setTab("github")}>Dépôt GitHub</button>
          </div>

          <form onSubmit={submit} className="import-form">
            {tab === "github" ? (
              <label>URL du dépôt public
                <input value={github} onChange={(e) => setGithub(e.target.value)} placeholder="https://github.com/utilisateur/depot" required />
              </label>
            ) : (
              <div className="dropzone" onClick={() => fileInput.current?.click()}>
                <input
                  ref={fileInput}
                  type="file"
                  hidden
                  accept={tab === "zip" ? ".zip" : undefined}
                  multiple={tab === "folder"}
                  {...(tab === "folder" ? { webkitdirectory: "", directory: "" } : {})}
                  onChange={(e) => setFiles([...e.target.files])}
                />
                {files.length ? (
                  <strong>{files.length === 1 ? files[0].name : `${files.length} fichiers sélectionnés`}</strong>
                ) : (
                  <span>{tab === "zip" ? "Cliquez pour choisir une archive .zip (20 Mo max.)" : "Cliquez pour choisir le dossier du projet"}</span>
                )}
              </div>
            )}
            <label>Nom du projet (facultatif)
              <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} placeholder="Déduit automatiquement" />
            </label>
            <p className="muted small">🔒 Les fichiers .env, les clés privées et les dossiers node_modules sont ignorés. Clés API, mots de passe, e-mails et IP sont retirés du code avant envoi à l'IA.</p>
            {error && <div className="alert error">{error}</div>}
            <button className="btn primary" disabled={loading}>{loading ? "Import en cours…" : "Générer la documentation"}</button>
          </form>
        </section>

        <section>
          <h2>Mes projets</h2>
          {projects === null ? <div className="spinner" /> : projects.length === 0 ? (
            <p className="muted">Aucun projet pour l'instant.</p>
          ) : (
            <div className="project-grid">
              {projects.map((p) => (
                <div key={p.id} className="card project-card">
                  <Link to={`/projets/${p.id}`}>
                    <h3>{p.name}</h3>
                    <p className="muted small">{p.code_files} fichier(s) de code · {new Date(p.created_at).toLocaleDateString("fr-FR")}</p>
                    <span className={`status ${p.status}`}>{STATUS[p.status]}{p.status === "processing" ? ` ${p.progress}%` : ""}</span>
                    {p.is_public ? <span className="status public">Widget public</span> : null}
                  </Link>
                  <button className="icon-btn" onClick={() => remove(p)} aria-label="Supprimer" title="Supprimer">🗑</button>
                </div>
              ))}
            </div>
          )}
        </section>
      </main>
    </>
  );
}
