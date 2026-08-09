import { Handle, Position } from "@xyflow/react";

export default function FlowNode({ data }) {
  return (
    <div className={`flow-node ${data.isStart ? "is-start" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <div className="flow-node-title">
        {data.label}
        {data.isStart ? " (start)" : ""}
      </div>
      {data.customTools?.length > 0 && (
        <div>
          {data.customTools.map((name) => (
            <span key={name} className="flow-node-badge">
              {name}
            </span>
          ))}
        </div>
      )}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
