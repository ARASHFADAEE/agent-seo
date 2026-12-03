import { useCallback, useMemo, useRef, useState } from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import CoverPage from "./CoverPage";
import ResultsPreview from "./ResultsPreview";
import WorkflowNode from "./WorkflowNode";
import { buildInitialEdges, buildInitialNodes, NODE_LABELS } from "./workflowLayout";
import type { LogItem, NodeState, ResearchRun, WorkflowEvent } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE || "/api";

type Screen = "cover" | "workflow";
type StudioTab = "workflow" | "results";

const STATUS_FA: Record<string, string> = {
  idle: "آماده",
  running: "در حال اجرا",
  completed: "تمام شد",
  failed: "ناموفق",
};

const STAGE_ORDER = Object.keys(NODE_LABELS);

function WorkflowApp() {
  const [screen, setScreen] = useState<Screen>("cover");
  const [nodes, setNodes, onNodesChange] = useNodesState(buildInitialNodes());
  const [edges, setEdges, onEdgesChange] = useEdgesState(buildInitialEdges());
  const [keyword, setKeyword] = useState("");
  const [title, setTitle] = useState("");
  const [runId, setRunId] = useState<string | null>(null);
  const [status, setStatus] = useState<"idle" | "running" | "completed" | "failed">("idle");
  const [activeStage, setActiveStage] = useState<string>("input");
  const [logs, setLogs] = useState<LogItem[]>([]);
  const [resultSummary, setResultSummary] = useState<string>("");
  const [translatedEn, setTranslatedEn] = useState<string>("");
  const [entering, setEntering] = useState(false);
  const [runResult, setRunResult] = useState<ResearchRun | null>(null);
  const [studioTab, setStudioTab] = useState<StudioTab>("workflow");
  const esRef = useRef<EventSource | null>(null);

  const nodeTypes = useMemo(() => ({ workflow: WorkflowNode }), []);

  const pushLog = useCallback((message: string, level: LogItem["level"] = "info", nodeId?: string | null) => {
    setLogs((prev) =>
      [
        {
          id: `${Date.now()}-${Math.random()}`,
          ts: new Date().toISOString(),
          message,
          level,
          nodeId,
        },
        ...prev,
      ].slice(0, 200),
    );
  }, []);

  const resetGraph = useCallback(() => {
    setNodes(buildInitialNodes());
    setEdges(buildInitialEdges());
    setLogs([]);
    setResultSummary("");
    setTranslatedEn("");
    setActiveStage("input");
    setRunResult(null);
    setStudioTab("workflow");
  }, [setEdges, setNodes]);

  const loadRunResult = useCallback(async (id: string) => {
    try {
      const response = await fetch(`${API_BASE}/runs/${id}`);
      if (!response.ok) {
        pushLog("دریافت خروجی نهایی ناموفق بود", "error");
        return;
      }
      const payload = (await response.json()) as ResearchRun;
      setRunResult(payload);
      setStudioTab("results");
      pushLog("پیش‌نمایش خروجی آماده شد", "success");
    } catch {
      pushLog("خطا در بارگذاری پیش‌نمایش خروجی", "error");
    }
  }, [pushLog]);

  const updateNode = useCallback(
    (nodeId: string, statusValue: NodeState, detail?: string) => {
      setNodes((current) =>
        current.map((node) =>
          node.id === nodeId
            ? {
                ...node,
                data: {
                  ...node.data,
                  status: statusValue,
                  detail: detail || node.data.detail,
                },
              }
            : node,
        ),
      );
    },
    [setNodes],
  );

  const activateEdge = useCallback(
    (edgeId: string) => {
      setEdges((current) =>
        current.map((edge) => {
          if (edge.id === edgeId) {
            return { ...edge, animated: true, className: "edge-active" };
          }
          if (edge.className === "edge-active") {
            return { ...edge, animated: false, className: "edge-done" };
          }
          return edge;
        }),
      );
    },
    [setEdges],
  );

  const handleEvent = useCallback(
    (event: WorkflowEvent) => {
      if (event.type === "run.created") {
        setRunId(event.run_id);
      }
      if (event.type === "node.started" && event.node_id) {
        setActiveStage(event.node_id);
        updateNode(event.node_id, "running", event.message || "");
      }
      if (event.type === "node.succeeded" && event.node_id) {
        updateNode(event.node_id, "succeeded", event.message || "");
      }
      if (event.type === "node.failed" && event.node_id) {
        updateNode(event.node_id, "failed", event.message || "");
      }
      if (event.type === "node.progress" && event.node_id && event.message) {
        updateNode(event.node_id, "running", event.message);
        if (event.node_id === "translate") {
          const en =
            typeof event.data?.text === "string"
              ? event.data.text
              : event.message.replace(/^EN:\s*/, "");
          if (en) setTranslatedEn(en);
        }
      }
      if (event.type === "edge.activated" && event.edge_id) {
        activateEdge(event.edge_id);
      }
      if (event.type === "log.append" && event.message) {
        pushLog(event.message, "info", event.node_id);
      }
      if (event.type === "run.completed") {
        setStatus("completed");
        setActiveStage("done");
        const fa = Number(event.data?.fa ?? 0);
        const en = Number(event.data?.en ?? 0);
        setResultSummary(`${fa} مقاله فارسی · ${en} مقاله انگلیسی`);
        pushLog(event.message || "Run completed", "success");
        if (event.run_id) {
          setRunId(event.run_id);
          void loadRunResult(event.run_id);
        }
      }
      if (event.type === "run.failed") {
        setStatus("failed");
        pushLog(event.message || "Run failed", "error");
      }
    },
    [activateEdge, loadRunResult, pushLog, updateNode],
  );

  const attachEventSource = useCallback(
    (source: EventSource) => {
      if (esRef.current) {
        esRef.current.close();
      }
      esRef.current = source;

      const onPayload = (raw: MessageEvent<string>) => {
        try {
          const parsed = JSON.parse(raw.data) as WorkflowEvent;
          handleEvent(parsed);
        } catch {
          // ignore
        }
      };

      [
        "run.created",
        "node.started",
        "node.progress",
        "node.succeeded",
        "node.failed",
        "edge.activated",
        "log.append",
        "run.completed",
        "run.failed",
      ].forEach((name) => source.addEventListener(name, onPayload as EventListener));

      source.addEventListener("run.snapshot", ((raw: MessageEvent<string>) => {
        try {
          const snapshot = JSON.parse(raw.data) as ResearchRun;
          setRunResult(snapshot);
          setStudioTab("results");
          setRunId(snapshot.run_id);
          pushLog("پیش‌نمایش خروجی آماده شد", "success");
        } catch {
          pushLog("خواندن snapshot خروجی ناموفق بود", "error");
        }
      }) as EventListener);

      source.addEventListener("end", () => {
        source.close();
      });

      source.onerror = () => {
        // EventSource retries; ignore transient disconnects while running.
      };
    },
    [handleEvent, pushLog],
  );

  const startRun = async () => {
    if (!keyword.trim() || status === "running") return;

    setEntering(true);
    window.setTimeout(() => {
      setScreen("workflow");
      setEntering(false);
    }, 380);

    resetGraph();
    setStatus("running");
    setRunId(null);
    pushLog(`شروع تحقیق برای «${keyword.trim()}»`);
    if (title.trim()) pushLog(`عنوان: ${title.trim()}`);

    try {
      // Prefer single-request live stream (works on Vercel serverless).
      const params = new URLSearchParams({
        keyword: keyword.trim(),
      });
      if (title.trim()) params.set("title", title.trim());

      const liveUrl = `${API_BASE}/runs/live?${params.toString()}`;
      const source = new EventSource(liveUrl);
      attachEventSource(source);
    } catch {
      setStatus("failed");
      pushLog("اتصال به بک‌اند API برقرار نشد.", "error");
    }
  };

  const backToCover = () => {
    if (esRef.current) esRef.current.close();
    setStatus("idle");
    setRunId(null);
    resetGraph();
    setScreen("cover");
  };

  if (screen === "cover") {
    return (
      <div className={entering ? "screen-exit" : undefined}>
        <CoverPage
          keyword={keyword}
          title={title}
          busy={status === "running" || entering}
          onKeywordChange={setKeyword}
          onTitleChange={setTitle}
          onSubmit={startRun}
        />
      </div>
    );
  }

  const activeIndex = Math.max(0, STAGE_ORDER.indexOf(activeStage));

  return (
    <div className="studio-shell screen-enter">
      <div className="studio-bg" aria-hidden />

      <header className="studio-top">
        <div className="studio-brand">
          <div className="studio-mark" aria-hidden>
            <span />
            <span />
          </div>
          <div>
            <div className="brand">Agent SEO</div>
            <div className="subtitle">استودیوی ورکفلو تحقیق</div>
          </div>
        </div>

        <div className="studio-meta">
          <div className={`live-pill status-${status}`}>
            <span className="live-dot" />
            {STATUS_FA[status] || status}
          </div>
          <button className="ghost-btn" onClick={backToCover} disabled={status === "running"}>
            کاور جدید
          </button>
        </div>
      </header>

      <section className="mission-bar">
        <div className="mission-item">
          <span>کلمه کلیدی</span>
          <strong>{keyword || "—"}</strong>
        </div>
        <div className="mission-item">
          <span>عنوان</span>
          <strong>{title || "بدون عنوان"}</strong>
        </div>
        <div className="mission-item">
          <span>ترجمه انگلیسی</span>
          <strong className="ltr">{translatedEn || "در صف ترجمه..."}</strong>
        </div>
        <div className="mission-item">
          <span>نتیجه</span>
          <strong>{resultSummary || "در حال پردازش"}</strong>
        </div>
      </section>

      <section className="stage-rail" aria-label="مراحل ورکفلو">
        {STAGE_ORDER.map((stage, index) => {
          const state =
            index < activeIndex ? "done" : index === activeIndex ? "active" : "todo";
          return (
            <div key={stage} className={`stage-chip state-${state}`}>
              <span className="stage-index">{index + 1}</span>
              <span>{NODE_LABELS[stage]}</span>
            </div>
          );
        })}
      </section>

      <div className="view-tabs">
        <button
          type="button"
          className={studioTab === "workflow" ? "tab active" : "tab"}
          onClick={() => setStudioTab("workflow")}
        >
          ورکفلو زنده
        </button>
        <button
          type="button"
          className={studioTab === "results" ? "tab active" : "tab"}
          onClick={() => setStudioTab("results")}
          disabled={!runResult}
        >
          پیش‌نمایش خروجی
          {runResult ? ` (${runResult.articles.fa.length + runResult.articles.en.length})` : ""}
        </button>
      </div>

      {studioTab === "workflow" ? (
        <main className="studio-grid">
          <div className="canvas-panel">
            <div className="panel-label">Live Workflow</div>
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              nodeTypes={nodeTypes}
              fitView
              minZoom={0.35}
              maxZoom={1.45}
              proOptions={{ hideAttribution: true }}
            >
              <Background gap={22} size={1} color="rgba(255,255,255,0.05)" />
              <MiniMap
                pannable
                zoomable
                maskColor="rgba(6,10,9,0.75)"
                nodeColor={() => "#2fbf7b"}
              />
              <Controls />
            </ReactFlow>
          </div>

          <aside className="side-panel">
            <div className="side-block hero-side">
              <h3>وضعیت لحظه‌ای</h3>
              <p className="side-stage">{NODE_LABELS[activeStage] || activeStage}</p>
              <p className="mono">{runId ? runId : "در انتظار شناسه اجرا"}</p>
              <div className={`progress-track status-${status}`}>
                <div
                  className="progress-fill"
                  style={{ width: `${Math.min(100, ((activeIndex + 1) / STAGE_ORDER.length) * 100)}%` }}
                />
              </div>
            </div>

            <div className="side-block logs">
              <h3>Activity Feed</h3>
              <div className="log-list">
                {logs.length === 0 ? (
                  <div className="log-empty">به‌محض شروع نودها، رویدادها اینجا ظاهر می‌شوند.</div>
                ) : (
                  logs.map((item) => (
                    <div key={item.id} className={`log-item level-${item.level}`}>
                      <div className="log-meta">
                        <span>{new Date(item.ts).toLocaleTimeString()}</span>
                        {item.nodeId ? <span>{NODE_LABELS[item.nodeId] || item.nodeId}</span> : null}
                      </div>
                      <div>{item.message}</div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </aside>
        </main>
      ) : runResult ? (
        <ResultsPreview run={runResult} />
      ) : (
        <div className="results-waiting">خروجی هنوز آماده نیست. صبر کن تا ورکفلو تمام شود.</div>
      )}
    </div>
  );
}

export default function App() {
  return (
    <ReactFlowProvider>
      <WorkflowApp />
    </ReactFlowProvider>
  );
}
