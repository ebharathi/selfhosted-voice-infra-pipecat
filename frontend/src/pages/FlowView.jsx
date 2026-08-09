import { useEffect, useMemo, useState } from "react";
import { applyNodeChanges, Background, Controls, MarkerType, ReactFlow, ReactFlowProvider } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { api } from "../api.js";
import Dialog from "../components/Dialog.jsx";
import { useToast } from "../components/ToastProvider.jsx";
import FlowNode from "../components/FlowNode.jsx";

const nodeTypes = { flowNode: FlowNode };

// Simple BFS layering from the start node(s), following 'transition' tool
// edges only — good enough for the handful of nodes a squad has; no need
// for a real graph-layout library at this scale.
function computeLayout(nodeRows, byKey, toolsByName) {
  const startKeys = nodeRows.filter((n) => n.is_start).map((n) => n.node_key);
  const roots = startKeys.length ? startKeys : nodeRows.slice(0, 1).map((n) => n.node_key);

  const level = {};
  const queue = roots.map((key) => [key, 0]);
  while (queue.length) {
    const [key, depth] = queue.shift();
    if (key in level) continue;
    level[key] = depth;
    for (const fnName of byKey[key]?.functions || []) {
      const tool = toolsByName[fnName];
      if (tool?.handler_kind === "transition" && tool.target_node_key && byKey[tool.target_node_key]) {
        queue.push([tool.target_node_key, depth + 1]);
      }
    }
  }
  const maxDepth = Math.max(0, ...Object.values(level));
  nodeRows.forEach((n) => {
    if (!(n.node_key in level)) level[n.node_key] = maxDepth + 1;
  });

  const byLevel = {};
  nodeRows.forEach((n) => {
    const lvl = level[n.node_key];
    (byLevel[lvl] ||= []).push(n.node_key);
  });

  const positions = {};
  Object.values(byLevel).forEach((keys) => {
    keys.forEach((key, i) => {
      positions[key] = { x: level[key] * 260, y: i * 130 };
    });
  });
  return positions;
}

function buildForm(nodeData) {
  return nodeData
    ? {
        nodeKey: nodeData.node_key,
        roleMessage: nodeData.role_message || "",
        taskMessages: JSON.stringify(nodeData.task_messages, null, 2),
        functions: nodeData.functions || [],
        isStart: nodeData.is_start,
      }
    : {
        nodeKey: "",
        roleMessage: "",
        taskMessages: '[{"role": "developer", "content": ""}]',
        functions: [],
        isStart: false,
      };
}

// The node panel only lets you attach/detach "does real work" tools
// (human_handoff / rest_api) — transitions are created by dragging a
// connection between two nodes on the canvas instead (see CreateTransitionDialog).
function NodeEditorPanel({ squadId, customTools, mode, nodeData, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState(() => buildForm(nodeData));
  const [baseline, setBaseline] = useState(() => buildForm(nodeData));
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const next = buildForm(nodeData);
    setForm(next);
    setBaseline(next);
  }, [mode, nodeData?.id]);

  const dirty = JSON.stringify(form) !== JSON.stringify(baseline);
  const showSave = mode === "create" || dirty;

  function toggleFn(name) {
    setForm((f) => ({
      ...f,
      functions: f.functions.includes(name) ? f.functions.filter((x) => x !== name) : [...f.functions, name],
    }));
  }

  async function save() {
    setBusy(true);
    try {
      if (!form.nodeKey.trim()) throw new Error("node_key is required");
      let parsedTaskMessages;
      try {
        parsedTaskMessages = JSON.parse(form.taskMessages);
      } catch {
        throw new Error("task_messages must be valid JSON");
      }
      await api.createNode(squadId, {
        node_key: form.nodeKey,
        role_message: form.roleMessage || null,
        task_messages: parsedTaskMessages,
        functions: form.functions,
        is_start: form.isStart,
      });
      toast.success(mode === "create" ? "Node created" : "Node saved");
      await onSaved(form.nodeKey);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <input
        placeholder="node_key (e.g. greeting)"
        value={form.nodeKey}
        disabled={mode === "edit"}
        onChange={(e) => setForm((f) => ({ ...f, nodeKey: e.target.value }))}
      />
      <input
        placeholder="role_message (optional)"
        value={form.roleMessage}
        onChange={(e) => setForm((f) => ({ ...f, roleMessage: e.target.value }))}
      />
      <textarea rows={4} value={form.taskMessages} onChange={(e) => setForm((f) => ({ ...f, taskMessages: e.target.value }))} />
      <div>
        <div className="muted" style={{ marginBottom: 4 }}>
          Custom tools (transitions are made by dragging a connection on the diagram)
        </div>
        <div className="tool-checklist">
          {customTools.length === 0 && <span className="muted">No custom tools yet — add one on the Tools page.</span>}
          {customTools.map((tool) => (
            <label key={tool.name}>
              <input type="checkbox" checked={form.functions.includes(tool.name)} onChange={() => toggleFn(tool.name)} />
              {tool.name} <span className="muted">({tool.handler_kind})</span>
            </label>
          ))}
        </div>
      </div>
      <label className="row">
        <input type="checkbox" checked={form.isStart} onChange={(e) => setForm((f) => ({ ...f, isStart: e.target.checked }))} />
        is_start
      </label>
      {showSave && (
        <button onClick={save} disabled={busy}>
          {busy ? "Saving…" : mode === "create" ? "Create node" : "Save"}
        </button>
      )}
    </div>
  );
}

