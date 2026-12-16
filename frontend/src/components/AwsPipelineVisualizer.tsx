import { ArrowDown, Check, Circle, MessageSquare, Minus, ShieldCheck, Siren } from "lucide-react";
import gateway from "@/assets/aws/Amazon-API-Gateway.svg";
import sqs from "@/assets/aws/Amazon-Simple-Queue-Service.svg";
import lambda from "@/assets/aws/AWS-Lambda.svg";
import dynamodb from "@/assets/aws/Amazon-DynamoDB.svg";
import bedrock from "@/assets/aws/Amazon-Bedrock.svg";
import type { TraceItem } from "@/lib/api";

export const PIPELINE_STAGES = [
  { id: "API_GW", title: "Amazon API Gateway", detail: "Receives the text as an HTTP request.", icon: gateway, color: "purple" },
  { id: "SQS", title: "Amazon SQS", detail: "Queues the request for processing.", icon: sqs, color: "pink" },
  { id: "LAMBDA", title: "AWS Lambda", detail: "Reads the command and selects a service.", icon: lambda, color: "orange" },
  { id: "DDB", title: "Amazon DynamoDB", detail: "Checks for a saved reply.", icon: dynamodb, color: "blue" },
  { id: "BEDROCK", title: "Amazon Bedrock", detail: "Answers free-text questions using live data tools.", icon: bedrock, color: "green" },
  { id: "GUARDRAIL", title: "Bedrock Guardrails", detail: "Blocks answers not grounded in the tool data.", icon: bedrock, color: "green" },
  { id: "SOS_FANOUT", title: "Alert SMS to others", detail: "Texts family (SOS, missed check-in) or warns neighbours (scam spreading).", icon: null, color: "pink" },
  { id: "GSM_GUARD", title: "SMS encoding guard", detail: "Fits the answer into one SMS segment.", icon: null, color: "teal" },
  { id: "SMS_OUT", title: "Reply to the phone", detail: "Displays the reply in the virtual SMS inbox.", icon: null, color: "blue" },
] as const;

export function didRunStage(id: string, trace: TraceItem) {
  if (id === "DDB") return Boolean(trace.pipeline_steps?.some((step) => step.startsWith("DDB_")));
  if (id === "SOS_FANOUT") return Boolean(trace.pipeline_steps?.some((step) => step === "SOS_FANOUT" || step === "SCAM_WARNING" || step === "FAMILY_SMS"));
  return Boolean(trace.pipeline_steps?.includes(id));
}

