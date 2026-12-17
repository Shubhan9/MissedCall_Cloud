import gateway from "@/assets/aws/Amazon-API-Gateway.svg";
import sqs from "@/assets/aws/Amazon-Simple-Queue-Service.svg";
import lambda from "@/assets/aws/AWS-Lambda.svg";
import dynamodb from "@/assets/aws/Amazon-DynamoDB.svg";
import bedrock from "@/assets/aws/Amazon-Bedrock.svg";
import type { TraceItem } from "@/lib/api";

export type NodeId = "SMS" | "API" | "SQS" | "LAMBDA" | "DDB" | "BEDROCK" | "GUARD" | "DATA" | "ENC" | "REPLY" | "ALERT";
export type NodeState = "idle" | "running" | "done" | "skipped" | "failed";

/** Layout of the request graph: a fixed canvas, scrolled sideways on small screens. */
export const GRAPH_W = 1212;
export const GRAPH_H = 330;
export const NODE_W = 118;
export const NODE_H = 58;

export const NODES: { id: NodeId; title: string; role: string; icon?: string; x: number; y: number }[] = [
  { id: "SMS", title: "SMS in", role: "Keypad phone, or this browser", x: 0, y: 140 },
  { id: "API", title: "API Gateway", role: "Receives the text over HTTPS", icon: gateway, x: 156, y: 140 },
  { id: "SQS", title: "SQS", role: "Queues it, retries, dead-letter queue", icon: sqs, x: 312, y: 140 },
  { id: "LAMBDA", title: "Lambda", role: "Understands the text, picks a service", icon: lambda, x: 468, y: 140 },
  { id: "DDB", title: "DynamoDB", role: "Cache, campaigns, cases, check-ins", icon: dynamodb, x: 468, y: 16 },
  { id: "BEDROCK", title: "Bedrock", role: "Free-text questions, with data tools", icon: bedrock, x: 634, y: 72 },
  { id: "GUARD", title: "Guardrails", role: "Blocks answers not in the data", icon: bedrock, x: 780, y: 72 },
  { id: "DATA", title: "Rules + data", role: "Fixed rules, official data feeds", x: 707, y: 206 },
  { id: "ENC", title: "SMS encoder", role: "Fits the reply in one SMS", x: 936, y: 140 },
  { id: "REPLY", title: "Reply", role: "One SMS back to the phone", x: 1082, y: 140 },
  { id: "ALERT", title: "Alert SMS", role: "Family or neighbours (simulated here)", x: 936, y: 264 },
];

export const EDGES: [NodeId, NodeId][] = [
  ["SMS", "API"], ["API", "SQS"], ["SQS", "LAMBDA"], ["LAMBDA", "DDB"],
  ["LAMBDA", "BEDROCK"], ["BEDROCK", "GUARD"], ["GUARD", "ENC"], ["BEDROCK", "ENC"],
  ["LAMBDA", "DATA"], ["DATA", "ENC"], ["ENC", "REPLY"], ["LAMBDA", "ALERT"],
];

/** Nodes the backend trace says actually ran, in the order the request touched them. */
export function executedNodes(trace: TraceItem): NodeId[] {
  const steps = trace.pipeline_steps ?? [];
  const has = (s: string) => steps.includes(s);
  const out: NodeId[] = ["SMS"];
  if (has("API_GW")) out.push("API");
  if (has("SQS")) out.push("SQS");
  if (has("LAMBDA")) out.push("LAMBDA");
  if (steps.some((s) => s.startsWith("DDB_"))) out.push("DDB");
  if (has("BEDROCK")) out.push("BEDROCK");
  if (has("GUARDRAIL")) out.push("GUARD");
  if (!has("BEDROCK") && !has("DDB_HIT")) out.push("DATA");
  if (steps.some((s) => s === "SOS_FANOUT" || s === "SCAM_WARNING" || s === "FAMILY_SMS")) out.push("ALERT");
  if (has("GSM_GUARD")) out.push("ENC");
  if (has("SMS_OUT")) out.push("REPLY");
  return out;
}

export function edgeIsOn(from: NodeId, to: NodeId, done: Set<NodeId>) {
  if (!done.has(from) || !done.has(to)) return false;
  if (from === "BEDROCK" && to === "ENC") return !done.has("GUARD");
  return true;
}

/** What DynamoDB did for this request, from the step the worker recorded. */
const DDB_DETAIL: Record<string, string> = {
  DDB_HIT: "Cache hit: saved answer",
  DDB_MISS: "Cache miss: fresh lookup",
  DDB_SCAM: "Report added to a scam campaign",
  DDB_CASES: "Deadline case saved",
  DDB_CHECKIN: "Check-in updated",
  DDB_SAFE: "Trusted contacts read",
  DDB_ALERTS: "Alert subscription",
  DDB_AQI: "Air-quality cache",
  DDB_REPORTS: "Community reports",
  DDB_TRAINS: "Train data cache (RailRadar)",
};

export function nodeDetail(id: NodeId, trace?: TraceItem): string | undefined {
  if (!trace) return undefined;
  const steps = trace.pipeline_steps ?? [];
  if (id === "DDB") return steps.filter((s) => s.startsWith("DDB_")).map((s) => DDB_DETAIL[s] ?? s).join(" · ");
  if (id === "BEDROCK" && trace.tokens) return `${trace.tokens} tokens`;
  if (id === "ALERT") {
    if (steps.includes("SCAM_WARNING")) return `${trace.scam_warnings ?? 0} neighbour warnings`;
    if (steps.includes("FAMILY_SMS")) return `${trace.family_alerts ?? 0} family SMS`;
    if (steps.includes("SOS_FANOUT")) return `${trace.sos_alerts ?? 0} SOS SMS`;
  }
  if (id === "ENC") return `${trace.segments} SMS · ${trace.encoding}`;
  if (id === "DATA") {
    if (steps.includes("DDB_SCAM")) return "Scam pattern rules";
    if (steps.includes("DDB_CASES")) return "RTS Act time limits";
    if (steps.includes("DDB_CHECKIN") || steps.includes("DDB_SAFE")) return "Safety rules";
    if (steps.includes("DDB_TRAINS")) return "RailRadar live train API";
    if (trace.mandi_record) return trace.mandi_record.source;
  }
  return undefined;
}

export function replySource(trace: TraceItem): string {
  const steps = trace.pipeline_steps ?? [];
  if (steps.includes("DDB_HIT")) return "Cache (saved official answer)";
  if (steps.includes("BEDROCK") && steps.includes("GUARDRAIL")) return "Bedrock + Guardrails";
  if (steps.includes("BEDROCK")) return "Bedrock";
  if (steps.includes("DDB_TRAINS")) return "RailRadar (crowdsourced, live)";
  return "Rules + official data";
}

export function charCount(text: string) {
  return [...text].length;
}
