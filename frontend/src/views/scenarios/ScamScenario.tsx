import { useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { Forward, Users } from "lucide-react";
import type { ScamCampaign, TraceItem } from "@/lib/api";
import { OTHER_SESSION_ID, type SmsController } from "@/lib/useSms";
import { isSpreading, useScams, WARN_AT } from "@/lib/queries";

export const SCAM_1 = "Dear Consumer your electricity power will be disconnected tonight at 9.30pm because your previous month bill was not updated. Please immediately contact our electricity officer 9876543210";
export const SCAM_2 = "DEAR CUSTOMER YOUR ELECTRICITY CONNECTION WILL BE CUT TODAY AT 9:30 PM AS LAST MONTH BILL IS NOT UPDATED. CALL ELECTRICITY OFFICER 9876543210 IMMEDIATELY";

function campaignFor(trace: TraceItem | undefined, campaigns: ScamCampaign[] | undefined) {
  if (!trace?.scam_type || !campaigns) return undefined;
  return campaigns.filter((c) => c.type === trace.scam_type).sort((a, b) => b.last_seen - a.last_seen)[0];
}

export function ScamScenario({ sms }: { sms: SmsController }) {
  const scams = useScams();
  const [a, setA] = useState<TraceItem>();
  const [b, setB] = useState<TraceItem>();
  const latest = b ?? a;
  const campaign = campaignFor(latest, scams.data?.campaigns);
  const merged = Boolean(a && b && campaign && campaign.phones >= WARN_AT);

  const forward = async (other: boolean) => {
    const t = await sms.send(other
      ? { text: SCAM_2, label: SCAM_2, who: "Citizen B · another phone", session: OTHER_SESSION_ID }
      : { text: SCAM_1, label: SCAM_1 });
    if (!t) return;
    (other ? setB : setA)(t);
    await scams.refetch();
  };

  return (
    <div className="scenario">
      <p className="eyebrow mono">The situation</p>
      <p className="lede">A keypad phone gets this SMS. The owner forwards it to the MissedCall number.</p>
      <blockquote className="sms-quote mono">{SCAM_1}</blockquote>

      <div className="actions">
        <button type="button" className="btn primary" disabled={sms.busy} onClick={() => void forward(false)}>
          <Forward size={18} strokeWidth={1.5} /> Forward suspicious SMS
        </button>
        <button type="button" className="btn" disabled={sms.busy || !a} onClick={() => void forward(true)}
          title={a ? undefined : "Forward the first SMS first"}>
          <Users size={18} strokeWidth={1.5} /> Simulate another citizen's report
        </button>
      </div>

      {latest && (
        <div className="result" aria-live="polite">
          <div className="result-row">
            <span className={`tag ${latest.scam_risk === "HIGH" ? "danger" : latest.scam_risk === "MEDIUM" ? "warn" : "neutral"}`}>
              {latest.scam_risk ? `${latest.scam_risk} RISK` : "CHECKED"}
            </span>
            {campaign && isSpreading(campaign) && <span className="tag warn">SPREADING</span>}
          </div>
          <dl className="result-facts">
            <div><dt>Campaign</dt><dd>{campaign?.label ?? (latest.scam_risk === "LOW" ? "No scam signs found (never called safe)" : "Saving…")}</dd></div>
            <div><dt>Phones reporting (24 h)</dt><dd className="mono">{campaign ? campaign.phones : "–"}</dd></div>
            <div><dt>Reports</dt><dd className="mono">{campaign ? campaign.reports : "–"}</dd></div>
          </dl>
        </div>
      )}

      {merged && campaign && <MergeDiagram a={a!} b={b!} campaign={campaign} />}

      <p className="sim-note mono">SIMULATED · no real SMS sent. Citizen B is a second browser session.</p>
    </div>
  );
}

function MergeDiagram({ b, campaign }: { a: TraceItem; b: TraceItem; campaign: ScamCampaign }) {
  const reduced = useReducedMotion();
  const warnings = b.scam_warnings ?? 0;
  const steps = [
    { k: "Same campaign", v: campaign.label },
    { k: "Independent reports", v: `${campaign.phones} phones` },
    { k: "Status", v: "SPREADING", tone: "warn" },
    {
      k: "District warning",
      v: warnings > 0
        ? `${warnings} subscribers warned (simulated)`
        : "Goes to ALERT subscribers where real phones reported. Browser reports carry no district.",
    },
  ];
  return (
    <div className="merge" aria-label="How the two reports became one campaign">
      <div className="merge-in">
        <span className="merge-src mono">Citizen A · electricity bill wording</span>
        <span className="merge-src mono">Citizen B · reworded copy</span>
      </div>
      <ol className="merge-steps">
        {steps.map((s, i) => (
          <motion.li key={s.k} className={s.tone ? `tone-${s.tone}` : undefined}
            initial={reduced ? false : { opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.2, delay: reduced ? 0 : i * 0.18, ease: "easeOut" }}>
            <span className="merge-k">{s.k}</span><span className="merge-v">{s.v}</span>
          </motion.li>
        ))}
      </ol>
    </div>
  );
}
