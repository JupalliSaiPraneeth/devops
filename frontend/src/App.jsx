import React, { useState } from "react";
import { BrowserRouter, NavLink, Navigate, Route, Routes } from "react-router-dom";
import {
  LayoutDashboard,
  FileCode2,
  GitCompare,
  History,
  LogOut,
  ShieldCheck,
  Activity,
} from "lucide-react";
import LoginPage from "./pages/LoginPage";
import DashboardPage from "./pages/DashboardPage";
import EditorPage from "./pages/EditorPage";
import DriftPage from "./pages/DriftPage";
import HistoryAuditPage from "./pages/HistoryAuditPage";
import ObservabilityPage from "./pages/ObservabilityPage";

function AppShell({ user, onLogout }) {
  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <ShieldCheck size={24} color="#60a5fa" />
          <div>
            <div className="brand-title">ConfigGuard</div>
            <div className="brand-sub">DevOps Governance</div>
          </div>
        </div>

        <nav className="nav-links">
          <NavLink to="/" end className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            <LayoutDashboard size={17} /> Overview
          </NavLink>
          <NavLink to="/editor" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            <FileCode2 size={17} /> YAML Editor & Validator
          </NavLink>
          <NavLink to="/drift" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            <GitCompare size={17} /> Drift Detection
          </NavLink>
          <NavLink to="/history" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            <History size={17} /> History & Audit
          </NavLink>
          <NavLink to="/observability" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            <Activity size={17} /> Live Observability
          </NavLink>

          <div style={{ marginTop: 18, padding: "0 10px", fontSize: 11, color: "var(--muted)", textTransform: "uppercase" }}>
            Prometheus Endpoint
          </div>
          <a href="/api/metrics" target="_blank" rel="noreferrer" className="nav-link">
            <Activity size={17} /> Raw /metrics Feed ↗
          </a>
        </nav>

        <div className="user-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <strong>{user.username}</strong>
              <div style={{ fontSize: 11, color: "var(--muted)" }}>{user.email}</div>
            </div>
            <span className="badge badge-purple">{user.role}</span>
          </div>
          <button
            className="btn btn-secondary"
            style={{ width: "100%", justifyContent: "center", marginTop: 10 }}
            onClick={onLogout}
          >
            <LogOut size={14} /> Sign Out
          </button>
        </div>
      </aside>

      <main className="main-content">
        <Routes>
          <Route path="/" element={<DashboardPage user={user} />} />
          <Route path="/editor" element={<EditorPage user={user} />} />
          <Route path="/drift" element={<DriftPage />} />
          <Route path="/history" element={<HistoryAuditPage user={user} />} />
          <Route path="/observability" element={<ObservabilityPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem("cfg_user");
    return saved ? JSON.parse(saved) : null;
  });

  const handleLogout = () => {
    localStorage.removeItem("cfg_token");
    localStorage.removeItem("cfg_user");
    setUser(null);
  };

  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/login"
          element={user ? <Navigate to="/" replace /> : <LoginPage onLogin={setUser} />}
        />
        <Route
          path="/*"
          element={user ? <AppShell user={user} onLogout={handleLogout} /> : <Navigate to="/login" replace />}
        />
      </Routes>
    </BrowserRouter>
  );
}