// Dragging a connection between two nodes on the canvas creates (or
// re-versions) a 'transition' tool and attaches it to the source node's
// functions — this is the only way transitions get created now.
function CreateTransitionDialog({ orgId, squadId, sourceNode, targetNodeKey, existingTools, onClose, onCreated }) {
  const toast = useToast();
  const [name, setName] = useState(`go_to_${targetNodeKey}`);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const trimmedName = name.trim();
      if (!trimmedName) throw new Error("Function name is required");
      if (!reason.trim()) throw new Error("Enter a reason so the assistant knows when to use this");
      const collision = existingTools.find((t) => t.name === trimmedName && t.handler_kind !== "transition");
      if (collision) {
        throw new Error(`"${trimmedName}" is already a ${collision.handler_kind} tool — pick a different name`);
      }

      await api.createTool(orgId, {
        name: trimmedName,
        description: reason.trim(),
        handler_kind: "transition",
        target_node_key: targetNodeKey,
        parameters: { type: "object", properties: {}, required: [] },
        config: null,
      });

      if (!sourceNode.functions.includes(trimmedName)) {
        await api.createNode(squadId, {
          node_key: sourceNode.node_key,
          role_message: sourceNode.role_message,
          task_messages: sourceNode.task_messages,
          functions: [...sourceNode.functions, trimmedName],
          pre_actions: sourceNode.pre_actions,
          post_actions: sourceNode.post_actions,
          context_strategy: sourceNode.context_strategy,
          respond_immediately: sourceNode.respond_immediately,
          is_start: sourceNode.is_start,
        });
      }

      toast.success("Transition created");
      await onCreated();
      onClose();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog title={`${sourceNode.node_key} → ${targetNodeKey}`} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <input placeholder="function name" value={name} onChange={(e) => setName(e.target.value)} required />
        <textarea
          rows={3}
          placeholder="Reason — when should the assistant do this?"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          autoFocus
          required
        />
        <button type="submit" disabled={busy}>
          {busy ? "Saving…" : "Save"}
        </button>
      </form>
    </Dialog>
  );
}

