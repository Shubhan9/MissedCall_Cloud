import { useCallback, useEffect, useRef, useState } from "react";
import { useReducedMotion } from "framer-motion";
import { fetchTraces, sendWebhook, type LangMode, type TraceItem } from "@/lib/api";
import { executedNodes, type NodeId } from "@/lib/trace";

// One id per browser tab, so contacts, cases and scam reports stay separate between visitors.
export const SESSION_ID = Math.random().toString(36).slice(2, 14);
export const OTHER_SESSION_ID = `${SESSION_ID}-other`;

export type Message = { id: number; dir: "out" | "in"; text: string; who?: string; tag?: string; trace?: TraceItem; kind?: "call" };
export type Phase = "idle" | "typing" | "sent" | "replay";

export interface SendOptions {
  text: string;
  /** Shown in the bubble instead of the text (e.g. for long forwards). */
  label?: string;
  who?: string;
  session?: string;
  channel?: "EMULATOR" | "MISSED_CALL";
  typeIt?: boolean;
}

const STEP_MS = 200;

export function useSms() {
  const reduced = useReducedMotion();
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [phase, setPhase] = useState<Phase>("idle");
  const [trace, setTrace] = useState<TraceItem>();
  const [done, setDone] = useState<Set<NodeId>>(new Set());
  const [running, setRunning] = useState<NodeId>();
  const [error, setError] = useState("");
  const [lang, setLang] = useState<LangMode>("auto");
  const ids = useRef(0);
  const skipTyping = useRef(false);
  const lastCommand = useRef<string>();
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  const busy = phase !== "idle";

  const reset = useCallback(() => {
    setMessages([]);
    setTrace(undefined);
    setDone(new Set());
    setRunning(undefined);
    setError("");
    setDraft("");
  }, []);

  const send = useCallback(async (opts: SendOptions): Promise<TraceItem | undefined> => {
    const text = opts.text.trim();
    if (!text || phase !== "idle") return;
    setError("");
    setTrace(undefined);
    setDone(new Set());
    setRunning(undefined);

    if (opts.typeIt && !reduced && text.length <= 60) {
      setPhase("typing");
      skipTyping.current = false;
      for (let i = 1; i <= text.length; i++) {
        if (skipTyping.current) break;
        await wait(28);
        setDraft(text.slice(0, i));
      }
      await wait(skipTyping.current ? 0 : 120);
    }
    setDraft("");
    const channel = opts.channel ?? "EMULATOR";
    setMessages((m) => [...m, {
      id: ++ids.current, dir: "out", who: opts.who, kind: channel === "MISSED_CALL" ? "call" : undefined,
      text: opts.label ?? text,
    }]);
    if (channel === "EMULATOR" && !opts.who) lastCommand.current = text;
    setPhase("sent");
    setDone(new Set<NodeId>(["SMS"]));
    setRunning("API");

    let traceId: string;
    try {
      const res = await sendWebhook({
        phone: "+910000000000", channel, text, lang, simulate_rupee_trap: false, session: opts.session ?? SESSION_ID,
      });
      traceId = res.trace_id;
      // API Gateway answered and SQS accepted the message: both are confirmed by this response.
      setDone(new Set<NodeId>(["SMS", "API", "SQS"]));
      setRunning("LAMBDA");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send the SMS.");
      setRunning(undefined);
      setDone(new Set());
      setPhase("idle");
      return;
    }

    const found = await pollTrace(traceId);
    if (!alive.current) return;
    if (!found) {
      setError("No reply within 20 s. The queue may be busy: send again.");
      setRunning(undefined);
      setPhase("idle");
      return;
    }
    setPhase("replay");
    setTrace(found);
    const order = executedNodes(found);
    const step = reduced ? 0 : STEP_MS;
    const shown = new Set<NodeId>(["SMS", "API", "SQS"]);
    for (const node of order) {
      if (shown.has(node)) continue;
      setRunning(node);
      await wait(step);
      shown.add(node);
      setDone(new Set(shown));
    }
    setRunning(undefined);
    setMessages((m) => [...m, { id: ++ids.current, dir: "in", text: found.reply, who: opts.who, trace: found }]);
    setPhase("idle");
    return found;
  }, [phase, lang, reduced]);

  const missedCall = useCallback((text?: string) => send({
    // A browser cannot ring. The backend repeats a real caller's last question, or sends HELP to new callers.
    text: text ?? lastCommand.current ?? "HELP", channel: "MISSED_CALL", label: "Missed call",
  }), [send]);

  return {
    messages, draft, setDraft, phase, busy, trace, done, running, error, lang, setLang,
    send, missedCall, reset, skip: () => { skipTyping.current = true; },
  };
}

export type SmsController = ReturnType<typeof useSms>;

async function pollTrace(traceId: string): Promise<TraceItem | undefined> {
  const until = Date.now() + 20000;
  while (Date.now() < until) {
    await wait(700);
    try {
      const data = await fetchTraces(40);
      const hit = data.traces.find((t) => t.trace_id === traceId);
      if (hit) return hit;
    } catch {
      /* keep polling */
    }
  }
  return undefined;
}

function wait(ms: number) {
  return new Promise((r) => window.setTimeout(r, ms));
}
