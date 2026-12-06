import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth.jsx";
import AuthPage from "./pages/AuthPage.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import ProjectPage from "./pages/ProjectPage.jsx";
import EmbedPage from "./pages/EmbedPage.jsx";
import "./styles.css";

function Protected({ children }) {
  const { user, ready } = useAuth();
  if (!ready) return <div className="center-page"><div className="spinner" /></div>;
  return user ? children : <Navigate to="/connexion" replace />;
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/connexion" element={<AuthPage mode="login" />} />
          <Route path="/inscription" element={<AuthPage mode="register" />} />
          <Route path="/embed/:id" element={<EmbedPage />} />
          <Route path="/" element={<Protected><Dashboard /></Protected>} />
          <Route path="/projets/:id/*" element={<Protected><ProjectPage /></Protected>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>
);
