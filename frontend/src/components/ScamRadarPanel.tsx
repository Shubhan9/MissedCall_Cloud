import { useQuery } from "@tanstack/react-query";
import { Link2, MapPin, PhoneOff, Radar, Users } from "lucide-react";
import { fetchScams, isLiveAwsConfigured, type ScamCampaign } from "@/lib/api";

// A campaign warns district subscribers once this many different phones report it (SCAM_WARN_AT on the worker).
const WARN_AT = 2;

function ago(epoch: number) {
  const minutes = Math.max(0, Math.round((Date.now() / 1000 - epoch) / 60));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return hours < 24 ? `${hours} h ago` : `${Math.round(hours / 24)} d ago`;
}

function CampaignCard({ c }: { c: ScamCampaign }) {
  const spreading = c.phones >= WARN_AT;
  return (
    <li className="radar-card" data-spreading={spreading}>
      <div className="radar-card-top">
        <strong>{c.label}</strong>
        <span className={`radar-risk radar-risk-${c.risk.toLowerCase()}`}>{c.risk === "HIGH" ? "High risk" : c.risk === "MEDIUM" ? "Suspicious" : "Low"}</span>
      </div>
      <p className="radar-sample">“{c.sample}”</p>
      <div className="radar-meta">
        <span><Users size={13} />{c.phones} {c.phones === 1 ? "phone" : "phones"} · {c.reports} {c.reports === 1 ? "report" : "reports"}</span>
        <span>first seen {ago(c.first_seen)}</span>
        {c.districts.length > 0 && <span><MapPin size={13} />{c.districts.join(", ")}</span>}
        {c.numbers.length > 0 && <span><PhoneOff size={13} />{c.numbers.slice(0, 2).join(", ")}</span>}
        {c.domains.length > 0 && <span><Link2 size={13} />{c.domains.slice(0, 2).join(", ")}</span>}
      </div>
      {spreading && <p className="radar-spreading">Spreading: {c.warned > 0 ? `${c.warned} subscriber${c.warned === 1 ? "" : "s"} in the area warned by SMS` : "nearby subscribers get a warning SMS"}</p>}
    </li>
  );
}

export function ScamRadarPanel() {
  const { data, isError } = useQuery({ queryKey: ["scams"], queryFn: fetchScams, refetchInterval: 6000, enabled: isLiveAwsConfigured });
  if (!isLiveAwsConfigured) return null;
  const totals = data?.totals;
  const campaigns = (data?.campaigns ?? []).slice(0, 6);
  return (
    <section className="radar-panel" aria-label="Scam Radar">
      <header>
        <h2><Radar size={20} /> Scam Radar <small>live from AWS: reports from phones, grouped into campaigns</small></h2>
      </header>
      <div className="impact-tiles">
        <div className="impact-tile"><strong>{totals?.checks_today ?? "–"}</strong><span>messages checked today</span></div>
        <div className="impact-tile"><strong>{totals?.high_risk_today ?? "–"}</strong><span>flagged as scams</span></div>
        <div className="impact-tile"><strong>{totals?.campaigns_active ?? "–"}</strong><span>scam campaigns this week</span></div>
        <div className="impact-tile"><strong>{totals?.warnings_sent_today ?? "–"}</strong><span>neighbours warned by SMS today</span></div>
      </div>
      {isError && <p className="impact-empty">Scam Radar is not reachable right now.</p>}
      {data && campaigns.length === 0 && <p className="radar-empty">No scams reported yet. Forward a suspicious SMS to the number, or try the example on the phone.</p>}
      {campaigns.length > 0 && <ul className="radar-list">{campaigns.map((c) => <CampaignCard key={c.id} c={c} />)}</ul>}
      <p className="impact-note">Numbers are partly hidden. Reporters are never shown. Lost money? Call 1930.</p>
    </section>
  );
}
