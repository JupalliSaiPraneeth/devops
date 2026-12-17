import React, { useEffect, useState } from "react";
import { DiffEditor } from "@monaco-editor/react";
import { GitCompare, AlertTriangle, CheckCircle2 } from "lucide-react";
import api from "../services/api";

export default function DriftPage() {
  const [apps, setApps] = useState([]);
  const [envs, setEnvs] = useState([]);
  const [appId, setAppId] = useState("");
  const [sourceEnv, setSourceEnv] = useState("development");
  const [targetEnv, setTargetEnv] = useState("production");
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api.get("/applications"), api.get("/environments")]).then(([aRes, eRes]) => {
      setApps(aRes.data);
      setEnvs(eRes.data);
      if (aRes.data.length > 0) setAppId(String(aRes.data[0].id));
    });
  }, []);

  const runComparison = async () => {
    if (!appId) return;
    setError("");
    try {
      const res = await api.get("/drift/compare", {
        params: { application_id: appId, source_env: sourceEnv, target_env: targetEnv },
      });
      setReport(res.data);
    } catch (e) {
      setReport(null);
      setError(e.response?.data?.detail || "Drift comparison failed");
    }
  };

  useEffect(() => {
    if (appId) runComparison();
  }, [appId, sourceEnv, targetEnv]);

  const badgeForClass = (cls) => {
    if (cls === "intentional_override") return "badge-info";
    if (cls === "unintended_drift") return "badge-warning";
    return "badge-danger";
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Environment Drift Detection</h1>
          <p className="page-subtitle">
            Distinguish intentional environment overrides from unintended or critical configuration drift
          </p>
        </div>

        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <select className="select" value={appId} onChange={(e) => setAppId(e.target.value)}>
            {apps.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
          <select className="select" value={sourceEnv} onChange={(e) => setSourceEnv(e.target.value)}>
            {envs.map((env) => (
              <option key={env.id} value={env.name}>
                Source: {env.name}
              </option>
            ))}
          </select>
          <span style={{ color: "var(--muted)" }}>→</span>
          <select className="select" value={targetEnv} onChange={(e) => setTargetEnv(e.target.value)}>
            {envs.map((env) => (
              <option key={env.id} value={env.name}>
                Target: {env.name}
              </option>
            ))}
          </select>
          <button className="btn btn-primary" onClick={runComparison}>
            <GitCompare size={14} /> Compare
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {report && (
        <>
          <div className="grid-4">
            <div className="card">
              <div className="kpi-label">Drift Status</div>
              <div style={{ marginTop: 6 }}>
                {report.drift_detected ? (
                  <span className="badge badge-warning">
                    <AlertTriangle size={12} /> Drift Detected
                  </span>
                ) : (
                  <span className="badge badge-success">
                    <CheckCircle2 size={12} /> Policy Aligned
                  </span>
                )}
              </div>
            </div>
            <div className="card">
              <div className="kpi-label">Intentional Overrides</div>
              <div className="kpi-value" style={{ color: "#60a5fa" }}>{report.intentional_overrides}</div>
            </div>
            <div className="card">
              <div className="kpi-label">Unintended Drift</div>
              <div className="kpi-value" style={{ color: "var(--warning)" }}>{report.unintended_drift_count}</div>
            </div>
            <div className="card">
              <div className="kpi-label">Critical Drift</div>
              <div className="kpi-value" style={{ color: "var(--danger)" }}>{report.critical_drift_count}</div>
            </div>
          </div>

          <div className="card" style={{ marginBottom: 18 }}>
            <h3 style={{ marginTop: 0, fontSize: 16 }}>
              Side-by-Side Diff ({report.source_environment} vs {report.target_environment})
            </h3>
            <div style={{ border: "1px solid var(--border)", borderRadius: 8, overflow: "hidden" }}>
              <DiffEditor
                height="320px"
                language="yaml"
                theme="vs-dark"
                original={report.source_yaml}
                modified={report.target_yaml}
                options={{ readOnly: true, minimap: { enabled: false }, fontSize: 12 }}
              />
            </div>
          </div>

          <div className="card">
            <h3 style={{ marginTop: 0, fontSize: 16 }}>Policy Classification Breakdown</h3>
            <table className="table">
              <thead>
                <tr>
                  <th>Path</th>
                  <th>Classification</th>
                  <th>{report.source_environment}</th>
                  <th>{report.target_environment}</th>
                  <th>Policy Explanation</th>
                </tr>
              </thead>
              <tbody>
                {report.items.map((item, idx) => (
                  <tr key={idx}>
                    <td>
                      <code>{item.path}</code>
                    </td>
                    <td>
                      <span className={`badge ${badgeForClass(item.classification)}`}>
                        {item.classification.replace("_", " ")}
                      </span>
                    </td>
                    <td>
                      <code>{JSON.stringify(item.source_value)}</code>
                    </td>
                    <td>
                      <code>{JSON.stringify(item.target_value)}</code>
                    </td>
                    <td style={{ color: "var(--muted)" }}>{item.reason}</td>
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
