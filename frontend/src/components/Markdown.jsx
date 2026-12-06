import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import Mermaid from "./Mermaid.jsx";

// Le HTML brut éventuellement produit par le LLM n'est PAS interprété (react-markdown l'ignore) :
// protection contre l'injection de scripts (XSS) dans la sortie de l'IA.
export default function Markdown({ children }) {
  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          code({ className, children, ...props }) {
            const lang = /language-(\w+)/.exec(className || "")?.[1];
            if (lang === "mermaid") return <Mermaid chart={String(children).trim()} />;
            return <code className={className} {...props}>{children}</code>;
          },
          pre({ children }) {
            const child = Array.isArray(children) ? children[0] : children;
            if (child?.props?.className?.includes("language-mermaid")) {
              return <Mermaid chart={String(child.props.children).trim()} />;
            }
            return <pre>{children}</pre>;
          },
          a({ href, children }) {
            return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
          },
        }}
      >
        {children || ""}
      </ReactMarkdown>
    </div>
  );
}
