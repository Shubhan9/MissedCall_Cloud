import { useState } from "react";
import { Check, Circle, Minus, PhoneIncoming, UserPlus, BellOff, Clock } from "lucide-react";
import { Inbox, Phone } from "@/components/Phone";
import type { Message, SmsController } from "@/lib/useSms";

const FAMILY = "9876543210"; // a placeholder number: the browser never texts real phones
const TIMES = ["8PM", "9PM", "7PM", "6PM"];

type Today = "unknown" | "pending" | "done" | "missed";

export function CheckinScenario({ sms }: { sms: SmsController }) {
  const [time, setTime] = useState(TIMES[0]);
  const [saved, setSaved] = useState(false);
  const [due, setDue] = useState<string>();
  const [today, setToday] = useState<Today>("unknown");
  const [family, setFamily] = useState<Message[]>([]);

  const saveContact = async () => {
    const t = await sms.send({ text: `SAFE ADD ${FAMILY}`, typeIt: true });
    if (t && !/^Send|^Use|invalid/i.test(t.reply)) setSaved(true);
  };

  const turnOn = async () => {
    const t = await sms.send({ text: `CHECKIN ON ${time}`, typeIt: true });
    const m = t?.reply.match(/every day before (.+?)\. /);
    if (m) {
      setDue(m[1]);
      setSaved(true);
      // Turned on after today's time: the backend counts today as done.
      setToday(/Today: done/.test(t!.reply) ? "done" : "pending");
      const status = await sms.send({ text: "CHECKIN" });
      if (status && /Today: done/.test(status.reply)) setToday("done");
    }
  };

  const giveMissedCall = async () => {
    // A browser cannot ring: it sends CHECKIN OK, which the worker treats exactly like one missed call.
    const t = await sms.send({ text: "CHECKIN OK", channel: "MISSED_CALL", label: "Missed call (sent as CHECKIN OK)" });
    if (t && /checked in/i.test(t.reply)) setToday("done");
  };

  const previewMissed = () => {
    setToday("missed");
    setFamily((f) => [...f, {
      id: Date.now(), dir: "in",
      // Same wording as checkin.py sends when the scheduled sweep finds a missed day.
      text: `Check-in missed: A MissedCall Cloud user has not given their daily missed call (due ${due ?? "8 PM"}). Please call them. If no answer and you are worried, dial 112.`,
      tag: "PREVIEW · not sent",
    }]);
  };

  const busyAws = sms.phase === "sent" || sms.phase === "replay";

  return (
    <div className="checkin">
      <div className="checkin-phones">
        <Phone sms={sms} title="Aai · keypad phone" caption="PARENT" compact controls={false} />
        <div className={`aws-link${busyAws ? " live" : ""}`} aria-hidden><span className="mono">AWS</span></div>
        <div className="phone phone-compact">
          <p className="phone-caption mono">DAUGHTER · {FAMILY.replace(/\d{6}$/, "xxxxxx")}</p>
          <div className="phone-body"><div className="phone-screen">
            <div className="phone-status mono"><span>Messages</span></div>
            <Inbox messages={family} empty="Nothing yet. Family is texted only when a day is missed." />
          </div></div>
        </div>
      </div>

      <div className="panel scenario-panel" aria-live="polite">
        <div className="scenario">
          <p className="eyebrow mono">The situation</p>
          <p className="lede">Aai lives alone. One free missed call a day tells the system she is fine. If the call doesn't come, her daughter gets an SMS.</p>

          <ol className="checkin-steps">
            <li className={saved ? "done" : undefined}>
              <button type="button" className="btn" disabled={sms.busy} onClick={() => void saveContact()}>
                <UserPlus size={18} strokeWidth={1.5} /> Save daughter's number
              </button>
            </li>
            <li className={due ? "done" : undefined}>
              <div className="inline-controls">
                <button type="button" className="btn" disabled={sms.busy || !saved} onClick={() => void turnOn()}>
                  <Clock size={18} strokeWidth={1.5} /> Turn on check-in
                </button>
                <label className="select-label">by
                  <select value={time} disabled={sms.busy} onChange={(e) => setTime(e.target.value)}>
                    {TIMES.map((t) => <option key={t}>{t}</option>)}
                  </select>
                </label>
              </div>
            </li>
            <li>
              <div className="inline-controls">
                <button type="button" className="btn primary" disabled={sms.busy || !due} onClick={() => void giveMissedCall()}>
                  <PhoneIncoming size={18} strokeWidth={1.5} /> Give a missed call
                </button>
                <button type="button" className="btn" disabled={sms.busy || !due} onClick={previewMissed}>
                  <BellOff size={18} strokeWidth={1.5} /> Simulate missed check-in
                </button>
              </div>
            </li>
          </ol>

          <div className="today-cell" aria-label="Today's check-in">
            <span className={`today-icon ${today}`}>
              {today === "done" ? <Check size={18} /> : today === "missed" ? <Minus size={18} /> : <Circle size={14} />}
            </span>
            <div>
              <b>Today{due ? ` · due before ${due}` : ""}</b>
              <span className="muted">{{
                unknown: "Check-in is off.",
                pending: "Waiting for today's missed call.",
                done: "Checked in. Nobody is alarmed.",
                missed: "Missed (preview). The daughter's phone shows what she would get.",
              }[today]}</span>
            </div>
          </div>

          <p className="sim-note mono">SIMULATED · no real SMS sent. The missed-day alert is a PREVIEW of the SMS the 15-minute EventBridge check sends; the browser can't trigger it on demand.</p>
        </div>
      </div>
    </div>
  );
}
