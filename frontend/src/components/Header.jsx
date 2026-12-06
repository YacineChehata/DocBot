import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";

export default function Header() {
  const { user, logout } = useAuth();
  const [health, setHealth] = useState(null);

  useEffect(() => { api("/api/health").then(setHealth).catch(() => setHealth({ status: "down" })); }, []);

  return (
    <header className="topbar">
      <Link to="/" className="brand">📘 DocBot</Link>
      <div className="topbar-right">
        {health && (
          <span className={`llm-badge ${health.status !== "ok" ? "bad" : health.llm_configured ? "ok" : "warn"}`}
                title="Fournisseur IA configuré côté serveur">
            {health.status !== "ok" ? "API hors ligne" : `IA : ${health.provider} · ${health.model}`}
            {health.status === "ok" && !health.llm_configured && " (clé manquante)"}
          </span>
        )}
        {user && <span className="user-name">{user.name}</span>}
        {user && <button className="btn ghost small" onClick={logout}>Déconnexion</button>}
      </div>
    </header>
  );
}
