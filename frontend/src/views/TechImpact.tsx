import { useState } from "react";
import { ArrowUpRight } from "lucide-react";
import { TraceGraph } from "@/components/TraceGraph";
import type { StatsSummary } from "@/lib/api";
import { inr, useHealth, useStats } from "@/lib/queries";

export type TechTab = "architecture" | "impact" | "trust";
const TABS: { id: TechTab; label: string }[] = [
  { id: "architecture", label: "Architecture" },
  { id: "impact", label: "Live impact" },
  { id: "trust", label: "Data & Trust" },
];

export function TechImpact({ tab, onTab }: { tab: TechTab; onTab: (t: TechTab) => void }) {
  return (
    <div className="view">
      <header className="section-head"><h1>Tech & Impact</h1></header>
      <div className="subtabs" role="tablist" aria-label="Tech and impact sections">
        {TABS.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} className={tab === t.id ? "selected" : undefined}
            onClick={() => onTab(t.id)}>{t.label}</button>
        ))}
      </div>
      {tab === "architecture" && <Architecture />}
      {tab === "impact" && <Impact />}
      {tab === "trust" && <Trust />}
    </div>
  );
}

const SERVICES: [string, string][] = [
  ["API Gateway (HTTP API)", "Public HTTPS door: webhooks from the SMS gateway phone, missed calls and this site; GET endpoints for this dashboard."],
  ["Lambda × 4 (Python 3.12, arm64)", "Ingest checks the secret and rate limit, then queues. Worker answers. AlertPoller runs on a schedule. Telemetry serves this site."],
  ["SQS + dead-letter queue", "Absorbs bursts; the worker takes 5 at a time, at most 5 in parallel. Failures retry 3 times, then park in the DLQ for 14 days."],
  ["DynamoDB (one table, on-demand)", "Cache, rate limits, conversations, traces, contacts, scam campaigns, deadline cases, check-ins. Items expire by TTL. Shared items use versioned conditional writes."],
  ["Bedrock (Nova)", "Only for free-text questions (with 3 data tools) and for scam texts the rules can't label. Everything else is rules: faster, cheaper, predictable."],
  ["Bedrock Guardrails", "Contextual grounding check: an answer not supported by the tool data is replaced with a helpline referral."],
  ["EventBridge Scheduler", "Every 15 minutes: official SACHET disaster alerts, overdue-deadline reminders, missed check-ins. Shown in traces as EVENTBRIDGE → LAMBDA."],
  ["CloudWatch", "Custom metrics (answers, latency, tokens) and a dashboard with Lambda errors and DLQ depth."],
  ["S3 + CloudFront", "This site: private bucket, served only through CloudFront."],
  ["AWS SAM / CloudFormation", "One template builds all of it. Dev and live stacks run side by side."],
];

function Architecture() {
  const all = new Set(["SMS", "API", "SQS", "LAMBDA", "DDB", "BEDROCK", "GUARD", "DATA", "ENC", "REPLY", "ALERT"] as const);
  return (
    <>
      <section className="panel trace-panel">
        <header className="panel-head"><h2>Request path</h2><span className="mono muted">every route a message can take</span></header>
        <TraceGraph done={new Set(all)} complete={false} architecture />
        <p className="mono muted arch-note">Scheduled path: EventBridge → Lambda (AlertPoller) → DynamoDB → SMS encoder → Alert SMS</p>
      </section>
      <section className="panel">
        <ul className="service-lines">
          {SERVICES.map(([k, v]) => <li key={k}><b>{k}</b><span>{v}</span></li>)}
        </ul>
        <p className="muted arch-note">Amazon SNS is wired in code (with a DLT template) as the production SMS route. The live demo sends through an Android SMS gateway instead.</p>
      </section>
    </>
  );
}

const TOPIC_LABELS: Record<string, string> = {
  prices: "Mandi prices", weather: "Weather", schemes: "Schemes & helplines", community: "Community reports",
  safety: "Safety & SOS", air: "Air quality", msp: "MSP", certificates: "Certificates", alerts: "Disaster alerts",
  rights: "Rights & wages", trains: "Trains", menu: "Menu / help", other: "Other", scams: "Scam checks", checkin: "Daily check-in", deadlines: "Deadline Watch",
};
const SCRIPT_LABELS: Record<string, string> = { latin: "English letters", devanagari: "देवनागरी", none: "Missed call (no text)" };

function Impact() {
  const { data, isError } = useStats();
  const [range, setRange] = useState<"today" | "all_time">("today");
  if (isError) return <p className="error-text" role="alert">Can't reach the stats API right now.</p>;
  if (!data) return <p className="muted mono">Loading live data…</p>;
  const s: StatsSummary = data[range];
  const empty = s.answered === 0;
  return (
    <div className="impact">
      <div className="segmented" role="group" aria-label="Time range">
        {(["today", "all_time"] as const).map((r) => (
          <button key={r} type="button" aria-pressed={range === r} className={range === r ? "selected" : undefined} onClick={() => setRange(r)}>
            {r === "today" ? "Today" : "All time"}
          </button>
        ))}
      </div>
      {empty ? <p className="panel empty">No messages answered {range === "today" ? "yet today" : "yet"}. Send one from the Experience tab.</p> : (
        <>
          <div className="impact-hero">
            <div className="panel"><span className="hero-num mono">{s.answered}</span><span>questions answered</span></div>
            <div className="panel"><span className="hero-num mono">{s.one_sms_pct == null ? "No data" : `${s.one_sms_pct}%`}</span><span>replies that fit in one SMS</span></div>
          </div>
          <div className="impact-three">
            <Stat k="Average reply time" v={s.avg_latency_ms == null ? undefined : `${Math.round(s.avg_latency_ms)} ms`} />
            <Stat k="AWS cost per answer" v={inr(s.aws_cost_per_answer_inr, 5)} />
            <Stat k="Real phones · browser" v={`${s.real_phone} · ${s.web_demo}`} />
          </div>
          <div className="impact-two">
            <Bars title="What people ask" data={s.topics} labels={TOPIC_LABELS} />
            <Bars title="How they type" data={s.scripts} labels={SCRIPT_LABELS} />
          </div>
        </>
      )}
      <Week days={data.last_7_days} />
    </div>
  );
}

