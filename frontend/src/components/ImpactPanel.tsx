import { useQuery } from "@tanstack/react-query";
import { fetchStats, isLiveAwsConfigured, type StatsSummary } from "@/lib/api";

const TOPIC_LABELS: Record<string, string> = {
  prices: "Mandi prices", weather: "Weather", schemes: "Schemes & helplines", community: "Water / train reports",
  safety: "Safety & SOS", air: "Air quality", msp: "MSP", certificates: "Certificates", alerts: "Disaster alerts", rights: "Rights & money", menu: "Menu / help", other: "Other",
  scams: "Scam checks", checkin: "Daily check-in", deadlines: "Deadline watch",
};
const SCRIPT_LABELS: Record<string, string> = { latin: "Typed in English letters", devanagari: "Typed in देवनागरी", none: "Missed call (no text)" };

function Bars({ title, data, labels }: { title: string; data: Record<string, number>; labels: Record<string, string> }) {
  const rows = Object.entries(data).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...rows.map(([, v]) => v));
  return (
    <div className="impact-bars">
      <h3>{title}</h3>
      {rows.length === 0 && <p className="impact-empty">No questions yet today.</p>}
      <ul>
        {rows.map(([key, value]) => (
          <li key={key} title={`${labels[key] ?? key}: ${value}`}>
            <span>{labels[key] ?? key}</span>
            <i style={{ width: `${(value / max) * 100}%` }} />
            <strong>{value}</strong>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Tile({ value, label }: { value: string; label: string }) {
  return <div className="impact-tile"><strong>{value}</strong><span>{label}</span></div>;
}

export function ImpactPanel() {
  const { data } = useQuery({ queryKey: ["stats"], queryFn: fetchStats, refetchInterval: 8000, enabled: isLiveAwsConfigured });
  if (!data) return null;
  const t: StatsSummary = data.today;
  const week = data.last_7_days;
  const weekMax = Math.max(1, ...week.map((d) => d.answered));
  return (
    <section className="impact-panel" aria-label="Live impact">
      <header>
        <h2>Live impact <small>from AWS, refreshes every few seconds</small></h2>
        <span>{data.all_time.answered.toLocaleString("en-IN")} questions answered since launch</span>
      </header>
      <div className="impact-tiles">
        <Tile value={t.answered.toLocaleString("en-IN")} label="answered today" />
        <Tile value={t.avg_latency_ms != null ? (t.avg_latency_ms < 1000 ? `${t.avg_latency_ms} ms` : `${(t.avg_latency_ms / 1000).toFixed(1)} s`) : "–"} label="AWS processing time per reply" />
        <Tile value={t.one_sms_pct != null ? `${t.one_sms_pct}%` : "–"} label="replies that fit 1 SMS" />
        <Tile value={t.aws_cost_per_answer_inr != null ? `₹${t.aws_cost_per_answer_inr.toFixed(4)}` : "–"} label="AWS cost per answer" />
        <Tile value={`${t.real_phone}`} label={`from real phones (${t.missed_call} missed calls)`} />
        <Tile value={`${t.scam_high ?? 0}`} label="scams flagged" />
        <Tile value={`${t.cases_late ?? 0}`} label="late applications flagged" />
        <Tile value={`${t.sos_alerts + (t.family_alerts ?? 0)}`} label="family alerted (SOS + missed check-ins)" />
      </div>
      <div className="impact-grid">
        <Bars title="What people asked today" data={t.topics} labels={TOPIC_LABELS} />
        <Bars title="How they asked" data={t.scripts} labels={SCRIPT_LABELS} />
        <div className="impact-bars">
          <h3>Last 7 days</h3>
          <div className="impact-week" role="table" aria-label="Questions answered per day">
            {week.map((d) => (
              <div key={d.date} role="row" title={`${d.date}: ${d.answered}`}>
                <strong role="cell">{d.answered}</strong>
                <i style={{ height: `${Math.max(2, (d.answered / weekMax) * 64)}px` }} />
                <span role="cell">{new Date(d.date + "T00:00:00").toLocaleDateString("en-IN", { weekday: "short" })}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
      <p className="impact-note">{data.note} Also on a CloudWatch dashboard.</p>
    </section>
  );
}
