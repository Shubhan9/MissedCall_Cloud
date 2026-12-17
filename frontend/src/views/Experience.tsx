import { useRef, useState } from "react";
import { ArrowRight, BookOpen, CloudSun, Landmark, MapPin, ShieldAlert, TrainFront } from "lucide-react";
import { Phone } from "@/components/Phone";
import { TraceGraph, TraceStrip } from "@/components/TraceGraph";
import { useSms } from "@/lib/useSms";
import { ScamScenario } from "@/views/scenarios/ScamScenario";
import { DeadlineScenario } from "@/views/scenarios/DeadlineScenario";
import { CheckinScenario } from "@/views/scenarios/CheckinScenario";
import { AskScenario } from "@/views/scenarios/AskScenario";

type Scenario = "scam" | "deadline" | "checkin" | "ask";

const CARDS: { id: Scenario; n: string; title: string; line: string }[] = [
  { id: "scam", n: "01", title: "Scam Radar", line: "Stop a scam before it spreads." },
  { id: "deadline", n: "02", title: "Deadline Watch", line: "Know when waiting becomes a violation." },
  { id: "checkin", n: "03", title: "Family Check-in", line: "One missed call. Peace of mind." },
];

/** Only commands the worker answers today (all verified against the live stack). */
const SERVICES: { group: string; icon: typeof CloudSun; items: { label: string; cmd: string }[] }[] = [
  { group: "Agriculture", icon: CloudSun, items: [
    { label: "Mandi prices", cmd: "KANDA LASALGAON" },
    { label: "MSP", cmd: "soyabean msp" },
    { label: "2-day weather", cmd: "MAUSAM NASHIK" },
  ] },
  { group: "Citizen services", icon: Landmark, items: [
    { label: "Certificates", cmd: "उत्पन्नाचा दाखला कसा काढायचा" },
    { label: "Pensions & schemes", cmd: "Pension kaise milega?" },
    { label: "Ration entitlement", cmd: "RATION PHH 4" },
  ] },
  { group: "Trains", icon: TrainFront, items: [
    { label: "Next trains, A to B", cmd: "TRAIN NASHIK MUMBAI" },
    { label: "Live delay of a train", cmd: "TRAIN 12110" },
  ] },
  { group: "Local", icon: MapPin, items: [
    { label: "Air quality", cmd: "hava thane" },
    { label: "Official disaster alerts", cmd: "ALERT THANE" },
    { label: "Jobs", cmd: "ROJGAR MAHARASHTRA" },
    { label: "PIN code lookup", cmd: "PIN 400601" },
  ] },
  { group: "Safety", icon: ShieldAlert, items: [
    { label: "Check a number", cmd: "CHECK 9876543210" },
    { label: "SOS to family", cmd: "SOS" },
    { label: "Menu", cmd: "HELP" },
  ] },
];

export function Experience() {
  const sms = useSms();
  const [scenario, setScenario] = useState<Scenario>("scam");
  const liveRef = useRef<HTMLElement>(null);

  const pick = (id: Scenario) => {
    if (sms.busy || id === scenario) return;
    sms.reset();
    setScenario(id);
  };

  const ask = (cmd: string) => {
    if (sms.busy) return;
    if (scenario !== "ask") { sms.reset(); setScenario("ask"); }
    liveRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    void sms.send({ text: cmd, typeIt: true });
  };

  const complete = Boolean(sms.trace) && sms.phase === "idle";

  return (
    <div className="view">
      <div className="scenario-row" role="group" aria-label="Choose a scenario">
        {CARDS.map((c) => (
          <button key={c.id} type="button" className={`scenario-card${scenario === c.id ? " selected" : ""}`}
            aria-pressed={scenario === c.id} disabled={sms.busy && scenario !== c.id} onClick={() => pick(c.id)}>
            <span className="scenario-n mono">{c.n}</span>
            <span className="scenario-title">{c.title}</span>
            <span className="scenario-line">{c.line}</span>
          </button>
        ))}
      </div>

      <section ref={liveRef} className={`live live-${scenario}`} aria-label="Live experience">
        {scenario === "checkin" ? <CheckinScenario sms={sms} /> : (
          <>
            <Phone sms={sms} />
            <div className="panel scenario-panel" aria-live="polite">
              {scenario === "scam" && <ScamScenario sms={sms} />}
              {scenario === "deadline" && <DeadlineScenario sms={sms} />}
              {scenario === "ask" && <AskScenario sms={sms} onAsk={ask} />}
            </div>
          </>
        )}
      </section>

      <section className="panel trace-panel" aria-label="Behind this SMS">
        <header className="panel-head">
          <h2>Behind this SMS</h2>
          <span className="mono muted">{sms.phase === "sent" ? "Request in flight…" : complete ? "Recorded by the Lambda for this message" : "Waiting for a message"}</span>
        </header>
        <TraceGraph done={sms.done} running={sms.running} trace={sms.trace} complete={complete} failed={Boolean(sms.error) && sms.phase === "idle"} />
        <TraceStrip trace={complete ? sms.trace : undefined} />
      </section>

      <section className="services" aria-label="Everything else, by SMS">
        <header className="section-head">
          <h2>Everything else, by SMS</h2>
          <p className="muted">Each one is a real command. Click to send it from the phone above.</p>
        </header>
        <div className="service-grid">
          {SERVICES.map((g) => (
            <div key={g.group} className="panel service-group">
              <h3><g.icon size={18} strokeWidth={1.5} /> {g.group}</h3>
              <ul>
                {g.items.map((it) => (
                  <li key={it.label}>
                    <button type="button" className="service-item" disabled={sms.busy} onClick={() => ask(it.cmd)}>
                      <span>{it.label}</span>
                      <span className="mono muted">{it.cmd}</span>
                      <ArrowRight size={16} strokeWidth={1.5} aria-hidden />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <p className="footnote mono"><BookOpen size={14} strokeWidth={1.5} aria-hidden /> SIMULATED · browser messages are answered by the real AWS backend, but no real SMS is sent.</p>
      </section>
    </div>
  );
}
