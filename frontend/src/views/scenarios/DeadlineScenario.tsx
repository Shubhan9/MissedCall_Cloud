import { useMemo, useState } from "react";
import { ArrowUpRight, CalendarClock, Scale } from "lucide-react";
import type { SmsController } from "@/lib/useSms";

/** Words the worker accepts after APPLIED, with the official page each service links to in certificates.json. */
const SERVICES = [
  { word: "UTPANNA", name: "Income certificate", source: "https://aaplesarkar.mahaonline.gov.in/en/Login/Certificate_Documents?ServiceId=1251" },
  { word: "RAHIVASI", name: "Domicile certificate", source: "https://aaplesarkar.mahaonline.gov.in/en/Login/Certificate_Documents?ServiceId=1253" },
  { word: "JAAT", name: "Caste certificate", source: "https://aaplesarkar.mahaonline.gov.in/en/Login/Certificate_Documents?ServiceId=1284" },
  { word: "RTI", name: "RTI reply", source: undefined },
] as const;

const DAY = 86400000;
const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

function istToday() {
  const now = new Date(Date.now() + 5.5 * 3600000);
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
}
function iso(d: Date) { return d.toISOString().slice(0, 10); }
function short(d: Date) { return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()][0].toUpperCase()}${MONTHS[d.getUTCMonth()].slice(1)}`; }

/** "5 Dec" from the reply, placed in the year that puts it on or after the application date. */
function dateAfter(label: string, applied: Date) {
  const [d, m] = label.trim().split(/\s+/);
  const month = MONTHS.indexOf(m.slice(0, 3).toLowerCase());
  if (month < 0) return undefined;
  let y = applied.getUTCFullYear();
  let out = new Date(Date.UTC(y, month, Number(d)));
  if (out < applied) out = new Date(Date.UTC(++y, month, Number(d)));
  return out;
}

type Parsed = { late: boolean; overdue?: number; due: Date; next: string; reminder?: string };

/** Reads the worker's reply (cases.py). Returns undefined if the wording is not recognised, so the raw SMS is shown. */
function parseReply(reply: string, applied: Date): Parsed | undefined {
  const late = reply.match(/^(\d+) days LATE: .+? was due (\d{1,2} \w{3})[ ;(]/);
  if (late) {
    const due = dateAfter(late[2], applied);
    const next = reply.match(/\(s7\(2\)\)\. (.+?) Got it/)?.[1] ?? reply.match(/RTS Act\)\. (.+?) Got it/)?.[1];
    if (due && next) return { late: true, overdue: Number(late[1]), due, next };
  }
  const saved = reply.match(/due (\d{1,2} \w{3}) \(\d+ days\)\. If late, we SMS you on (\d{1,2} \w{3})/);
  if (saved) {
    const due = dateAfter(saved[1], applied);
    if (due) return { late: false, due, next: `If nothing arrives, you get an SMS on ${saved[2]} naming who to appeal to.`, reminder: saved[2] };
  }
  return undefined;
}

export function DeadlineScenario({ sms }: { sms: SmsController }) {
  const today = useMemo(istToday, []);
  const [svc, setSvc] = useState<(typeof SERVICES)[number]>(SERVICES[0]);
  const [applied, setApplied] = useState(iso(new Date(today.getTime() - 27 * DAY)));
  const [result, setResult] = useState<{ reply: string; applied: Date; parsed?: Parsed; svc: (typeof SERVICES)[number] }>();

  const check = async () => {
    const d = new Date(`${applied}T00:00:00Z`);
    const cmd = `APPLIED ${svc.word} ${String(d.getUTCDate()).padStart(2, "0")}-${String(d.getUTCMonth() + 1).padStart(2, "0")}-${d.getUTCFullYear()}`;
    const t = await sms.send({ text: cmd, typeIt: true });
    if (t) setResult({ reply: t.reply, applied: d, parsed: parseReply(t.reply, d), svc });
  };

  return (
    <div className="scenario">
      <p className="eyebrow mono">The situation</p>
      <p className="lede">The law gives each service a time limit. Most people never learn it, so a late application just waits.</p>

      <form className="deadline-form" onSubmit={(e) => { e.preventDefault(); void check(); }}>
        <label>Service
          <select value={svc.word} disabled={sms.busy} onChange={(e) => setSvc(SERVICES.find((s) => s.word === e.target.value)!)}>
            {SERVICES.map((s) => <option key={s.word} value={s.word}>{s.name}</option>)}
          </select>
        </label>
        <label>Applied on
          <input type="date" className="mono" value={applied} required disabled={sms.busy}
            min={iso(new Date(today.getTime() - 360 * DAY))} max={iso(today)} onChange={(e) => setApplied(e.target.value)} />
        </label>
        <button type="submit" className="btn primary" disabled={sms.busy || !applied}>
          <CalendarClock size={18} strokeWidth={1.5} /> Check my deadline
        </button>
      </form>

      {result && (result.parsed
        ? <Timeline applied={result.applied} today={today} p={result.parsed} />
        : <p className="result mono">{result.reply}</p>)}

      {result && <SourceCard svc={result.svc} />}
      <p className="sim-note mono">SIMULATED · the reminder SMS is sent by the 15-minute EventBridge schedule to real phones only.</p>
    </div>
  );
}

function Timeline({ applied, today, p }: { applied: Date; today: Date; p: Parsed }) {
  const end = Math.max(today.getTime(), p.due.getTime());
  const span = Math.max(1, end - applied.getTime());
  const pos = (d: Date) => `${((d.getTime() - applied.getTime()) / span) * 100}%`;
  const lawDays = Math.round((p.due.getTime() - applied.getTime()) / DAY);
  const left = Math.round((p.due.getTime() - today.getTime()) / DAY);
  return (
    <div className="result" aria-live="polite">
      <div className="result-row">
        <span className={`tag ${p.late ? "danger" : left <= 3 ? "warn" : "ok"}`}>{p.late ? `${p.overdue} DAYS OVERDUE` : `${left} DAYS LEFT`}</span>
        <span className="mono muted">{lawDays} days allowed by law</span>
      </div>
      <div className="timeline" role="img"
        aria-label={`Applied ${short(applied)}, legal deadline ${short(p.due)}, today ${short(today)}`}>
        <div className="tl-track" />
        <div className="tl-span ok" style={{ left: 0, width: pos(p.late ? p.due : today) }} />
        {p.late && <div className="tl-span danger" style={{ left: pos(p.due), width: `calc(100% - ${pos(p.due)})` }} />}
        {([["Applied", applied], ["Legal deadline", p.due], ["Today", today]] as const).map(([k, d]) => (
          <div key={k} className={`tl-point${k === "Today" ? " today" : ""}`} style={{ left: pos(d) }}>
            <span className="tl-dot" />
            <span className="tl-label"><b>{k}</b><span className="mono">{short(d)}</span></span>
          </div>
        ))}
      </div>
      <div className="next-action">
        <span className="eyebrow mono">{p.late ? "Next action" : "What happens next"}</span>
        <p>{p.next}</p>
      </div>
    </div>
  );
}

function SourceCard({ svc }: { svc: (typeof SERVICES)[number] }) {
  if (!svc.source) {
    // TODO: the backend has no URL for the RTI Act text; add one to the worker's data before linking it here.
    return (
      <div className="source-card"><Scale size={18} strokeWidth={1.5} />
        <div><b>Right to Information Act, 2005</b><span className="muted">s7(1): 30 days · s7(2): no reply counts as refusal · s19(1): first appeal</span></div>
      </div>
    );
  }
  return (
    <div className="source-card"><Scale size={18} strokeWidth={1.5} />
      <div><b>Maharashtra Right to Public Services Act, 2015</b><span className="muted">Time limit and appeal officer as listed on Aaple Sarkar</span></div>
      <a href={svc.source} target="_blank" rel="noreferrer">View source <ArrowUpRight size={16} strokeWidth={1.5} /></a>
    </div>
  );
}
