import React, { useEffect, useState } from "react";
import { Activity, RefreshCw, ShieldCheck, AlertTriangle, RotateCcw, GitCompare } from "lucide-react";
import api from "../services/api";

export default function ObservabilityPage() {
  const [summary, setSummary] = useState(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [showRaw, setShowRaw] = useState(false);
  const [err, setErr] = useState("");

  const loadMetrics = async () => {
    try {
      const res = await api.get("/monitoring/summary");
      setSummary(res.data);
      setErr("");
    } catch (e) {
      setErr(e.response?.data?.detail || "Failed to fetch live telemetry");
    }
  };

  useEffect(() => {
    loadMetrics();
  }, []);

  useEffect(() => {
    if (!autoRefresh) return undefined;
    const id = setInterval(loadMetrics, 5000);
    return () => clearInterval(id);
  }, [autoRefresh]);

  const maxEndpointReqs = Math.max(1, ...(summary?.endpoints?.map((e) => e.requests) || [1]));
  const totalVal = (summary?.validations?.passed || 0) + (summary?.validations?.failed || 0);
  const valPassPct = totalVal > 0 ? Math.round((summary.validations.passed / totalVal) * 100) : 100;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Live Observability & Prometheus Telemetry</h1>
          <p className="page-subtitle">
            Real-time metrics collected directly from FastAPI Prometheus counters and histograms (no Docker required)
          </p>
        </div>

        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, color: "var(--muted)" }}>
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
            />
            Auto-refresh (5s)
          </label>
          <button className="btn btn-secondary" onClick={loadMetrics}>
            <RefreshCw size={14} /> Refresh
          </button>
        </div>
      </div>

      {err && <div className="alert alert-error">{err}</div>}

      {summary && (
        <>
          <div className="grid-4">
            <div className="card">
              <div className="kpi-label">Total API Requests</div>
              <div className="kpi-value" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Activity size={22} color="#60a5fa" /> {summary.total_requests}
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 6 }}>
                Error rate: {summary.error_rate_pct}% ({summary.error_requests} 4xx/5xx)
              </div>
            </div>

            <div className="card">
              <div className="kpi-label">Validation Pass Rate</div>
              <div className="kpi-value" style={{ color: "var(--success)" }}>
                {valPassPct}%
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 6 }}>
                {summary.validations.passed} passed · {summary.validations.failed} blocked
              </div>
            </div>

            <div className="card">
              <div className="kpi-label">Drift Checks</div>
              <div className="kpi-value" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <GitCompare size={22} color="#fbbf24" /> {summary.drift_checks.total}
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 6 }}>
                {summary.drift_checks.drift_found} drift alerts · {summary.drift_checks.clean} aligned
              </div>
            </div>

            <div className="card">
              <div className="kpi-label">Saves / Rollbacks</div>
              <div className="kpi-value" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <RotateCcw size={20} color="#c084fc" /> {summary.saves_total} / {summary.rollbacks_total}
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 6 }}>
                Governed config mutations
              </div>
            </div>
          </div>

          <div className="grid-2" style={{ marginBottom: 20 }}>
            <div className="card">
              <h3 style={{ marginTop: 0, fontSize: 16 }}>Validation Failures by Layer</h3>
              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                {["syntax", "schema", "policy"].map((layer) => {
                  const count = summary.validations.by_layer[layer] || 0;
                  const pct = totalVal > 0 ? Math.min(100, Math.round((count / totalVal) * 100)) : 0;
                  return (
                    <div key={layer}>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
                        <span style={{ textTransform: "uppercase", fontWeight: 600 }}>{layer}</span>
                        <span>{count} blocked</span>
                      </div>
                      <div style={{ height: 8, background: "var(--bg)", borderRadius: 999, overflow: "hidden" }}>
                        <div
                          style={{
                            height: "100%",
                            width: `${pct}%`,
                            background: layer === "syntax" ? "#ef4444" : layer === "schema" ? "#f59e0b" : "#a855f7",
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="card">
              <h3 style={{ marginTop: 0, fontSize: 16 }}>Validations by Environment</h3>
              {Object.keys(summary.validations.by_env).length === 0 ? (
                <p style={{ color: "var(--muted)", fontSize: 13 }}>
                  Run a validation in the YAML Editor to populate environment telemetry.
                </p>
              ) : (
                <table className="table">
                  <thead>
                    <tr>
                      <th>Environment</th>
                      <th>Passed</th>
                      <th>Blocked</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(summary.validations.by_env).map(([env, counts]) => (
                      <tr key={env}>
                        <td><strong>{env}</strong></td>
                        <td><span className="badge badge-success"><ShieldCheck size={11} /> {counts.passed || 0}</span></td>
                        <td><span className="badge badge-danger"><AlertTriangle size={11} /> {counts.failed || 0}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>

          <div className="card" style={{ marginBottom: 20 }}>
            <h3 style={{ marginTop: 0, fontSize: 16 }}>API Endpoint Traffic & Average Latency</h3>
            <table className="table">
              <thead>
                <tr>
                  <th>Endpoint</th>
                  <th>Requests</th>
                  <th>Traffic Share</th>
                  <th>Avg Latency</th>
                  <th>Errors</th>
                </tr>
              </thead>
              <tbody>
                {summary.endpoints.map((ep) => (
                  <tr key={ep.endpoint}>
                    <td><code>{ep.endpoint}</code></td>
                    <td>{ep.requests}</td>
                    <td style={{ width: 200 }}>
                      <div style={{ height: 8, background: "var(--bg)", borderRadius: 999, overflow: "hidden" }}>
                        <div
                          style={{
                            height: "100%",
                            width: `${Math.round((ep.requests / maxEndpointReqs) * 100)}%`,
                            background: "var(--primary)",
                          }}
                        />
                      </div>
                    </td>
                    <td>{ep.avg_latency_ms} ms</td>
                    <td>
                      <span className={`badge ${ep.errors > 0 ? "badge-warning" : "badge-success"}`}>
                        {ep.errors}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 style={{ margin: 0, fontSize: 16 }}>Raw Prometheus Exposition (`/metrics`)</h3>
              <button className="btn btn-secondary" onClick={() => setShowRaw((s) => !s)}>
                {showRaw ? "Hide Raw Metrics" : "Show Raw Metrics"}
              </button>
            </div>
            {showRaw && (
              <pre
                style={{
                  marginTop: 12,
                  background: "var(--bg)",
                  padding: 12,
                  borderRadius: 8,
                  fontSize: 11,
                  maxHeight: 320,
                  overflow: "auto",
                  border: "1px solid var(--border)",
                }}
              >
                {summary.raw_prometheus_text}
              </pre>
            )}
          </div>
        </>
      )}
    </div>
  );
}
