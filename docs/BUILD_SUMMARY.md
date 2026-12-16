# MissedCall Cloud
## Build summary

Campus to Cloud Hackathon · Techfest, IIT Bombay · Demo Day, 17 December 2026

### What we built
A serverless backend in AWS Mumbai (`ap-south-1`) answers SMS and missed calls from any phone with one SMS. A public browser handset on CloudFront lets anyone try it and watch each request's path through AWS. A real Android phone (TextBee for SMS, MacroDroid for missed calls) connects real handsets.

### AWS services and why
- **API Gateway HTTP API:** entry point for the browser, HMAC-signed SMS webhooks, a secret-protected missed-call webhook, health and traces.
- **AWS Lambda (arm64, Python 3.12):**
  - Ingest validates the request, applies daily limits and queues it in milliseconds.
  - The worker does the slow work.
  - Telemetry is read-only (`/traces`, `/stats`, `/health`).
- **Amazon SQS + dead-letter queue:** decouples a fast reply to the gateway from slow work, absorbs bursts, and retries.
- **Amazon DynamoDB (single table, TTL):**
  - reply cache (6 h prices, 3 h weather)
  - per-number, per-IP and SOS rate limits
  - trusted contacts, missed-call patterns, last query per caller
  - community water and train reports (hashed reporters)
  - impact counters (counts only)
  - 7-day execution traces
- **Amazon Bedrock (Nova Lite, Converse with tool use):** understands free-text Hinglish, Marathi or English and calls tools (`get_mandi_price`, `get_weather`, `lookup_scheme`). It is instructed to answer only from tool results.
- **Amazon Bedrock Guardrails:** a contextual grounding check compares the answer with the tool results. Ungrounded answers become a helpline referral.
- **Amazon S3 + CloudFront (OAC):** the browser demo, with no login.
- **Amazon CloudWatch:** custom metrics through the Embedded Metric Format, and a dashboard created by the stack (answers, reply time, Bedrock tokens, SOS alerts, Lambda errors, dead-letter queue).
- **AWS SAM:** the whole stack is one template, deployed with `deploy.sh`.

### Data sources
- **AGMARKNET daily prices (data.gov.in), live.** If the requested market has not reported today, the reply says so and gives the nearest district or state market, or the national median with its range.
- **Open-Meteo forecast and geocoding, live.**
- **CPCB air quality (data.gov.in), live and hourly:** 37 Maharashtra cities and the rest of India, AQI computed by the CPCB method.
- **MSP:** Cabinet decisions for kharif 2026-27 and rabi marketing 2027-28 (`msp.json`).
- **Certificates:** deadlines and appeal officers from Aaple Sarkar service pages, under the Maharashtra Right to Public Services Act 2015 (`certificates.json`). No fees: the official pages do not state them.
- **23 schemes and helplines** in `schemes.json`, each with its official URL and verification date.

### Development process
1. Built the request path (API Gateway → Lambda → SQS → Lambda → DynamoDB) and the one-segment GSM-7 guard. Verified a real SMS round trip on two phones through TextBee.
2. Replaced bundled sample prices with live AGMARKNET data plus honest fallbacks. Added weather.
3. Added the Bedrock tool-use assistant, the verified scheme file and the Guardrails grounding check, with a deterministic fallback if Bedrock is unavailable.
4. Added real missed calls, the trusted-contact SOS, per-IP limits and a demo window for judges' phones.
5. Checked live data coverage and found Maharashtra mandi reporting thin (25 records from 5 markets on 16 Dec 2026). Added sources with reliable data: live air quality, MSP, and certificate deadlines.
6. Made it usable without learning commands: a numbered menu, Hindi/Marathi/English in either script, `bachao` for SOS.
7. Added community water and train reports, and live impact measurement (`/stats`, web panel, CloudWatch dashboard).
8. Added official disaster alerts (NDMA SACHET, polled every 15 minutes by EventBridge Scheduler, with SMS subscriptions), bank-fraud guidance that switches to the new RBI rule on 1 Jan 2027, rural jobs wages for every state, ration entitlement, PIN lookup, the UGC fake-university check and a below-MSP flag on mandi prices.
9. Built Scam Radar: forward a suspicious SMS from any phone and get a verdict; reports are grouped into campaigns, numbers can be checked with CHECK, and district subscribers are warned when a campaign spreads.
10. Built a daily check-in (one free missed call a day; family told if it is missed) and a deadline watch (APPLIED + date: due date by law, and an SMS the day it is late, with who to appeal to). Both run on the existing 15-minute EventBridge schedule.
11. Wrote 439 unit tests: mandi fallbacks, weather, air quality, MSP, certificates, alerts, fraud, wages, ration, PIN, fake universities, multilingual parsing, reports, assistant and guardrail paths, scam verdicts and campaigns, check-ins and deadline reminders, rate limits, SOS, and one-segment replies.

### Scope and honesty
- There is no official live API for Mumbai suburban trains or ward water supply. Community reports fill the gap and are always labelled unverified.
- Mandi coverage in Maharashtra depends on what markets upload; replies say when a market has not reported.
- No personal status checks (they need OTPs or logins), and no certificate fees (not on official pages).
- SOS is not an emergency service; every reply points to 112.
- The Android gateway is for the pilot. The production route (SNS with a TRAI DLT template) is coded but not registered.

### AWS architecture

```mermaid
flowchart TD
    Web[Browser handset] --> API[Amazon API Gateway HTTP API]
    Phone[Physical handset] <-->|Cellular SMS| Gateway[TextBee Android gateway]
    Gateway -->|Signed webhook| API
    CloudFront[Amazon CloudFront] -->|Serves frontend| Web
    S3[Amazon S3] -->|Frontend files| CloudFront
    API -->|POST webhook| Ingest[AWS Lambda ingest]
    Ingest --> Queue[Amazon SQS]
    Queue --> Worker[AWS Lambda worker]
    Queue -->|Failed queue jobs| DLQ[SQS dead-letter queue]
    Worker -->|Physical SMS reply| Gateway
    Worker -->|Grounded tool-use assistant| Bedrock[Amazon Bedrock Nova Lite + Guardrails]
    Ingest -->|Rate counter| DynamoDB[Amazon DynamoDB]
    Worker -->|Cache, context and traces| DynamoDB
    API -->|GET traces| Telemetry[AWS Lambda telemetry]
    Telemetry -->|Reads public traces| DynamoDB
    Scheduler[EventBridge Scheduler] --> Poller[AWS Lambda alert poller]
    Poller --> DynamoDB
    Poller -->|Subscriber SMS| Gateway
    Worker --> Logs[Amazon CloudWatch Logs and metrics]
```

### Links
- [Live prototype](https://d2c7qf5fnxe561.cloudfront.net/)
- [Code repository](https://github.com/manishraje28/MissedCall_Cloud)