export function AwsPipelineVisualizer({ activeStage, trace, waiting }: {
  activeStage: number;
  trace?: TraceItem;
  waiting: boolean;
}) {
  return (
    <section className="flow-station" aria-label="AWS request pipeline">
      <div className="flow-heading">
        <div><h2>AWS request pipeline</h2><p>{waiting ? "Waiting for the execution trace…" : trace ? "Replaying the steps recorded for this SMS." : "Send an SMS to see its path through AWS."}</p></div>
        {trace && <span className="flow-cache">{trace.cache_hit ? "Cache hit" : "Cache miss"}</span>}
      </div>
      <ol className="flow-list">
        {PIPELINE_STAGES.map((stage, index) => {
          const active = activeStage === index;
          const revealed = Boolean(trace && !waiting && (activeStage < 0 || index <= activeStage));
          const ran = trace ? didRunStage(stage.id, trace) : false;
          const status = active ? "Processing" : revealed ? (ran ? "Complete" : "Skipped") : "Ready";
          let detail: string = stage.detail;
          if (revealed && trace) {
            const steps = trace.pipeline_steps ?? [];
            if (stage.id === "DDB") detail = steps.includes("DDB_SCAM") ? (trace.scam_risk ? `Matched scam patterns (${trace.scam_risk.toLowerCase()} risk) and added the report to its campaign.` : "Looked up reports for this number.") : steps.includes("DDB_CASES") ? "Saved the application date and worked out the legal deadline." : steps.includes("DDB_CHECKIN") ? "Updated the daily check-in record." : trace.pipeline_steps?.includes("DDB_SAFE") ? "Read the trusted contacts for this phone." : trace.pipeline_steps?.includes("DDB_REPORTS") ? "Read and updated residents' reports for this area." : trace.pipeline_steps?.includes("DDB_AQI") ? "Checked the cache of live government data (data.gov.in)." : trace.pipeline_steps?.includes("DDB_ALERTS") ? "Read official NDMA SACHET alerts stored by the 15-minute scheduler." : trace.cache_hit ? "Reused the cached reply." : "No saved reply for this request.";
            if (stage.id === "BEDROCK") detail = ran ? `Answered with live tools using ${trace.tokens} tokens.` : trace.cache_hit ? "Skipped because the reply was cached." : "Skipped: a fixed command needs no AI.";
            if (stage.id === "GUARDRAIL") detail = ran ? `Grounding check: ${trace.guardrail ?? "passed"}.` : "Skipped: no AI answer to check.";
            if (stage.id === "SOS_FANOUT") {
              const sim = trace.channel === "EMULATOR" ? " (simulated: the browser never texts real phones)" : "";
              detail = !ran ? "No one else needed an SMS." : steps.includes("SCAM_WARNING") ? `Warned ${trace.scam_warnings ?? 0} neighbour(s) in the area${sim}.` : steps.includes("FAMILY_SMS") ? `Texted ${trace.family_alerts ?? 0} family contact(s)${sim}.` : `Alerted ${trace.sos_alerts ?? 0} trusted contact(s)${sim}.`;
            }
            if (stage.id === "GSM_GUARD") detail = `${trace.encoding} · ${trace.segments} SMS segment${trace.segments === 1 ? "" : "s"}${trace.saved_segments_vs_raw ? ` · saved ${trace.saved_segments_vs_raw}` : ""}`;
          }
          return (
            <li key={stage.id} className="flow-node" data-status={status.toLowerCase()}>
              {index < PIPELINE_STAGES.length - 1 && <div className="flow-line" aria-hidden="true"><ArrowDown size={12} /></div>}
              <div className={`service-block service-${stage.color}`} aria-hidden="true">
                {stage.icon ? <img src={stage.icon} alt="" width={40} height={40} /> : stage.id === "GSM_GUARD" ? <ShieldCheck size={27} /> : stage.id === "SOS_FANOUT" ? <Siren size={26} /> : <MessageSquare size={26} />}
              </div>
              <div className="flow-node-text"><strong>{stage.title}</strong><p>{detail}</p></div>
              <span className="flow-status">{status === "Complete" ? <Check size={14} /> : status === "Skipped" ? <Minus size={14} /> : <Circle size={10} />}{status}</span>
            </li>
          );
        })}
      </ol>
      {trace && activeStage < 0 && (
        <>
          <div className="flow-measures"><span><strong>{trace.latency_ms} ms</strong> worker time</span><span><strong>{trace.units}</strong> {trace.encoding === "GSM-7" ? "septets" : "code units"}</span><span><strong>{trace.tokens}</strong> model tokens</span></div>
          {trace.mandi_record && <p className="flow-measures">
            {trace.mandi_record.source?.startsWith("DATA_GOV_IN") ? "AGMARKNET (data.gov.in)" : trace.mandi_record.source === "AGMARKNET_FALLBACK" ? "Sample record" : "Price unavailable"}
            {" · "}{trace.mandi_record.market} {trace.mandi_record.commodity}{trace.mandi_record.arrival_date && ` · ${trace.mandi_record.arrival_date}`}
          </p>}
          {(trace.saved_segments_vs_raw ?? 0) > 0 && trace.raw_llm_reply && (
            <details className="encoding-proof">
              <summary>Compare SMS before and after encoding</summary>
              <p><strong>Before · {trace.raw_encoding} · {trace.raw_segments} segment(s)</strong><br />{trace.raw_llm_reply}</p>
              <p><strong>After · {trace.encoding} · {trace.segments} segment(s)</strong><br />{trace.reply}</p>
            </details>
          )}
        </>
      )}
    </section>
  );
}
