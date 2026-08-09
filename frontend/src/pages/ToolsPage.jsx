import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api.js";
import Dialog from "../components/Dialog.jsx";
import { useToast } from "../components/ToastProvider.jsx";

const emptyForm = {
  name: "",
  description: "",
  handlerKind: "human_handoff",
  parameters: '{"type": "object", "properties": {}, "required": []}',
  transferNumber: "",
  url: "",
  method: "POST",
  headers: "{}",
  authType: "none",
  authUsername: "",
  authPassword: "",
  authToken: "",
  authHeaderName: "X-API-Key",
  authValue: "",
  targetNodeKey: "",
};

function toolToForm(tool) {
  const config = tool.config || {};
  const auth = config.auth || { type: "none" };
  return {
    ...emptyForm,
    name: tool.name,
    description: tool.description,
    handlerKind: tool.handler_kind,
    parameters: JSON.stringify(tool.parameters ?? emptyForm.parameters, null, 2),
    transferNumber: config.transfer_number || "",
    url: config.url || "",
    method: config.method || "POST",
    headers: JSON.stringify(config.headers || {}, null, 2),
    authType: auth.type || "none",
    authUsername: auth.username || "",
    authPassword: auth.password || "",
    authToken: auth.token || "",
    authHeaderName: auth.header_name || "X-API-Key",
    authValue: auth.value || "",
    targetNodeKey: tool.target_node_key || "",
  };
}

function buildPayload(form) {
  let parameters;
  try {
    parameters = JSON.parse(form.parameters);
  } catch {
    throw new Error("parameters must be valid JSON");
  }

  if (form.handlerKind === "human_handoff") {
    if (!form.transferNumber.trim()) throw new Error("Transfer number is required");
    return {
      name: form.name,
      description: form.description,
      handler_kind: "human_handoff",
      target_node_key: null,
      parameters,
      config: { transfer_number: form.transferNumber.trim() },
    };
  }

  if (form.handlerKind === "rest_api") {
    if (!form.url.trim()) throw new Error("URL is required");
    let headers;
    try {
      headers = form.headers.trim() ? JSON.parse(form.headers) : {};
    } catch {
      throw new Error("headers must be valid JSON");
    }
    let auth = { type: form.authType };
    if (form.authType === "basic") {
      if (!form.authUsername || !form.authPassword) throw new Error("Username and password are required for basic auth");
      auth = { type: "basic", username: form.authUsername, password: form.authPassword };
    } else if (form.authType === "bearer") {
      if (!form.authToken) throw new Error("Token is required for bearer auth");
      auth = { type: "bearer", token: form.authToken };
    } else if (form.authType === "api_key") {
      if (!form.authValue) throw new Error("Value is required for API key auth");
      auth = { type: "api_key", header_name: form.authHeaderName || "X-API-Key", value: form.authValue };
    }
    return {
      name: form.name,
      description: form.description,
      handler_kind: "rest_api",
      target_node_key: null,
      parameters,
      config: { url: form.url.trim(), method: form.method, headers, auth },
    };
  }

  // 'transition' — only reachable when editing a tool created by dragging a
  // connection on the squad diagram; not selectable for new tools.
  if (!form.targetNodeKey.trim()) throw new Error("target_node_key is required");
  return {
    name: form.name,
    description: form.description,
    handler_kind: "transition",
    target_node_key: form.targetNodeKey.trim(),
    parameters,
    config: null,
  };
}

