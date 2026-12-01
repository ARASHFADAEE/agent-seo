import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { NodeState } from "./types";

type WorkflowNodeData = {
  label: string;
  status: NodeState;
  detail?: string;
};

const STATUS_FA: Record<NodeState, string> = {
  idle: "آماده",
  running: "در حال اجرا",
  succeeded: "انجام شد",
  failed: "خطا",
  skipped: "رد شد",
};

export default function WorkflowNode({ data }: NodeProps) {
  const nodeData = data as WorkflowNodeData;
  return (
    <div className={`wf-node status-${nodeData.status}`}>
      <Handle type="target" position={Position.Left} className="wf-handle" />
      <div className="wf-node-top">
        <span className="wf-dot" />
        <span className="wf-node-status">{STATUS_FA[nodeData.status]}</span>
      </div>
      <div className="wf-node-label">{nodeData.label}</div>
      {nodeData.detail ? <div className="wf-node-detail">{nodeData.detail}</div> : null}
      {nodeData.status === "running" ? <div className="wf-node-ring" aria-hidden /> : null}
      <Handle type="source" position={Position.Right} className="wf-handle" />
    </div>
  );
}
