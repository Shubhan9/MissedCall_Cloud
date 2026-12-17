export type ChannelType = "SMS" | "MISSED_CALL" | "EMULATOR";
export type LangMode = "auto" | "mr-latn" | "hi-latn" | "en" | "mr-deva" | "hi-deva";

export interface WebhookPayload {
  phone: string;
  channel: ChannelType;
  text: string;
  lang: LangMode;
  simulate_rupee_trap: boolean;
  session?: string;
}

export interface WebhookResponse {
  status: string;
  trace_id: string;
  sqs_message_id: string;
}

export interface TraceItem {
  PK: string;
  SK: string;
  trace_id: string;
  channel: ChannelType;
  phone_masked: string;
  raw_query: string;
  intent: string;
  sos_alerts?: number;
  scam_warnings?: number;
  family_alerts?: number;
  scam_risk?: "HIGH" | "MEDIUM" | "LOW";
  scam_type?: string;
  guardrail?: string;
  reply: string;
  raw_llm_reply?: string;
  cache_hit: boolean;
  encoding: "GSM-7" | "UCS-2";
  units: number;
  segments: number;
  raw_encoding?: "GSM-7" | "UCS-2";
  raw_segments?: number;
  saved_segments_vs_raw?: number;
  tokens: number;
  latency_ms: number;
  cost_inr: number;
  status: string;
  pipeline_steps?: string[];
  mandi_record?: {
    source: string;
    market: string;
    commodity: string;
    arrival_date?: string;
    modal_price?: string;
  };
}

export interface TelemetryStats {
  total_queries: number;
  cache_hit_rate: number;
  avg_latency_ms: number;
  total_segments_saved: number;
  estimated_aws_cost_inr: number;
}

export interface TracesResponse {
  date: string;
  traces: TraceItem[];
  stats: TelemetryStats;
}

export interface HealthResponse {
  status: string;
  region: string;
  sms_mode: string;
  model?: string;
}

// `npm run demo` (Vite mode "demo") talks to the live stack without any .env file.
const LIVE_API = "https://uhkx78rqcc.execute-api.ap-south-1.amazonaws.com";
export const API_BASE_URL = (import.meta.env.VITE_API_URL || (import.meta.env.MODE === "demo" ? LIVE_API : "")).replace(/\/$/, "");
export const isLiveAwsConfigured = Boolean(API_BASE_URL);

const NOT_CONFIGURED = "VITE_API_URL is not set. Build with the API Gateway URL from the stack outputs.";

export async function fetchHealth(): Promise<HealthResponse> {
  if (!API_BASE_URL) throw new Error(NOT_CONFIGURED);
  const res = await fetch(`${API_BASE_URL}/health`);
  if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
  return res.json();
}

export async function fetchTraces(limit = 20): Promise<TracesResponse> {
  if (!API_BASE_URL) throw new Error(NOT_CONFIGURED);

  const res = await fetch(`${API_BASE_URL}/traces?limit=${limit}`);
  if (!res.ok) throw new Error(`Failed to fetch traces: ${res.status}`);
  return res.json();
}

export async function sendWebhook(payload: WebhookPayload): Promise<WebhookResponse> {
  if (!API_BASE_URL) throw new Error(NOT_CONFIGURED);

  const res = await fetch(`${API_BASE_URL}/webhook`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`Webhook failed (${res.status}): ${errText}`);
  }
  return res.json();
}

export interface StatsSummary {
  answered: number;
  real_phone: number;
  web_demo: number;
  missed_call: number;
  topics: Record<string, number>;
  scripts: Record<string, number>;
  one_sms_pct: number | null;
  avg_latency_ms: number | null;
  bedrock_answers: number;
  bedrock_tokens: number;
  cache_hits: number;
  sos_alerts: number;
  scam_checks?: number;
  scam_high?: number;
  scam_warnings?: number;
  checkins_ok?: number;
  checkins_missed?: number;
  family_alerts?: number;
  cases_late?: number;
  aws_cost_inr: number;
  aws_cost_per_answer_inr: number | null;
}

export interface StatsResponse {
  today: StatsSummary;
  all_time: StatsSummary;
  last_7_days: { date: string; answered: number }[];
  note: string;
}

export async function fetchStats(): Promise<StatsResponse> {
  if (!API_BASE_URL) throw new Error(NOT_CONFIGURED);
  const res = await fetch(`${API_BASE_URL}/stats`);
  if (!res.ok) throw new Error(`Stats failed: ${res.status}`);
  return res.json();
}

export interface ScamCampaign {
  id: string;
  type: string;
  label: string;
  risk: "HIGH" | "MEDIUM" | "LOW";
  reports: number;
  phones: number;
  first_seen: number;
  last_seen: number;
  districts: string[];
  sample: string;
  numbers: string[];
  domains: string[];
  warned: number;
}

export interface ScamsResponse {
  campaigns: ScamCampaign[];
  totals: { checks_today: number; high_risk_today: number; campaigns_active: number; warnings_sent_today: number };
  note?: string;
}

export async function fetchScams(): Promise<ScamsResponse> {
  if (!API_BASE_URL) throw new Error(NOT_CONFIGURED);
  const res = await fetch(`${API_BASE_URL}/scams`);
  if (!res.ok) throw new Error(`Scam Radar failed: ${res.status}`);
  return res.json();
}