export default function FlowView({ squadId, orgId }) {
  const toast = useToast();
  const [nodeRows, setNodeRows] = useState(null);
  const [tools, setTools] = useState([]);
  const [panel, setPanel] = useState({ type: "empty" });
  const [pendingConnection, setPendingConnection] = useState(null);

  async function load() {
    const [nodes, toolRows] = await Promise.all([api.listNodes(squadId), api.listTools(orgId)]);
    setNodeRows(nodes);
    setTools(toolRows);
    return nodes;
  }

  useEffect(() => {
    setNodeRows(null);
    setPanel({ type: "empty" });
    load().catch((err) => toast.error(err.message));
  }, [squadId, orgId]);

  const toolsByName = useMemo(() => Object.fromEntries(tools.map((t) => [t.name, t])), [tools]);
  const customTools = useMemo(() => tools.filter((t) => t.handler_kind !== "transition"), [tools]);

  const { flowNodes, flowEdges } = useMemo(() => {
    if (!nodeRows || nodeRows.length === 0) return { flowNodes: [], flowEdges: [] };
    const byKey = Object.fromEntries(nodeRows.map((n) => [n.node_key, n]));
    const positions = computeLayout(nodeRows, byKey, toolsByName);

    const flowNodes = nodeRows.map((n) => ({
      id: n.node_key,
      type: "flowNode",
      position: positions[n.node_key],
      data: {
        label: n.node_key,
        isStart: n.is_start,
        customTools: (n.functions || [])
          .map((fn) => toolsByName[fn])
          .filter((t) => t?.handler_kind && t.handler_kind !== "transition")
          .map((t) => t.name),
      },
    }));

    const flowEdges = [];
    nodeRows.forEach((n) => {
      (n.functions || []).forEach((fnName) => {
        const tool = toolsByName[fnName];
        if (tool?.handler_kind === "transition" && tool.target_node_key && byKey[tool.target_node_key]) {
          flowEdges.push({
            id: `${n.node_key}->${fnName}`,
            source: n.node_key,
            target: tool.target_node_key,
            label: fnName,
            markerEnd: { type: MarkerType.ArrowClosed, color: "#1a1a1a" },
            style: { stroke: "#1a1a1a" },
            labelStyle: { fontSize: 12 },
          });
        }
      });
    });

    return { flowNodes, flowEdges };
  }, [nodeRows, toolsByName]);

  // React Flow's `nodes` prop is controlled — without mirroring drag
  // changes back into state here, a drag would visually snap back
  // instantly. Positions are UI-only (not persisted), so this resets to
  // the computed layout whenever the underlying data reloads.
  const [renderedNodes, setRenderedNodes] = useState(flowNodes);
  useEffect(() => setRenderedNodes(flowNodes), [flowNodes]);
  function onNodesChange(changes) {
    setRenderedNodes((nds) => applyNodeChanges(changes, nds));
  }

  function onNodeClick(_, node) {
    const row = nodeRows?.find((n) => n.node_key === node.id);
    if (row) setPanel({ type: "edit", nodeData: row });
  }

  function onConnect(connection) {
    if (!connection.source || !connection.target || connection.source === connection.target) return;
    const sourceNode = nodeRows?.find((n) => n.node_key === connection.source);
    if (!sourceNode) return;
    setPendingConnection({ sourceNode, targetNodeKey: connection.target });
  }

  async function handleSaved(nodeKey) {
    const nodes = await load();
    const row = nodes.find((n) => n.node_key === nodeKey);
    setPanel({ type: "edit", nodeData: row });
  }

  return (
    <div className="flow-layout">
      <div className="flow-canvas">
        {nodeRows === null ? (
          <p className="muted" style={{ padding: 16 }}>
            Loading…
          </p>
        ) : nodeRows.length === 0 ? (
          <p className="muted" style={{ padding: 16 }}>
            No nodes yet — use "+ New node" on the right (make it is_start).
          </p>
        ) : (
          <ReactFlowProvider>
            <ReactFlow
              nodes={renderedNodes}
              edges={flowEdges}
              nodeTypes={nodeTypes}
              onNodesChange={onNodesChange}
              onNodeClick={onNodeClick}
              onConnect={onConnect}
              fitView
            >
              <Background variant="dots" gap={16} size={1} />
              <Controls />
            </ReactFlow>
          </ReactFlowProvider>
        )}
      </div>
      <div className="flow-side-panel">
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
            <h3 style={{ margin: 0 }}>Node</h3>
            <button className="secondary" onClick={() => setPanel({ type: "create" })}>
              + New node
            </button>
          </div>
          {panel.type === "empty" && (
            <p className="muted">
              Click a node to edit it, drag between two nodes to create a transition, or create a new node.
            </p>
          )}
          {panel.type !== "empty" && (
            <NodeEditorPanel squadId={squadId} customTools={customTools} mode={panel.type} nodeData={panel.nodeData} onSaved={handleSaved} />
          )}
        </div>
      </div>

      {pendingConnection && (
        <CreateTransitionDialog
          orgId={orgId}
          squadId={squadId}
          sourceNode={pendingConnection.sourceNode}
          targetNodeKey={pendingConnection.targetNodeKey}
          existingTools={tools}
          onClose={() => setPendingConnection(null)}
          onCreated={load}
        />
      )}
    </div>
  );
}
