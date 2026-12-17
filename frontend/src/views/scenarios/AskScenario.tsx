import type { SmsController } from "@/lib/useSms";
import { replySource } from "@/lib/trace";

const CHIPS = ["hava thane", "soyabean msp", "Pension kaise milega?", "उत्पन्नाचा दाखला कसा काढायचा", "ROJGAR MAHARASHTRA", "KANDA LASALGAON", "TRAIN NASHIK MUMBAI"];

export function AskScenario({ sms, onAsk }: { sms: SmsController; onAsk: (cmd: string) => void }) {
  const t = sms.phase === "idle" ? sms.trace : undefined;
  return (
    <div className="scenario">
      <p className="eyebrow mono">Ask anything</p>
      <p className="lede">Commands or plain questions, in Marathi, Hindi or English, typed in any script.</p>
      <div className="chips">
        {CHIPS.map((c) => (
          <button key={c} type="button" className="chip mono" disabled={sms.busy} onClick={() => onAsk(c)}>{c}</button>
        ))}
      </div>
      {t && (
        <dl className="result result-facts">
          <div><dt>Understood as</dt><dd className="mono">{t.intent}</dd></div>
          <div><dt>Answered from</dt><dd>{replySource(t)}</dd></div>
          {t.mandi_record && (
            <div><dt>Market data</dt><dd className="mono">{t.mandi_record.market} · {t.mandi_record.arrival_date ?? "date n/a"} · {t.mandi_record.source}</dd></div>
          )}
          {t.tokens > 0 && <div><dt>Bedrock tokens</dt><dd className="mono">{t.tokens}</dd></div>}
          <div><dt>Reply</dt><dd className="mono">{t.segments} SMS · {t.encoding} · {t.latency_ms} ms</dd></div>
        </dl>
      )}
      <p className="sim-note mono">SIMULATED · answered by the real backend; no real SMS sent.</p>
    </div>
  );
}
