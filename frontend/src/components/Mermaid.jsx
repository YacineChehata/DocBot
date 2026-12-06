import { useEffect, useId, useState } from "react";

let mermaidPromise = null;
function loadMermaid() {
  // Chargement à la demande : la bibliothèque est lourde.
  mermaidPromise ??= import("mermaid").then(({ default: m }) => {
    m.initialize({ startOnLoad: false, securityLevel: "strict", theme: "neutral", fontFamily: "inherit" });
    return m;
  });
  return mermaidPromise;
}

export default function Mermaid({ chart }) {
  const id = "mmd" + useId().replace(/[^a-zA-Z0-9]/g, "");
  const [svg, setSvg] = useState("");
  const [error, setError] = useState(false);

  useEffect(() => {
    let alive = true;
    setError(false);
    loadMermaid()
      .then((m) => m.render(id, chart))
      .then(({ svg }) => alive && setSvg(svg))
      .catch(() => alive && setError(true));
    return () => { alive = false; };
  }, [chart, id]);

  if (error) return <pre className="mermaid-error">{chart}</pre>;
  if (!svg) return <div className="mermaid-loading">Chargement du diagramme…</div>;
  return <div className="mermaid" dangerouslySetInnerHTML={{ __html: svg }} />;
}
