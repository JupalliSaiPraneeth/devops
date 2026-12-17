import React, { useEffect, useState } from "react";
import Editor from "@monaco-editor/react";
import { CheckCircle2, XCircle, AlertTriangle, Save, Play, ShieldAlert, Trash2 } from "lucide-react";
import api from "../services/api";

const DEFAULT_TEMPLATE = (appName, envName) => `environment: ${envName}
application:
  name: ${appName}
  port: 8080
  replicas: ${envName === "production" ? 3 : 1}
  debug: ${envName === "development"}
database:
  host: ${envName === "development" ? "localhost" : `${envName}-db.internal`}
  port: 5432
  name: ${appName}_${envName}
  ssl_mode: ${envName === "production" ? "verify-full" : "prefer"}
  password: \${DB_PASSWORD}
logging:
  level: ${envName === "production" ? "WARNING" : "DEBUG"}
  format: json
security:
  tls_enabled: ${envName === "production"}
  auth_required: true
`;

export default function EditorPage({ user }) {
  const [apps, setApps] = useState([]);
  const [envs, setEnvs] = useState([]);
  const [configs, setConfigs] = useState([]);
  const [selectedAppId, setSelectedAppId] = useState("");
  const [selectedEnvId, setSelectedEnvId] = useState("");
  const [activeConfig, setActiveConfig] = useState(null);
  const [yamlText, setYamlText] = useState("");
  const [changeDesc, setChangeDesc] = useState("Updated configuration settings");
  const [validation, setValidation] = useState(null);
  const [statusMsg, setStatusMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const loadAll = async () => {
    const [aRes, eRes, cRes] = await Promise.all([
      api.get("/applications"),
      api.get("/environments"),
      api.get("/configs"),
    ]);
    setApps(aRes.data);
    setEnvs(eRes.data);
    setConfigs(cRes.data);
    if (!selectedAppId && aRes.data.length > 0) setSelectedAppId(String(aRes.data[0].id));
    if (!selectedEnvId && eRes.data.length > 0) setSelectedEnvId(String(eRes.data[0].id));
  };

  useEffect(() => {
    loadAll();
  }, []);

  useEffect(() => {
    setValidation(null);
    setStatusMsg("");
    setErrorMsg("");
  }, [selectedAppId, selectedEnvId]);

  useEffect(() => {
    if (!selectedAppId || !selectedEnvId) return;
    const match = configs.find(
      (c) => String(c.application_id) === selectedAppId && String(c.environment_id) === selectedEnvId
    );
    setActiveConfig(match || null);
    if (match) {
      setYamlText(match.content_yaml);
    } else {
      const appObj = apps.find((a) => String(a.id) === selectedAppId);
      const envObj = envs.find((e) => String(e.id) === selectedEnvId);
      if (appObj && envObj) {
        setYamlText(DEFAULT_TEMPLATE(appObj.name, envObj.name));
      }
    }
  }, [selectedAppId, selectedEnvId, configs]);

  const currentEnv = envs.find((e) => String(e.id) === selectedEnvId);
  const isProdProtected = currentEnv?.is_protected || currentEnv?.name === "production";
  const isDeveloperInProd = user?.role === "developer" && isProdProtected;
  const isViewer = user?.role === "viewer";

  const handleValidate = async (clearStatus = true) => {
    setBusy(true);
    setErrorMsg("");
    if (clearStatus) setStatusMsg("");
    try {
      const res = activeConfig
        ? await api.post(`/configs/${activeConfig.id}/validate`, {
            content_yaml: yamlText,
            environment_name: currentEnv?.name,
          })
        : await api.post("/configs/validate", {
            content_yaml: yamlText,
            environment_name: currentEnv?.name,
          });
      setValidation(res.data);
    } catch (e) {
      setErrorMsg(e.response?.data?.detail || "Validation request failed");
    } finally {
      setBusy(false);
    }
  };

  const handleSave = async (requestApproval = false) => {
    setBusy(true);
    setErrorMsg("");
    setStatusMsg("");
    try {
      if (!activeConfig) {
        const res = await api.post("/configs", {
          application_id: Number(selectedAppId),
          environment_id: Number(selectedEnvId),
          file_name: "config.yaml",
          content_yaml: yamlText,
          change_description: changeDesc,
        });
        setStatusMsg(`Created config.yaml v${res.data.current_version}`);
      } else {
        const res = await api.put(`/configs/${activeConfig.id}`, {
          content_yaml: yamlText,
          change_description: changeDesc,
          request_approval: requestApproval,
          expected_version: activeConfig.current_version,
        });
        setStatusMsg(
          res.data.status === "pending_approval"
            ? "Submitted production change for DevOps/Admin approval."
            : `Saved configuration as v${res.data.current_version}.`
        );
      }
      await loadAll();
      await handleValidate(false);
    } catch (err) {
      const detail = err.response?.data?.detail;
      if (detail?.validation) {
        setValidation(detail.validation);
        setErrorMsg("Save blocked: YAML failed 3-layer validation.");
      } else {
        setErrorMsg(typeof detail === "string" ? detail : "Save failed");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async () => {
    if (!activeConfig) return;
    if (!window.confirm(`Delete ${activeConfig.application_name}/${activeConfig.environment_name}/${activeConfig.file_name}?`)) {
      return;
    }
    setBusy(true);
    setErrorMsg("");
    setStatusMsg("");
    try {
      await api.delete(`/configs/${activeConfig.id}`);
      setStatusMsg("Configuration deleted.");
      await loadAll();
    } catch (e) {
      setErrorMsg(e.response?.data?.detail || "Delete failed");
    } finally {
      setBusy(false);
    }
  };

  const handleApproveDecision = async (approve) => {
    if (!activeConfig) return;
    setBusy(true);
    try {
      const res = await api.post(`/configs/${activeConfig.id}/approve`, {
        approve,
        comment: approve ? "Approved via Control Plane" : "Rejected via Control Plane",
      });
      setStatusMsg(
        approve
          ? `Approved pending change as v${res.data.current_version}.`
          : "Rejected pending production change."
      );
      await loadAll();
    } catch (e) {
      setErrorMsg(e.response?.data?.detail || "Approval action failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">YAML Editor & 3-Layer Validator</h1>
          <p className="page-subtitle">
            Edit environment configs with real-time syntax, schema, and production policy checks
          </p>
        </div>

        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <select
            className="select"
            value={selectedAppId}
            onChange={(e) => setSelectedAppId(e.target.value)}
          >
            {apps.map((a) => (
              <option key={a.id} value={a.id}>
                App: {a.name}
              </option>
            ))}
          </select>

          <select
            className="select"
            value={selectedEnvId}
            onChange={(e) => setSelectedEnvId(e.target.value)}
          >
            {envs.map((env) => (
              <option key={env.id} value={env.id}>
                Env: {env.name} {env.is_protected ? "🔒" : ""}
              </option>
            ))}
          </select>
        </div>
      </div>

      {statusMsg && <div className="alert alert-success">{statusMsg}</div>}
      {errorMsg && <div className="alert alert-error">{errorMsg}</div>}

      {activeConfig?.status === "pending_approval" && (
        <div className="alert alert-warning" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <div>
            <strong>Pending Production Approval:</strong> {activeConfig.pending_change_description}
          </div>
          {(user?.role === "admin" || user?.role === "devops") && (
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn btn-success" onClick={() => handleApproveDecision(true)} disabled={busy}>
                Approve & Publish
              </button>
              <button className="btn btn-danger" onClick={() => handleApproveDecision(false)} disabled={busy}>
                Reject
              </button>
            </div>
          )}
        </div>
      )}

      <div className="editor-layout">
        <div className="card" style={{ padding: 14 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <strong>{activeConfig ? `${activeConfig.file_name} (v${activeConfig.current_version})` : "New config.yaml"}</strong>
              {isProdProtected && (
                <span className="badge badge-warning">
                  <ShieldAlert size={11} /> Protected
                </span>
              )}
            </div>
            <button className="btn btn-secondary" onClick={() => handleValidate(true)} disabled={busy}>
              <Play size={14} /> Validate (3-Layer)
            </button>
          </div>

          <div style={{ border: "1px solid var(--border)", borderRadius: 8, overflow: "hidden" }}>
            <Editor
              height="440px"
              defaultLanguage="yaml"
              theme="vs-dark"
              value={yamlText}
              onChange={(val) => setYamlText(val ?? "")}
              options={{
                minimap: { enabled: false },
                fontSize: 13,
                tabSize: 2,
                readOnly: isViewer,
              }}
            />
          </div>

          {!isViewer && (
            <div style={{ display: "flex", gap: 10, marginTop: 12, flexWrap: "wrap" }}>
              <input
                className="input"
                style={{ flex: 1 }}
                value={changeDesc}
                onChange={(e) => setChangeDesc(e.target.value)}
                placeholder="Describe this configuration change..."
              />
              {isDeveloperInProd ? (
                <button className="btn btn-primary" onClick={() => handleSave(true)} disabled={busy}>
                  <Save size={14} /> Request Prod Approval
                </button>
              ) : (
                <>
                  <button className="btn btn-primary" onClick={() => handleSave(false)} disabled={busy}>
                    <Save size={14} /> {activeConfig ? "Save Version" : "Create Config"}
                  </button>
                  {activeConfig && (
                    <button className="btn btn-danger" onClick={handleDelete} disabled={busy}>
                      <Trash2 size={14} /> Delete
                    </button>
                  )}
                </>
              )}
            </div>
          )}
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0, fontSize: 16 }}>Validation Diagnostics</h3>
          {!validation ? (
            <p style={{ color: "var(--muted)", fontSize: 13 }}>
              Click <strong>Validate (3-Layer)</strong> or save changes to run Syntax, JSON Schema, and Environment Policy checks.
            </p>
          ) : (
            <div>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
                {validation.valid ? (
                  <span className="badge badge-success">
                    <CheckCircle2 size={13} /> All Checks Passed
                  </span>
                ) : (
                  <span className="badge badge-danger">
                    <XCircle size={13} /> {validation.error_count} Error(s)
                  </span>
                )}
                <span style={{ fontSize: 12, color: "var(--muted)" }}>{validation.duration_ms} ms</span>
              </div>

              <div style={{ display: "flex", gap: 8, marginBottom: 16, flexWrap: "wrap" }}>
                {["syntax", "schema", "policy"].map((layer) => {
                  const ok = validation.layers_passed[layer];
                  return (
                    <span key={layer} className={`badge ${ok ? "badge-success" : "badge-danger"}`}>
                      {ok ? "✓" : "✗"} {layer}
                    </span>
                  );
                })}
              </div>

              {validation.issues.length === 0 ? (
                <div className="alert alert-success">
                  No syntax, schema, or policy violations detected for <strong>{validation.environment}</strong>.
                </div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10, maxHeight: 340, overflowY: "auto" }}>
                  {validation.issues.map((issue, idx) => (
                    <div
                      key={idx}
                      className={`alert ${issue.severity === "error" ? "alert-error" : "alert-warning"}`}
                      style={{ marginBottom: 0 }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                        <strong>
                          [{issue.layer.toUpperCase()}] <code>{issue.path}</code>
                        </strong>
                        {issue.line && <span style={{ fontSize: 11 }}>Line {issue.line}</span>}
                      </div>
                      <div>{issue.message}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {activeConfig?.pending_yaml && (user?.role === "admin" || user?.role === "devops") && (
            <div style={{ marginTop: 18, paddingTop: 14, borderTop: "1px solid var(--border)" }}>
              <div style={{ fontSize: 12, color: "var(--warning)", marginBottom: 6, display: "flex", alignItems: "center", gap: 6 }}>
                <AlertTriangle size={13} /> Pending Production YAML Preview
              </div>
              <pre style={{ background: "var(--bg)", padding: 10, borderRadius: 8, fontSize: 11, maxHeight: 160, overflow: "auto" }}>
                {activeConfig.pending_yaml}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
