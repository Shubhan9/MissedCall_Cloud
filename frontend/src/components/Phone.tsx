import { useEffect, useRef, type ReactNode } from "react";
import { PhoneIncoming, RotateCcw, Send } from "lucide-react";
import type { LangMode } from "@/lib/api";
import type { Message, SmsController } from "@/lib/useSms";
import { charCount } from "@/lib/trace";

const LANGS: { id: LangMode; label: string }[] = [
  { id: "auto", label: "Auto" },
  { id: "mr-deva", label: "मराठी" },
  { id: "hi-deva", label: "हिन्दी" },
  { id: "en", label: "English" },
];

export function Phone({ sms, title = "MissedCall Cloud", caption, compact = false, controls = true }: {
  sms: SmsController;
  title?: string;
  caption?: string;
  compact?: boolean;
  controls?: boolean;
}) {
  return (
    <div className={`phone${compact ? " phone-compact" : ""}`}>
      {caption && <p className="phone-caption mono">{caption}</p>}
      <div className="phone-body">
        <div className="phone-screen">
          <div className="phone-status mono"><span>{title}</span>
            <button type="button" className="icon-btn" aria-label="Clear conversation" title="Clear conversation"
              disabled={sms.busy} onClick={sms.reset}><RotateCcw size={16} strokeWidth={1.5} /></button>
          </div>
          <Inbox messages={sms.messages} pending={sms.phase === "sent" || sms.phase === "replay"}
            empty="No messages yet. Pick an action, or type an SMS below." />
          <form className="phone-compose" onSubmit={(e) => { e.preventDefault(); void sms.send({ text: sms.draft }); }}
            onClick={() => sms.phase === "typing" && sms.skip()}>
            <input className="mono" aria-label="Text message" placeholder="Type an SMS" value={sms.draft} maxLength={600}
              readOnly={sms.phase === "typing"} disabled={sms.busy && sms.phase !== "typing"}
              onChange={(e) => sms.setDraft(e.target.value)}
              onKeyDown={() => sms.phase === "typing" && sms.skip()} />
            <button type="submit" className="send-btn" aria-label="Send SMS" disabled={sms.busy || !sms.draft.trim()}>
              <Send size={18} strokeWidth={1.5} />
            </button>
          </form>
          {sms.phase === "typing" && <p className="phone-hint mono">Typing… click or press any key to skip</p>}
        </div>
      </div>
      {controls && (
        <div className="phone-controls">
          <button type="button" className="btn" disabled={sms.busy} onClick={() => void sms.missedCall()}>
            <PhoneIncoming size={18} strokeWidth={1.5} /> Simulate missed call
          </button>
          <label className="select-label">Reply in
            <select value={sms.lang} disabled={sms.busy} onChange={(e) => sms.setLang(e.target.value as LangMode)}>
              {LANGS.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
            </select>
          </label>
        </div>
      )}
      {sms.error && <p className="error-text" role="alert">{sms.error}</p>}
    </div>
  );
}

export function Inbox({ messages, pending, empty, footer }: {
  messages: Message[];
  pending?: boolean;
  empty: string;
  footer?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, pending]);
  return (
    <div className="inbox" ref={ref} role="log" aria-live="polite" aria-label="SMS conversation">
      {messages.length === 0 && !pending && <p className="inbox-empty">{empty}</p>}
      {messages.map((m) => (
        <div key={m.id} className={`bubble-row ${m.dir}`}>
          {(m.tag || m.who) && <span className="bubble-who mono">{m.tag ?? (m.dir === "out" ? m.who : `to ${m.who}`)}</span>}
          <div className={`bubble ${m.dir}${m.kind === "call" ? " call" : ""}`}>
            {m.kind === "call" && <PhoneIncoming size={16} strokeWidth={1.5} aria-hidden />}
            <span>{m.text}</span>
          </div>
          {m.trace && (
            <span className="bubble-meta mono">
              {m.trace.segments} SMS · {m.trace.encoding} · {charCount(m.trace.reply)} chars · {m.trace.latency_ms} ms
            </span>
          )}
        </div>
      ))}
      {pending && <div className="bubble-row in"><div className="bubble in pending" role="status" aria-label="Waiting for reply"><i /><i /><i /></div></div>}
      {footer}
    </div>
  );
}