function Stat({ k, v }: { k: string; v?: string }) {
  return <div className="panel stat"><span className="muted">{k}</span><b className="mono">{v ?? "No data"}</b></div>;
}

function Bars({ title, data, labels }: { title: string; data: Record<string, number>; labels: Record<string, string> }) {
  const rows = Object.entries(data).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...rows.map(([, n]) => n));
  return (
    <section className="panel bars" aria-label={title}>
      <h3>{title}</h3>
      {rows.length === 0 ? <p className="muted">Nothing yet.</p> : (
        <ul>
          {rows.map(([k, n]) => (
            <li key={k}>
              <span className="bar-label">{labels[k] ?? k}</span>
              <span className="bar-track"><span className="bar-fill" style={{ width: `${(n / max) * 100}%` }} /></span>
              <span className="mono bar-n">{n}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Week({ days }: { days: { date: string; answered: number }[] }) {
  const max = Math.max(1, ...days.map((d) => d.answered));
  return (
    <section className="panel week" aria-label="Answers over the last 7 days">
      <h3>Last 7 days</h3>
      <div className="week-bars" role="table">
        {days.map((d) => (
          <div key={d.date} role="row" className="week-col" title={`${d.date}: ${d.answered}`}>
            <span className="mono week-n" role="cell">{d.answered}</span>
            <span className="week-track"><span className={`week-fill${d.answered ? "" : " zero"}`} style={{ height: `${(d.answered / max) * 100}%` }} /></span>
            <span className="mono muted week-d" role="cell">{d.date.slice(5)}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

const SOURCES: { name: string; what: string; freq: string; url: string }[] = [
  { name: "AGMARKNET via data.gov.in", what: "Mandi prices", freq: "Live; answers cached up to 6 h", url: "https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi" },
  { name: "CPCB monitors via data.gov.in", what: "Air quality", freq: "Live, hourly", url: "https://data.gov.in" },
  { name: "Open-Meteo", what: "2-day rain and temperature", freq: "Live; cached up to 3 h", url: "https://open-meteo.com" },
  { name: "NDMA SACHET (CAP feed)", what: "Official disaster alerts", freq: "Read every 15 min by EventBridge", url: "https://sachet.ndma.gov.in/cap_public_website/rss/rss_india.xml" },
  { name: "Aaple Sarkar / Maharashtra RTS Act", what: "Certificate time limits and appeal officers", freq: "Fixed table, checked 16 Dec 2026", url: "https://aaplesarkar.mahaonline.gov.in/" },
  { name: "PM-KISAN and scheme pages", what: "Schemes, pensions, helplines", freq: "Fixed verified file", url: "https://pmkisan.gov.in/" },
  { name: "RailRadar API (third-party, crowdsourced)", what: "Next trains and live delay", freq: "Live; cached 3-10 min; 139 as fallback", url: "https://railradar.in/docs" },
  { name: "India Post directory via data.gov.in", what: "PIN codes", freq: "Cached 30 days", url: "https://data.gov.in" },
];

function Trust() {
  const health = useHealth();
  return (
    <div className="trust">
      <section className="panel">
        <h2>Where answers come from</h2>
        <table className="source-table">
          <thead><tr><th>Source</th><th>Used for</th><th>Freshness</th></tr></thead>
          <tbody>
            {SOURCES.map((s) => (
              <tr key={s.name}>
                <td><a href={s.url} target="_blank" rel="noreferrer">{s.name} <ArrowUpRight size={14} strokeWidth={1.5} /></a></td>
                <td>{s.what}</td><td className="muted">{s.freq}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <div className="trust-two">
        <section className="panel">
          <h2>How answers stay grounded</h2>
          <ul className="plain-list">
            <li>Prices, deadlines, legal sections and scam rules come from fixed tables or official feeds, never from the model.</li>
            <li>Bedrock can only answer by calling data tools. Guardrails then checks the answer is supported by that data, or replaces it with a helpline.</li>
            <li>If Bedrock fails, the reply is fixed, checked text with the official website.</li>
            <li>Scam checks never say a message is "safe".</li>
            <li>Every reply is fitted to one SMS by a deterministic encoder.</li>
          </ul>
        </section>
        <section className="panel">
          <h2>Privacy</h2>
          <ul className="plain-list">
            <li>Phone numbers are masked in traces; scam numbers are partly hidden.</li>
            <li>Scam reporters are stored as one-way hashes and never shown.</li>
            <li>Traces expire after 7 days. Real-phone traces never appear on this site.</li>
            <li>Trusted contacts are stored only to send alerts.</li>
            <li>This site never texts real numbers.</li>
          </ul>
          {health.data && <p className="mono muted">Backend: {health.data.region} · SMS mode {health.data.sms_mode}</p>}
        </section>
      </div>
    </div>
  );
}
