import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";

export default function AuthPage({ mode }) {
  const { user, authenticate } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const isRegister = mode === "register";

  if (user) return <Navigate to="/" replace />;

  const update = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const payload = isRegister ? form : { email: form.email, password: form.password };
      await authenticate(isRegister ? "register" : "login", payload);
      navigate("/");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-intro">
        <h1>📘 DocBot</h1>
        <p>Importez votre code : l'IA génère sa documentation et un assistant répond à vos questions sur le projet.</p>
        <ul>
          <li>📄 Documentation automatique (README, fichiers, fonctions)</li>
          <li>🧭 Diagramme d'architecture</li>
          <li>💬 Chatbot intégrable dans n'importe quel site</li>
          <li>🔒 Secrets retirés avant tout envoi à l'IA</li>
        </ul>
      </div>
      <form className="card auth-card" onSubmit={submit}>
        <h2>{isRegister ? "Créer un compte" : "Connexion"}</h2>
        {isRegister && (
          <label>Nom<input value={form.name} onChange={update("name")} required minLength={2} maxLength={80} autoComplete="name" /></label>
        )}
        <label>E-mail<input type="email" value={form.email} onChange={update("email")} required autoComplete="email" /></label>
        <label>Mot de passe
          <input type="password" value={form.password} onChange={update("password")} required
                 minLength={isRegister ? 8 : 1} autoComplete={isRegister ? "new-password" : "current-password"} />
        </label>
        {isRegister && <small className="muted">8 caractères minimum.</small>}
        {error && <div className="alert error">{error}</div>}
        <button className="btn primary block" disabled={loading}>{loading ? "…" : isRegister ? "Créer mon compte" : "Se connecter"}</button>
        <p className="muted center">
          {isRegister ? <>Déjà inscrit ? <Link to="/connexion">Se connecter</Link></> : <>Pas de compte ? <Link to="/inscription">Créer un compte</Link></>}
        </p>
      </form>
    </div>
  );
}
