import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api.js";
import ChatPanel from "../components/ChatPanel.jsx";
import Header from "../components/Header.jsx";
import Markdown from "../components/Markdown.jsx";
import Mermaid from "../components/Mermaid.jsx";

const REDACTION_LABELS = { SECRET: "secret(s)", EMAIL: "e-mail(s)", IP: "adresse(s) IP", PHONE: "téléphone(s)" };

export default function ProjectPage() {
  const { id } = useParams();
  const [project, setProject] = useState(null);
  const [error, setError] = useState("");
  const [view, setView] = useState({ type: "overview" });
  const [fileDetail, setFileDetail] = useState(null);
  const [showCode, setShowCode] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [filter, setFilter] = useState("");

  const load = () => api(`/api/projects/${id}`).then(setProject).catch((e) => setError(e.message));

  useEffect(() => { load(); }, [id]);

  // Suivi de la génération en arrière-plan.
  useEffect(() => {
    if (!project || !["pending", "processing"].includes(project.status)) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [project?.status]);

  useEffect(() => {
    if (view.type !== "file") return;
    setFileDetail(null);
    setShowCode(false);
    api(`/api/projects/${id}/files/${view.fileId}`).then(setFileDetail).catch((e) => setError(e.message));
  }, [view, id]);

  const codeFiles = useMemo(
    () => (project?.files || []).filter((f) => f.kind === "code" && f.path.toLowerCase().includes(filter.toLowerCase())),
    [project, filter]
  );

  async function downloadReadme() {
    try {
      const res = await api(`/api/projects/${id}/readme`, { raw: true });
      const url = URL.createObjectURL(await res.blob());
      Object.assign(document.createElement("a"), { href: url, download: "README.md" }).click();
      URL.revokeObjectURL(url);
    } catch (e) { setError(e.message); }
  }

  async function regenerate() {
    try { await api(`/api/projects/${id}/regenerate`, { method: "POST" }); load(); } catch (e) { setError(e.message); }
  }

  async function togglePublic() {
    try {
      await api(`/api/projects/${id}`, { method: "PATCH", body: { is_public: !project.is_public } });
      load();
    } catch (e) { setError(e.message); }
  }

  if (error && !project) return <><Header /><main className="container"><div className="alert error">{error}</div><Link to="/">← Retour</Link></main></>;
  if (!project) return <><Header /><div className="center-page"><div className="spinner" /></div></>;

  const busy = ["pending", "processing"].includes(project.status);
  const done = project.status === "done";
  const redactions = Object.entries(project.redactions || {});
  const origin = window.location.origin;
  const snippet = `<script src="${origin}/widget.js" data-project="${project.id}" defer></script>`;

  return (
    <>
      <Header />
      <div className="project-layout">
        <aside className="sidebar">
          <Link to="/" className="back">← Mes projets</Link>
          <h2 title={project.name}>{project.name}</h2>
          <nav>
            <button className={view.type === "overview" ? "active" : ""} onClick={() => setView({ type: "overview" })}>📖 Vue d'ensemble</button>
            <button className={view.type === "architecture" ? "active" : ""} onClick={() => setView({ type: "architecture" })}>🧭 Architecture</button>
            <button className={view.type === "integration" ? "active" : ""} onClick={() => setView({ type: "integration" })}>🔌 Intégrer le chatbot</button>
          </nav>
          <h3>Fichiers ({project.files.filter((f) => f.kind === "code").length})</h3>
          <input className="filter" placeholder="Filtrer…" value={filter} onChange={(e) => setFilter(e.target.value)} />
          <nav className="file-list">
            {codeFiles.map((f) => (
              <button key={f.id} className={view.fileId === f.id ? "active" : ""} onClick={() => setView({ type: "file", fileId: f.id })} title={f.path}>
                <span className={`dot ${f.doc_status}`} />{f.path}
              </button>
            ))}
          </nav>
        </aside>

        <main className="content">
          {error && <div className="alert error">{error}</div>}

          {busy && (
            <div className="card progress-card">
              <strong>Génération de la documentation par l'IA…</strong>
              <div className="progress"><div style={{ width: `${project.progress}%` }} /></div>
              <span className="muted small">{project.step || "En attente"} · {project.progress}%</span>
            </div>
          )}
          {project.status === "error" && (
            <div className="alert error">
              <strong>La génération a échoué :</strong> {project.error}
              <div><button className="btn small" onClick={regenerate}>Réessayer</button></div>
            </div>
          )}
          {done && project.error && <div className="alert warn">⚠️ {project.error}</div>}

          {view.type === "overview" && (
            <>
              <div className="toolbar">
                {done && <button className="btn" onClick={downloadReadme}>⬇ Télécharger README.md</button>}
                {!busy && <button className="btn ghost" onClick={regenerate}>↻ Régénérer</button>}
                {project.llm && <span className="muted small">Généré avec {project.llm.provider} · {project.llm.model}</span>}
              </div>
              {redactions.length > 0 && (
                <div className="alert info">
                  🔒 Données sensibles retirées avant envoi à l'IA :{" "}
                  {redactions.map(([k, n]) => `${n} ${REDACTION_LABELS[k] || k.toLowerCase().replace(/_/g, " ")}`).join(", ")}.
                </div>
              )}
              {project.readme ? <article className="card doc"><Markdown>{project.readme}</Markdown></article>
                : !busy && project.status !== "error" && <p className="muted">Documentation non disponible.</p>}
            </>
          )}

          {view.type === "architecture" && (
            <article className="card doc">
              <h1>Architecture</h1>
              <p className="muted">Dépendances entre les fichiers, déduites des imports réels du code (analyse statique, sans IA).</p>
              {project.diagram ? <Mermaid chart={project.diagram} /> : <p className="muted">Diagramme en cours de génération…</p>}
              {project.project_doc?.architecture && <><h2>Organisation</h2><p>{project.project_doc.architecture}</p></>}
            </article>
          )}

          {view.type === "integration" && (
            <article className="card doc">
              <h1>Intégrer le chatbot dans un site</h1>
              <p>Le chatbot de ce projet peut être ajouté comme widget à n'importe quelle application web existante (site du projet, intranet, portail de documentation).</p>
              <label className="switch">
                <input type="checkbox" checked={!!project.is_public} onChange={togglePublic} />
                <span>Rendre le widget public (accessible sans connexion)</span>
              </label>
              <p className="muted small">Tant que le widget n'est pas public, seul vous pouvez l'utiliser.</p>
              <h2>Code à copier avant &lt;/body&gt;</h2>
              <pre className="snippet">{snippet}</pre>
              <button className="btn" onClick={() => navigator.clipboard?.writeText(snippet)}>Copier</button>
              <p className="muted small">Option : <code>data-color="#4f46e5"</code> pour changer la couleur du bouton.</p>
            </article>
          )}

          {view.type === "file" && (
            fileDetail ? (
              <article className="card doc">
                <div className="toolbar">
                  <button className={`btn small ${!showCode ? "primary" : ""}`} onClick={() => setShowCode(false)}>Documentation</button>
                  <button className={`btn small ${showCode ? "primary" : ""}`} onClick={() => setShowCode(true)}>Code (filtré)</button>
                </div>
                {showCode ? <pre className="code-view">{fileDetail.content}</pre> : <Markdown>{fileDetail.doc_markdown || "*Documentation en cours de génération…*"}</Markdown>}
              </article>
            ) : <div className="spinner" />
          )}
        </main>
      </div>

      {done && (
        chatOpen ? (
          <div className="chat-float"><ChatPanel projectId={project.id} projectName={project.name} onClose={() => setChatOpen(false)} /></div>
        ) : (
          <button className="chat-fab" onClick={() => setChatOpen(true)} aria-label="Ouvrir le chatbot">💬</button>
        )
      )}
    </>
  );
}
