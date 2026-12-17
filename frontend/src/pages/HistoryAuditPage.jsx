import React, { useEffect, useState } from "react";
import { RotateCcw, History, Shield } from "lucide-react";
import api from "../services/api";

export default function HistoryAuditPage({ user }) {
  const [configs, setConfigs] = useState([]);
  const [selectedConfigId, setSelectedConfigId] = useState("");
  const [versions, setVersions] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const loadConfigsAndLogs = async () => {
    const [cRes, aRes] = await Promise.all([api.get("/configs"), api.get("/audit-logs?limit=40")]);
    setConfigs(cRes.data);
    setAuditLogs(aRes.data);
    if (cRes.data.length > 0) {
      setSelectedConfigId((prev) => prev || String(cRes.data[0].id));
    }
  };

  const loadVersions = async (cfgId) => {
    if (!cfgId) return;
    const vRes = await api.get(`/configs/${cfgId}/versions`);
    setVersions(vRes.data);
  };

  useEffect(() => {
    loadConfigsAndLogs();
  }, []);

  useEffect(() => {
    if (selectedConfigId) loadVersions(selectedConfigId);
  }, [selectedConfigId]);

  const handleRollback = async (versionNumber) => {
    setMsg("");
    setErr("");
    try {
      const res = await api.post(`/configs/${selectedConfigId}/rollback`, {
        target_version: versionNumber,
        reason: `Dashboard rollback to v${versionNumber}`,
      });
      setMsg(`Rolled back to v${versionNumber} (created new active v${res.data.current_version}).`);
      await loadVersions(selectedConfigId);
      await loadConfigsAndLogs();
    } catch (e) {
      setErr(e.response?.data?.detail || "Rollback failed");
    }
  };

  const selectedConfig = configs.find((c) => String(c.id) === selectedConfigId);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Version History & Audit Trail</h1>
          <p className="page-subtitle">
            Immutable SHA-256 + Git commit lineage, one-click rollback, and compliance audit logs
          </p>
        </div>

        <select
          className="select"
          value={selectedConfigId}
          onChange={(e) => setSelectedConfigId(e.target.value)}
        >
          {configs.map((c) => (
            <option key={c.id} value={c.id}>
              {c.application_name} / {c.environment_name} ({c.file_name})
            </option>
          ))}
        </select>
      </div>

      {msg && <div className="alert alert-success">{msg}</div>}
      {err && <div className="alert alert-error">{err}</div>}

      <div className="card" style={{ marginBottom: 22 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
          <History size={17} color="#60a5fa" />
          <h3 style={{ margin: 0, fontSize: 16 }}>
            Version Lineage {selectedConfig ? `— ${selectedConfig.application_name}/${selectedConfig.environment_name}` : ""}
          </h3>
        </div>
        <table className="table">
          <thead>
            <tr>
              <th>Version</th>
              <th>Author</th>
              <th>Description</th>
              <th>Git Commit</th>
              <th>SHA-256</th>
              <th>Timestamp</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {versions.map((v) => (
              <tr key={v.id}>
                <td>
                  <span className={`badge ${v.version_number === selectedConfig?.current_version ? "badge-success" : "badge-info"}`}>
                    v{v.version_number}
                  </span>
                </td>
                <td>{v.created_by_username}</td>
                <td>{v.change_description}</td>
                <td>
                  <code>{v.git_commit_hash || "—"}</code>
                </td>
                <td>
                  <code>{v.content_hash.slice(0, 12)}…</code>
                </td>
                <td style={{ color: "var(--muted)" }}>{new Date(v.created_at).toLocaleString()}</td>
                <td>
                  {user?.role !== "viewer" && v.version_number !== selectedConfig?.current_version ? (
                    <button
                      className="btn btn-secondary"
                      style={{ padding: "5px 10px", fontSize: 12 }}
                      onClick={() => handleRollback(v.version_number)}
                    >
                      <RotateCcw size={12} /> Rollback
                    </button>
                  ) : (
                    <span style={{ fontSize: 12, color: "var(--muted)" }}>
                      {v.version_number === selectedConfig?.current_version ? "Active" : "Read-only"}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
          <Shield size={17} color="#c084fc" />
          <h3 style={{ margin: 0, fontSize: 16 }}>System Audit Log</h3>
        </div>
        <table className="table">
          <thead>
            <tr>
              <th>Timestamp</th>
              <th>User</th>
              <th>Action</th>
              <th>Resource</th>
              <th>Details</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {auditLogs.map((log) => (
              <tr key={log.id}>
                <td style={{ color: "var(--muted)", whiteSpace: "nowrap" }}>
                  {new Date(log.created_at).toLocaleString()}
                </td>
                <td>{log.username}</td>
                <td>
                  <code>{log.action}</code>
                </td>
                <td>
                  {log.resource_type}#{log.resource_id}
                </td>
                <td style={{ color: "var(--muted)" }}>{log.details}</td>
                <td>
                  <span className={`badge ${log.status === "success" ? "badge-success" : "badge-danger"}`}>
                    {log.status}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
