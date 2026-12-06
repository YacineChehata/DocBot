import { useEffect, useRef, useState } from "react";
import { api, storage } from "../api.js";
import Markdown from "./Markdown.jsx";

const SUGGESTIONS = [
  "Quelle est l'architecture du projet ?",
  "Comment lancer le projet ?",
  "Quels sont les fichiers principaux ?",
];

function sessionFor(projectId) {
  const key = `docbot_session_${projectId}`;
  let id = storage.get(key);
  if (!id) {
    id = (crypto.randomUUID?.() || Math.random().toString(36).slice(2) + Date.now().toString(36)).replace(/[^\w-]/g, "");
    storage.set(key, id);
  }
  return id;
}

export default function ChatPanel({ projectId, projectName, onClose, compact }) {
  const [sessionId] = useState(() => sessionFor(projectId));
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const listRef = useRef(null);

  useEffect(() => {
    api(`/api/chat/${projectId}/history/${sessionId}`).then(setMessages).catch(() => {});
  }, [projectId, sessionId]);

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, loading]);

  async function send(text) {
    const question = text.trim();
    if (!question || loading) return;
    setInput("");
    setError("");
    setMessages((m) => [...m, { role: "user", content: question }]);
    setLoading(true);
    try {
      const r = await api(`/api/chat/${projectId}`, { method: "POST", body: { question, session_id: sessionId } });
      setMessages((m) => [...m, { role: "assistant", content: r.answer, sources: r.sources, redacted: r.redacted }]);
    } catch (e) {
      setError(e.message);
      setMessages((m) => m.slice(0, -1));
      setInput(question);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className={`chat-panel ${compact ? "compact" : ""}`}>
      <header className="chat-header">
        <div>
          <strong>DocBot</strong>
          <span>Assistant · {projectName}</span>
        </div>
        {onClose && <button className="icon-btn light" onClick={onClose} aria-label="Fermer">✕</button>}
      </header>

      <div className="chat-messages" ref={listRef}>
        {messages.length === 0 && (
          <div className="chat-empty">
            <p>Posez une question sur le code ou la documentation de ce projet.</p>
            {SUGGESTIONS.map((s) => (
              <button key={s} className="chip" onClick={() => send(s)}>{s}</button>
            ))}
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`bubble ${m.role}`}>
            {m.role === "assistant" ? <Markdown>{m.content}</Markdown> : <p>{m.content}</p>}
            {m.redacted > 0 && <small className="note">🔒 {m.redacted} donnée(s) sensible(s) retirée(s) de votre question avant envoi à l'IA.</small>}
            {m.sources?.length > 0 && (
              <div className="sources">
                {m.sources.map((s) => <span key={s.path} className="source" title={s.excerpt}>📄 {s.path}</span>)}
              </div>
            )}
          </div>
        ))}
        {loading && <div className="bubble assistant typing"><span /><span /><span /></div>}
      </div>

      {error && <div className="chat-error">⚠️ {error}</div>}

      <form className="chat-input" onSubmit={(e) => { e.preventDefault(); send(input); }}>
        <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Votre question…" maxLength={1000} disabled={loading} />
        <button className="btn primary" disabled={loading || !input.trim()}>Envoyer</button>
      </form>
    </div>
  );
}
