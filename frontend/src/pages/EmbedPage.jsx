import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api.js";
import ChatPanel from "../components/ChatPanel.jsx";

// Page chargée dans l'iframe du widget (widget.js) : uniquement le chatbot.
export default function EmbedPage() {
  const { id } = useParams();
  const [info, setInfo] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    document.body.classList.add("embed");
    api(`/api/chat/${id}/info`).then(setInfo).catch((e) => setError(e.message));
    return () => document.body.classList.remove("embed");
  }, [id]);

  if (error) return <div className="embed-error">⚠️ {error}</div>;
  if (!info) return <div className="center-page"><div className="spinner" /></div>;
  if (info.status !== "done") return <div className="embed-error">La documentation de ce projet est en cours de génération.</div>;
  return <ChatPanel projectId={info.id} projectName={info.name} compact />;
}
