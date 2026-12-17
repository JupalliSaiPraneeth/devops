import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ShieldCheck, Lock, User } from "lucide-react";
import api from "../services/api";

const DEMO_ACCOUNTS = [
  { label: "Admin", username: "admin", password: "admin123", note: "Full control" },
  { label: "DevOps", username: "devops", password: "devops123", note: "Approve & prod" },
  { label: "Developer", username: "developer", password: "dev123", note: "Dev/Test + Prod PR" },
  { label: "Viewer", username: "viewer", password: "viewer123", note: "Read-only" },
];

export default function LoginPage({ onLogin }) {
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("admin123");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api.post("/auth/login", { username, password });
      localStorage.setItem("cfg_token", res.data.access_token);
      localStorage.setItem("cfg_user", JSON.stringify(res.data.user));
      onLogin(res.data.user);
      navigate("/");
    } catch (err) {
      setError(err.response?.data?.detail || "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-shell">
      <div className="login-card">
        <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 18 }}>
          <div
            style={{
              width: 42,
              height: 42,
              borderRadius: 10,
              background: "rgba(59,130,246,0.18)",
              display: "grid",
              placeItems: "center",
              color: "#60a5fa",
            }}
          >
            <ShieldCheck size={24} />
          </div>
          <div>
            <h1 style={{ margin: 0, fontSize: 20 }}>ConfigGuard</h1>
            <div style={{ fontSize: 12, color: "var(--muted)" }}>
              DevOps Configuration Management Platform
            </div>
          </div>
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div>
            <label style={{ fontSize: 12, color: "var(--muted)", display: "block", marginBottom: 6 }}>
              Username
            </label>
            <div style={{ position: "relative" }}>
              <User
                size={15}
                style={{ position: "absolute", left: 11, top: 11, color: "var(--muted)" }}
              />
              <input
                className="input"
                style={{ width: "100%", paddingLeft: 34 }}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
              />
            </div>
          </div>

          <div>
            <label style={{ fontSize: 12, color: "var(--muted)", display: "block", marginBottom: 6 }}>
              Password
            </label>
            <div style={{ position: "relative" }}>
              <Lock
                size={15}
                style={{ position: "absolute", left: 11, top: 11, color: "var(--muted)" }}
              />
              <input
                className="input"
                type="password"
                style={{ width: "100%", paddingLeft: 34 }}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
          </div>

          <button className="btn btn-primary" style={{ justifyContent: "center", marginTop: 4 }} disabled={loading}>
            {loading ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <div style={{ marginTop: 22, paddingTop: 16, borderTop: "1px solid var(--border)" }}>
          <div style={{ fontSize: 12, color: "var(--muted)", marginBottom: 8 }}>
            Quick-fill demo RBAC roles:
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.username}
                type="button"
                className="btn btn-secondary"
                style={{ justifyContent: "space-between", fontSize: 12, padding: "7px 10px" }}
                onClick={() => {
                  setUsername(acc.username);
                  setPassword(acc.password);
                }}
              >
                <span>{acc.label}</span>
                <span style={{ color: "var(--muted)", fontWeight: 400 }}>{acc.note}</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