function ToolDialog({ orgId, existingNames, tool, onClose, onSaved }) {
  const toast = useToast();
  const isEdit = !!tool;
  const [form, setForm] = useState(isEdit ? toolToForm(tool) : emptyForm);
  const [busy, setBusy] = useState(false);

  function set(field) {
    return (e) => setForm((f) => ({ ...f, [field]: e.target.value }));
  }

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      if (!isEdit && existingNames.includes(form.name.trim())) {
        throw new Error(`A tool named "${form.name}" already exists — pick a unique name.`);
      }
      const payload = buildPayload(form);
      await api.createTool(orgId, payload);
      toast.success(isEdit ? "Tool saved" : "Tool created");
      await onSaved();
      onClose();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog title={isEdit ? `Edit tool: ${tool.name}` : "New tool"} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <input placeholder="name (e.g. check_availability)" value={form.name} disabled={isEdit} onChange={set("name")} required />
        <input placeholder="description (shown to the LLM)" value={form.description} onChange={set("description")} required />

        {isEdit ? (
          <div className="muted">kind: {form.handlerKind}</div>
        ) : (
          <select value={form.handlerKind} onChange={set("handlerKind")}>
            <option value="human_handoff">Handoff (transfer to a human)</option>
            <option value="rest_api">REST API</option>
          </select>
        )}

        {form.handlerKind === "human_handoff" && (
          <input placeholder="Transfer number (E.164, e.g. +15551234567)" value={form.transferNumber} onChange={set("transferNumber")} required />
        )}

        {form.handlerKind === "rest_api" && (
          <>
            <div className="row">
              <select value={form.method} onChange={set("method")} style={{ width: 100 }}>
                <option>GET</option>
                <option>POST</option>
                <option>PUT</option>
                <option>PATCH</option>
                <option>DELETE</option>
              </select>
              <input placeholder="https://api.example.com/..." value={form.url} onChange={set("url")} style={{ flex: 1 }} required />
            </div>
            <div className="muted">headers (JSON, optional)</div>
            <textarea rows={2} value={form.headers} onChange={set("headers")} />

            <div className="muted">auth</div>
            <select value={form.authType} onChange={set("authType")}>
              <option value="none">None</option>
              <option value="basic">Basic auth</option>
              <option value="bearer">Bearer token</option>
              <option value="api_key">API key header</option>
            </select>
            {form.authType === "basic" && (
              <>
                <input placeholder="Username" value={form.authUsername} onChange={set("authUsername")} required />
                <input type="password" placeholder="Password" value={form.authPassword} onChange={set("authPassword")} required />
              </>
            )}
            {form.authType === "bearer" && (
              <input type="password" placeholder="Bearer token" value={form.authToken} onChange={set("authToken")} required />
            )}
            {form.authType === "api_key" && (
              <div className="row">
                <input placeholder="Header name" value={form.authHeaderName} onChange={set("authHeaderName")} style={{ width: 160 }} />
                <input type="password" placeholder="Value" value={form.authValue} onChange={set("authValue")} style={{ flex: 1 }} required />
              </div>
            )}
          </>
        )}

        {form.handlerKind === "transition" && (
          <input placeholder="target_node_key" value={form.targetNodeKey} onChange={set("targetNodeKey")} required />
        )}

        <div className="muted">parameters (JSON schema the LLM fills in when calling this)</div>
        <textarea rows={3} value={form.parameters} onChange={set("parameters")} />

        <button type="submit" disabled={busy}>
          {busy ? "Saving…" : isEdit ? "Save new version" : "Create tool"}
        </button>
      </form>
    </Dialog>
  );
}

export default function ToolsPage() {
  const { orgId } = useParams();
  const toast = useToast();
  const [tools, setTools] = useState(null);
  const [dialogTool, setDialogTool] = useState(undefined); // undefined = closed, null = create, object = edit

  async function load() {
    const rows = await api.listTools(orgId);
    setTools(rows);
    return rows;
  }

  useEffect(() => {
    load().catch((err) => toast.error(err.message));
  }, [orgId]);

  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2>Tools</h2>
        <button onClick={() => setDialogTool(null)}>+ New tool</button>
      </div>
      <p className="muted">
        Handoff and REST API tools only — transitions between squad nodes are created by dragging a connection on
        the squad's diagram.
      </p>

      {tools?.length === 0 && <p className="muted">No tools yet — create one.</p>}

      {tools?.length > 0 && (
        <div className="card">
          <table>
            <thead>
              <tr>
                <th>name</th>
                <th>version</th>
                <th>handler_kind</th>
                <th>target_node_key</th>
              </tr>
            </thead>
            <tbody>
              {tools.map((tool) => (
                <tr key={tool.id} className="clickable-row" onClick={() => setDialogTool(tool)}>
                  <td>{tool.name}</td>
                  <td>{tool.version}</td>
                  <td>{tool.handler_kind}</td>
                  <td>{tool.target_node_key || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {dialogTool !== undefined && (
        <ToolDialog
          orgId={orgId}
          existingNames={(tools || []).map((t) => t.name)}
          tool={dialogTool}
          onClose={() => setDialogTool(undefined)}
          onSaved={load}
        />
      )}
    </div>
  );
}
