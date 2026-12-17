import { BellRing, Binary, Check, FileCheck2, MessageSquare, MessageSquareReply, X } from "lucide-react";
import type { TraceItem } from "@/lib/api";
import {
  EDGES, GRAPH_H, GRAPH_W, NODE_H, NODE_W, NODES, edgeIsOn, nodeDetail, replySource,
  type NodeId, type NodeState,
} from "@/lib/trace";

const LUCIDE: Partial<Record<NodeId, typeof MessageSquare>> = {
  SMS: MessageSquare, DATA: FileCheck2, ENC: Binary, REPLY: MessageSquareReply, ALERT: BellRing,
};

const byId = Object.fromEntries(NODES.map((n) => [n.id, n])) as Record<NodeId, (typeof NODES)[number]>;

function edgePath(from: NodeId, to: NodeId) {
  const a = byId[from];
  const b = byId[to];
  if (Math.abs(a.x - b.x) < NODE_W) {
    // Vertical hop (Lambda up to DynamoDB).
    const x = a.x + NODE_W / 2;
    return `M${x},${a.y} L${x},${b.y + NODE_H}`;
  }
  const x1 = a.x + NODE_W;
  const y1 = a.y + NODE_H / 2;
  const x2 = b.x;
  const y2 = b.y + NODE_H / 2;
  if (from === "BEDROCK" && to === "ENC") {
    // Arc over Guardrails, used only when Bedrock ran without a grounding check.
    return `M${a.x + NODE_W / 2},${a.y} C${a.x + 140},-30 ${x2 - 20},${y2 - 120} ${x2},${y2 - 10}`;
  }
  const mid = (x1 + x2) / 2;
  return `M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`;
}

export function TraceGraph({ done, running, trace, complete, failed, architecture = false }: {
  done: Set<NodeId>;
  running?: NodeId;
  trace?: TraceItem;
  /** The full backend trace has been replayed: anything not executed was skipped. */
  complete: boolean;
  failed?: boolean;
  /** Static map of every route, with each node's role instead of a run state. */
  architecture?: boolean;
}) {
  if (architecture) return <ArchitectureGraph />;
  const state = (id: NodeId): NodeState => {
    if (done.has(id)) return "done";
    if (running === id) return failed ? "failed" : "running";
    if (complete) return "skipped";
    return "idle";
  };

  return (
    <div className="graph-scroll" tabIndex={0} aria-label="Request path through AWS (scrolls sideways)">
      <div className="graph" style={{ width: GRAPH_W, height: GRAPH_H }}>
        <svg className="graph-edges" width={GRAPH_W} height={GRAPH_H} aria-hidden>
          {EDGES.map(([from, to]) => {
            const on = edgeIsOn(from, to, done);
            const live = done.has(from) && running === to;
            return <path key={`${from}-${to}`} d={edgePath(from, to)}
              className={`edge${on ? " on" : ""}${live ? " live" : ""}${complete && !on ? " off" : ""}`} />;
          })}
        </svg>
        {NODES.map((node) => {
          const s = state(node.id);
          const Icon = LUCIDE[node.id];
          return (
            <div key={node.id} className={`node node-${s}`} style={{ left: node.x, top: node.y, width: NODE_W, height: NODE_H }}
              aria-label={`${node.title}: ${s === "done" ? "ran" : s}`}>
              <span className="node-icon">
                {node.icon ? <img src={node.icon} alt="" width={22} height={22} /> : Icon && <Icon size={20} strokeWidth={1.5} />}
              </span>
              <span className="node-title">{node.title}</span>
              {s === "done" && <span className="node-mark ok"><Check size={14} strokeWidth={2} /></span>}
              {s === "failed" && <span className="node-mark bad"><X size={14} strokeWidth={2} /></span>}
            </div>
          );
        })}
      </div>
      {complete && trace && <StepNotes trace={trace} done={done} />}
    </div>
  );
}

function ArchitectureGraph() {
  return (
    <div className="graph-scroll" tabIndex={0} aria-label="Every route a message can take (scrolls sideways)">
      <div className="graph" style={{ width: GRAPH_W, height: GRAPH_H }}>
        <svg className="graph-edges" width={GRAPH_W} height={GRAPH_H} aria-hidden>
          {EDGES.map(([from, to]) => <path key={`${from}-${to}`} d={edgePath(from, to)} className="edge arch" />)}
        </svg>
        {NODES.map((node) => {
          const Icon = LUCIDE[node.id];
          return (
            <div key={node.id} className="node node-arch" title={node.role}
              style={{ left: node.x, top: node.y, width: NODE_W, height: NODE_H }}>
              <span className="node-icon">
                {node.icon ? <img src={node.icon} alt="" width={22} height={22} /> : Icon && <Icon size={20} strokeWidth={1.5} />}
              </span>
              <span className="node-title">{node.title}</span>
            </div>
          );
        })}
      </div>
      <ul className="step-notes">
        {NODES.map((n) => <li key={n.id}><span>{n.title}</span><span className="muted">{n.role}</span></li>)}
      </ul>
    </div>
  );
}

function StepNotes({ trace, done }: { trace: TraceItem; done: Set<NodeId> }) {
  const notes = NODES.filter((n) => done.has(n.id)).map((n) => [n.title, nodeDetail(n.id, trace)] as const)
    .filter(([, detail]) => detail);
  if (!notes.length) return null;
  return (
    <ul className="step-notes">
      {notes.map(([title, detail]) => <li key={title}><span>{title}</span><span className="mono">{detail}</span></li>)}
    </ul>
  );
}

export function TraceStrip({ trace }: { trace?: TraceItem }) {
  if (!trace) return <p className="strip-empty mono">Send an SMS to see its real path: every lit step comes from the trace the Lambda wrote.</p>;
  return (
    <dl className="trace-strip mono">
      <div><dt>Latency</dt><dd>{trace.latency_ms} ms</dd></div>
      <div><dt>Segments</dt><dd>{trace.segments} SMS{trace.raw_segments && trace.raw_segments > trace.segments ? ` (was ${trace.raw_segments})` : ""}</dd></div>
      <div><dt>Encoding</dt><dd>{trace.encoding}</dd></div>
      <div><dt>Source</dt><dd>{replySource(trace)}</dd></div>
      <div><dt>AWS cost</dt><dd>₹{Number(trace.cost_inr).toFixed(5)}</dd></div>
    </dl>
  );
}
