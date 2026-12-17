import type { ScamCampaign } from "@/lib/api";
import { ago, isSpreading, useScams, WARN_AT } from "@/lib/queries";

export function ScamRadar() {
  const { data, isError, isLoading } = useScams();
  const campaigns = (data?.campaigns ?? []).slice().sort((a, b) => b.last_seen - a.last_seen);
  const t = data?.totals;

  return (
    <div className="view">
      <header className="section-head">
        <h1>Scam Radar</h1>
        <p className="muted">Every forwarded scam is a report. Reports that look alike become one campaign. Refreshes every 6 s.</p>
      </header>
      {isError && <p className="error-text" role="alert">Can't reach the Scam Radar API right now.</p>}
      {isLoading && <p className="muted mono">Loading live data…</p>}

      {t && (
        <div className="hero-row panel">
          <div className="hero-main"><span className="hero-num mono">{t.checks_today}</span><span>messages checked today</span></div>
          <dl className="hero-side">
            <div><dt>flagged as scams</dt><dd className="mono">{t.high_risk_today}</dd></div>
            <div><dt>active campaigns (7 days)</dt><dd className="mono">{t.campaigns_active}</dd></div>
            <div><dt>neighbours warned today</dt><dd className="mono">{t.warnings_sent_today}</dd></div>
          </dl>
        </div>
      )}

      {data && (
        <div className="radar-grid">
          <DistrictList campaigns={campaigns} />
          <div className="campaigns">
            {campaigns.length === 0 && <p className="panel empty">No scam reports this week. Forward one from the Experience tab.</p>}
            {campaigns.slice(0, 6).map((c) => <CampaignCard key={c.id} c={c} />)}
          </div>
        </div>
      )}

      {campaigns[0] && <Evolution c={campaigns[0]} />}

      <p className="footnote mono">Numbers partly hidden. Reporters never shown. Lost money? Call 1930.</p>
    </div>
  );
}

function DistrictList({ campaigns }: { campaigns: ScamCampaign[] }) {
  const rows = new Map<string, { campaigns: number; last: number }>();
  for (const c of campaigns) {
    for (const d of c.districts) {
      const r = rows.get(d) ?? { campaigns: 0, last: 0 };
      r.campaigns += 1;
      r.last = Math.max(r.last, c.last_seen);
      rows.set(d, r);
    }
  }
  const list = [...rows.entries()].sort((a, b) => b[1].last - a[1].last);
  return (
    <section className="panel district-list" aria-label="District activity">
      <h2>District activity</h2>
      {list.length === 0 ? (
        <p className="empty muted">No district data yet. A district is attached when a real phone that subscribed with ALERT ON reports a scam.</p>
      ) : (
        <table>
          <thead><tr><th>District</th><th>Campaigns</th><th>Last seen</th></tr></thead>
          <tbody>
            {list.map(([d, r]) => <tr key={d}><td>{d}</td><td className="mono">{r.campaigns}</td><td className="mono">{ago(r.last)}</td></tr>)}
          </tbody>
        </table>
      )}
    </section>
  );
}

function CampaignCard({ c }: { c: ScamCampaign }) {
  const spreading = isSpreading(c);
  return (
    <article className={`panel campaign${spreading ? " spreading" : ""}`}>
      <header>
        <h3>{c.label}</h3>
        <div className="tags">
          <span className={`tag ${c.risk === "HIGH" ? "danger" : c.risk === "MEDIUM" ? "warn" : "neutral"}`}>{c.risk}</span>
          {spreading && <span className="tag warn">SPREADING</span>}
        </div>
      </header>
      <p className="mono campaign-stats">{c.phones} {c.phones === 1 ? "phone" : "phones"} · {c.reports} {c.reports === 1 ? "report" : "reports"} · first seen {ago(c.first_seen)}</p>
      <dl className="campaign-facts">
        {c.districts.length > 0 && <div><dt>Districts</dt><dd>{c.districts.join(", ")}</dd></div>}
        {c.numbers.length > 0 && <div><dt>Numbers</dt><dd className="mono">{c.numbers.slice(0, 3).join(" · ")}</dd></div>}
        {c.domains.length > 0 && <div><dt>Links</dt><dd className="mono">{c.domains.slice(0, 3).join(" · ")}</dd></div>}
      </dl>
    </article>
  );
}

function Evolution({ c }: { c: ScamCampaign }) {
  const steps = [
    { k: "First report", v: ago(c.first_seen), on: true },
    { k: "Reworded copies matched", v: `${c.reports} reports`, on: c.reports > 1 },
    { k: `Threshold reached (${WARN_AT} phones)`, v: `${c.phones} phones in 24 h`, on: c.phones >= WARN_AT },
    { k: "Warning sent", v: c.warned ? `${c.warned} SMS` : "none yet", on: c.warned > 0 },
  ];
  return (
    <section className="panel evolution" aria-label="How a campaign grows">
      <h2>How a campaign grows <span className="muted">· latest: {c.label}</span></h2>
      <ol>
        {steps.map((s) => (
          <li key={s.k} className={s.on ? "on" : undefined}><span className="evo-k">{s.k}</span><span className="mono evo-v">{s.v}</span></li>
        ))}
      </ol>
    </section>
  );
}
