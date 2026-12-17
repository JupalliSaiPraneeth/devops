import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Plus, RefreshCw, CheckCircle2, AlertTriangle, Layers, GitCommit } from "lucide-react";
import api from "../services/api";

export default function DashboardPage({ user }) {
  const [stats, setStats] = useState(null);
  const [apps, setApps] = useState([]);
  const [envs, setEnvs] = useState([]);
  const [newAppName, setNewAppName] = useState("");
  const [newAppDesc, setNewAppDesc] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const loadData = async () => {
    try {
      const [statsRes, appsRes, envsRes] = await Promise.all([
        api.get("/dashboard/stats"),
        api.get("/applications"),
        api.get("/environments"),
      ]);
      setStats(statsRes.data);
      setApps(appsRes.data);
      setEnvs(envsRes.data);
    } catch (e) {
      setErr(e.response?.data?.detail || "Failed to load dashboard metrics");
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleCreateApp = async (e) => {
    e.preventDefault();
    setMsg("");
    setErr("");
    try {
      await api.post("/applications", { name: newAppName, description: newAppDesc });
      setNewAppName("");
      setNewAppDesc("");
      setMsg("Application registered successfully.");
      await loadData();
    } catch (error) {
      setErr(error.response?.data?.detail || "Could not create application");
    }
  };

  const totalValidations = (stats?.validations_passed || 0) + (stats?.validations_failed || 0);
  const passRate = totalValidations > 0 ? Math.round((stats.validations_passed / totalValidations) * 100) : 100;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Configuration Control Plane</h1>
          <p className="page-subtitle">
            Centralized YAML governance, 3-layer validation, drift analytics & audit telemetry
          </p>
        </div>
        <button className="btn btn-secondary" onClick={loadData}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {err && <div className="alert alert-error">{err}</div>}
      {msg && <div className="alert alert-success">{msg}</div>}

      {stats && (
        <>
          <div className="grid-4">
            <div className="card">
              <div className="kpi-label">Applications / Envs</div>
              <div className="kpi-value">
                {stats.total_applications} <span style={{ fontSize: 16, color: "var(--muted)" }}>/ {stats.total_environments}</span>
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 6 }}>
                {stats.total_configurations} active config artifacts
              </div>
            </div>

            <div className="card">
              <div className="kpi-label">Tracked Versions</div>
              <div className="kpi-value" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <GitCommit size={22} color="#60a5fa" /> {stats.total_versions}
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 6 }}>
                SHA-256 + Git backed snapshots
              </div>
            </div>

            <div className="card">
              <div className="kpi-label">Validation Health</div>
              <div className="kpi-value" style={{ color: "var(--success)" }}>
                {passRate}%
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 6 }}>
                {stats.validations_passed} passed · {stats.validations_failed} blocked
              </div>
            </div>

            <div className="card">
              <div className="kpi-label">Pending Prod Approvals</div>
              <div
                className="kpi-value"
                style={{ color: stats.pending_approvals > 0 ? "var(--warning)" : "var(--text)" }}
              >
                {stats.pending_approvals}
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 6 }}>
                Protected environment gate
              </div>
            </div>
          </div>

          <div className="grid-2" style={{ marginBottom: 22 }}>
            <div className="card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
                <h3 style={{ margin: 0, fontSize: 16 }}>Managed Applications</h3>
                <Link to="/editor" className="btn btn-primary" style={{ padding: "6px 12px" }}>
                  Open YAML Editor
                </Link>
              </div>
              <table className="table">
                <thead>
                  <tr>
                    <th>Application</th>
                    <th>Description</th>
                  </tr>
                </thead>
                <tbody>
                  {apps.map((a) => (
                    <tr key={a.id}>
                      <td>
                        <strong>{a.name}</strong>
                      </td>
                      <td style={{ color: "var(--muted)" }}>{a.description || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {user?.role !== "viewer" && (
                <form
                  onSubmit={handleCreateApp}
                  style={{ display: "flex", gap: 8, marginTop: 14, flexWrap: "wrap" }}
                >
                  <input
                    className="input"
                    placeholder="New app slug (e.g. billing)"
                    value={newAppName}
                    onChange={(e) => setNewAppName(e.target.value)}
                    required
                  />
                  <input
                    className="input"
                    style={{ flex: 1 }}
                    placeholder="Description"
                    value={newAppDesc}
                    onChange={(e) => setNewAppDesc(e.target.value)}
                  />
                  <button className="btn btn-secondary" type="submit">
                    <Plus size={14} /> Add App
                  </button>
                </form>
              )}
            </div>

            <div className="card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
                <h3 style={{ margin: 0, fontSize: 16 }}>Environments & Protection</h3>
                <Link to="/drift" className="btn btn-secondary" style={{ padding: "6px 12px" }}>
                  <Layers size={14} /> Compare Drift
                </Link>
              </div>
              <table className="table">
                <thead>
                  <tr>
                    <th>Environment</th>
                    <th>Protection</th>
                    <th>Purpose</th>
                  </tr>
                </thead>
                <tbody>
                  {envs.map((env) => (
                    <tr key={env.id}>
                      <td>
                        <strong>{env.name}</strong>
                      </td>
                      <td>
                        {env.is_protected ? (
                          <span className="badge badge-warning">Protected</span>
                        ) : (
                          <span className="badge badge-info">Standard</span>
                        )}
                      </td>
                      <td style={{ color: "var(--muted)" }}>{env.description}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h3 style={{ margin: 0, fontSize: 16 }}>Recent Audit Activity</h3>
              <Link to="/history" style={{ fontSize: 13, color: "#60a5fa" }}>
                View full audit & versions →
              </Link>
            </div>
            <table className="table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>User</th>
                  <th>Action</th>
                  <th>Details</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {stats.recent_audit_logs.map((log) => (
                  <tr key={log.id}>
                    <td style={{ color: "var(--muted)", whiteSpace: "nowrap" }}>
                      {new Date(log.created_at).toLocaleString()}
                    </td>
                    <td>{log.username}</td>
                    <td>
                      <code>{log.action}</code>
                    </td>
                    <td style={{ color: "var(--muted)" }}>{log.details}</td>
                    <td>
                      {log.status === "success" ? (
                        <span className="badge badge-success">
                          <CheckCircle2 size={11} /> {log.status}
                        </span>
                      ) : (
                        <span className="badge badge-danger">
                          <AlertTriangle size={11} /> {log.status}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
