# MissedCall Cloud

**Public information and a safety alert on any phone, with no internet and no app.**

> Techfest IIT Bombay × AWS, Campus to Cloud Hackathon 2026–27
> Live prototype: https://d2c7qf5fnxe561.cloudfront.net
> Region: AWS Asia Pacific (Mumbai), `ap-south-1`. Fully serverless and defined in AWS SAM.

Send an SMS, or just give a missed call, from any phone, including a ₹1,000 keypad phone with no data pack. AWS answers with **one SMS** containing:
- where to apply for a certificate, the legal deadline, and whom to appeal to if it is late
- live air quality for your city, with advice for the elderly and asthma patients
- the official MSP for your crop, and today's mandi prices where markets have reported
- a weather forecast for any town or village
- what neighbours report about water supply and local trains
- an answer about a government scheme or helpline, grounded in official sources
- or an alert to the user's trusted contacts

Type in Hindi, Marathi or English, in English letters or Devanagari. The point is not only "no internet": even with a smartphone, this information sits in English portals, PDFs and Acts, behind OTPs and captchas. We turn twelve clicks into one SMS.

---

## 1. The problem

Phones are nearly universal in India. Internet use is not.

| | | Source |
|---|---|---|
| Rural households with a phone | **94.2%** | NSO, Comprehensive Annual Modular Survey 2022-23 ([PIB](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2063571)) |
| People under mobile broadband coverage who don't use mobile internet | **~710 million**: 47% of the population, 36% of adults | GSMA Intelligence 2025 ([Voice&Data](https://www.voicendata.com/telecom/indias-mobile-internet-gap-leaves-710-million-people-offline-12553445)) |
| People aged 60+ who live alone | **5.7%** (9% of older women) | Longitudinal Ageing Study in India (LASI) Wave 1, IIPS 2020 |
| Rural women aged 15–49 who have ever used the internet | **24.6%** (NFHS-5, 2019-21), **58.6%** (NFHS-6, 2023-24) | NFHS, via [Dataful](https://insights.dataful.in/articles/womens-internet-use-nearly-doubles-but-access-gaps-remain) |
| Farm holdings of 2 hectares or less | **88%** | RBI, citing Agriculture Census 2021-22 (provisional) ([RBI](https://website.rbi.org.in/documents/87730/30842423/19thCDDeshmukhMemorialLecture28112024.pdf)) |

Owning a smartphone is also not the same as having one when you need it. The family smartphone is often shared, the data pack runs out, and the information sits in English-language portals behind logins. An SMS needs no app, no login and no data, and it stays on the phone to reread.

**We build for the floor, not the ceiling.** If it works on 100% of phones, it works for everyone. Indians already trust missed calls: banks have long offered balance checks by missed call. We do the same for public information.

## 2. What it does

Nobody needs to learn commands: `HELP`, `menu`, `madad`, `मदत`, `hi` or `?` returns a numbered menu, and replying `1`–`7` explains each service with an example. Free text in all three languages and both scripts is understood; the examples are only some of the wordings that work.

| Send (any wording) | Get back (one SMS) | Data |
|---|---|---|
| `utpanna dakhla`, `उत्पन्नाचा दाखला कसा काढायचा`, `jaat certificate kaise banaye`, `naya ration card` | Where to apply, the deadline in days under the Maharashtra Right to Public Services Act 2015, and the appeal officer if it is late. Caste and non-creamy-layer replies list the documents. | Aaple Sarkar service pages (income, domicile, caste, NCL, senior citizen, birth, ration card) |
| `hava thane`, `ठाणे हवा कशी आहे`, `aqi delhi`, `hava wagle` | Air quality category and AQI, the main pollutant, update time, and health advice | CPCB monitors via data.gov.in, live and hourly: 37 Maharashtra cities and the rest of India. Neighbourhoods use their city's monitors. |
| `soyabean msp`, `हमीभाव कापूस`, `gehu ka msp` | Minimum support price for 19 crops | Cabinet decisions: kharif 2026-27 (13 May 2026), rabi marketing 2027-28 (30 Sep 2026) |
| `KANDA LASALGAON`, `कांदा भाव लासलगाव` | Today's modal price with market and date; if that market hasn't reported, the nearest district or state market, or the median across India | AGMARKNET (data.gov.in), live |
| `MAUSAM NASHIK`, `kal nashik mein baarish hogi kya` | Rain chance, rainfall and temperature for the next 2 days, with a simple spraying rule | Open-Meteo, live |
| Any other question, e.g. `pension kaise milega?` | A short answer with its official source, or "not sure, call <helpline>" | Amazon Bedrock with tools, checked by Bedrock Guardrails |
| `wagle pani nahi aaya`, `पाणी नाही वागळे`, `central train late 20` | Records a community report. `PANI WAGLE` or `RAIL CENTRAL` returns what residents report, shown as confirmed only once 2+ different phones agree and always labelled unverified | DynamoDB; water reports expire after 3 h, train reports after 1 h |
| `ALERT THANE`, `इशारा ठाणे`, `ALERT 400601` | The official disaster warning in force for that district or state (event, severity, valid till), or "no active official alert" | NDMA SACHET, India's Common Alerting Protocol feed used by IMD and state disaster authorities. A scheduled Lambda reads it every 15 minutes. |
| `ALERT ON THANE` | Subscribes: when an official alert names your district or state, it is texted to you once. `ALERT OFF` stops. | EventBridge Scheduler → Lambda → SMS |
| `FRAUD`, `mere paise kat gaye`, `फसवणूक` | What to do after an unauthorised debit (1930 + bank) and the deadline that keeps your loss at zero. Switches automatically to the new rule on 1 Jan 2027 (5 calendar days; 85% of losses up to Rs50,000 refunded, max Rs25,000) | RBI directions: Responsible Business Conduct 2025, Third Amendment 2026 |
| `ROJGAR`, `मनरेगा मजुरी`, `rojgar kerala` | Daily wage for rural jobs in that state (default Maharashtra, Rs317) and the 125-day guarantee | Gazette S.O. 3518(E), 30 Jun 2026 (VB-G RAM G, which replaced MGNREGA); PIB |
| `RATION PHH 4`, `ration AAY`, `रेशन किती मिळते` | Grain a family is owed: 5 kg per person (priority card), 35 kg per family (Antyodaya), free till Dec 2028 | National Food Security Act; Cabinet decision 29 Nov 2023 |
| `TRAIN PUNE MUMBAI`, `TRAIN 12124` | The next 3 direct trains today with live delay or cancellation; or one train's delay and position. Always ends with the official 139 enquiry | RailRadar API (third-party, crowdsourced; not Indian Railways). Cached in DynamoDB; capped at 40 calls a day for the free plan |
| `PIN 400601` | District, state and post offices for a PIN code | India Post directory via data.gov.in, cached 30 days |
| `FAKE UNI <name>`, `FAKE UNI MAHARASHTRA` | Warns if the institution is on UGC's list of 32 fake universities; otherwise says to check recognition, never "genuine" | UGC state-wise list, February 2026 |
| Mandi price below MSP | Price replies for MSP crops add "Rs408 below MSP Rs5708" so a farmer knows to ask for procurement | AGMARKNET + MSP |
| **Forward any suspicious SMS** (or `SCAM <message>`) | **Scam Radar:** "SCAM ALERT: Fake electricity disconnection. 2 people reported it today. …" or "No common scam signs found" (never "safe"). Known Indian scam types: electricity disconnection, PM-KISAN/APK, KYC, digital arrest, parcel, prize, job, loan, refund, UPI, OTP; lookalike and short links. | Fixed rules; Bedrock labels only what the rules miss. Every forward is a report, grouped into campaigns in DynamoDB. |
| `CHECK 9876543210` | How many people reported that number in 30 days | DynamoDB |
| (automatic) | When a scam campaign is reported by 2+ phones, subscribers in a district where it was reported (`ALERT ON THANE`) get "SCAM WARNING Thane: … spreading" once | Same SMS push as alerts; `/scams` feeds the dashboard |
| `SAFE ADD 9876543210` | Saves up to 3 trusted contacts | DynamoDB |
| `CHECKIN ON` (or `CHECKIN ON 8PM`) | **Daily check-in for people who live alone:** one free missed call a day means "I am OK". No call by the chosen time → trusted contacts get "Check-in missed… please call them"; a later call or `OK` tells them all is well. Based on Japan Post's *Mimamori* watch service, rebuilt for a keypad phone at zero cost to the user. | EventBridge Scheduler (every 15 min) + DynamoDB |
| `APPLIED UTPANNA 05-12`, `APPLIED RTI`, `APPLIED RTI URGENT` | **Deadline watch:** saves when you applied and replies with the legal due date (RTS Act days for certificates; 30 days or 48 hours for RTI). The day after it passes, an SMS says who to appeal to. Already late? Says so at once. `GOT UTPANNA` stops it; `CASES` lists them. | EventBridge Scheduler + DynamoDB |
| `SOS`, `bachao`, `वाचवा`, or **3 missed calls within a minute** | Texts every trusted contact: "may need help, call now, 112" | DynamoDB + SMS gateway |
| A **missed call** | Repeats your last price, weather or air-quality answer (new callers get the menu) | DynamoDB |

The knowledge file (`src/worker/schemes.json`) covers 23 schemes and helplines. Each has its official URL and a `last_verified` date:
- **Farmers:** PM-KISAN, crop insurance (PMFBY), Kisan Credit Card, Soil Health Card, Kisan Call Centre 1551
- **Students:** National Scholarship Portal, MahaDBT
- **Elderly and women:** NSAP old-age, widow and disability pensions; Sanjay Gandhi Niradhar; Shravanbal
- **Ration:** NFSA, One Nation One Ration Card
- **Health:** Ayushman Bharat PM-JAY, 108, 104, Tele-MANAS 14416
- **Safety:** 112, 181, 14567, 1098, 1930

`src/worker/msp.json`, `certificates.json`, `rural_wages.json` and `fake_universities.json` record the official URL behind every figure.

**What it does not do, and why:**
- **Mandi coverage is thin in Maharashtra.** On 16 Dec 2026 the national API had 6,409 price records, but only 25 from 5 Maharashtra markets. Replies say when a market has not reported and fall back to the national median; MSP is always available.
- **No fees for certificates.** The official pages do not state them and other sites disagree, so we say nothing rather than guess.
- **No personal status checks** (PM-KISAN instalment, ration status, PNR). They need OTPs, captchas or logins, which would need an official partnership.
- **No official live feed for trains or ward water supply.** Community reports fill the gap and are always labelled unverified.
- **Daily check-in is not an emergency service.** It tells family that a call was missed; it does not know why. Every alert points to 112. Browser check-ins never text real numbers.
- **Deadline watch counts days; it cannot see the office's file.** It uses the deadline for the service you name and the date you give. No fees are stated, because the official pages give none and Maharashtra's 2026 RTI fee change was stayed.
- **Scam Radar gives a warning, not a guarantee.** New wording can be missed, so a clean result says "no common scam signs found", never "safe". Reports cannot be filed to Chakshu automatically (no public API); the dashboard lists each campaign's numbers and links ready for someone to file. Browser reports never text real phones.
- **Disaster alerts are only as complete as SACHET.** India's own cell broadcast (live since May 2026) already reaches every phone in an area; ours adds asking by district or PIN. If the feed cannot be read, the reply never claims "no alert". Pushes go only to real phones that subscribed by SMS.
- **No wage payment deadline or ration helpline numbers:** we could not confirm them from an official source, so they are left out.
- SOS is **not** an emergency service: every SAFE/SOS reply points to 112.

## 3. Architecture

![AWS Services Architecture](docs/diagrams/aws-architecture-ap-south-1.jpg)

```
Phone ──SMS / missed call──► Android gateway (TextBee + MacroDroid) ──HTTPS──┐
Browser handset (CloudFront + S3) ──HTTPS───────────────────────────────────┤
                                                                            ▼
                     API Gateway (HTTP API) ─► Ingest Lambda ─► SQS (+ DLQ) ─► Worker Lambda
                                                   │                             │
                                       rate limits │                             ├─► DynamoDB: cache, contacts, traces
                                                   ▼                             ├─► data.gov.in (AGMARKNET, CPCB) / Open-Meteo
                                               DynamoDB                          ├─► Bedrock (Nova Lite, tool use)
                                                                                 ├─► Bedrock Guardrails (grounding)
                                                                                 ├─► GSM-7 guard ─► SMS reply
                                                                                 └─► impact counters + CloudWatch metrics
```

| AWS service | Why |
|---|---|
| **API Gateway HTTP API** | One HTTPS entry for the browser, signed SMS webhooks and the missed-call webhook |
| **Lambda (arm64, Python 3.12)** | Ingest replies in milliseconds; the worker does the slow work; telemetry is read-only |
| **SQS + dead-letter queue** | Absorbs bursts (morning mandi hours), retries failures, isolates bad messages |
| **DynamoDB (single table, TTL)** | Reply cache (6 h prices, 3 h weather, 30 min air quality), daily rate limits, trusted contacts, missed-call patterns, community reports, impact counters, 7-day traces |
| **Amazon Bedrock (Nova Lite)** | Understands free-text Hinglish/Marathi and calls tools: mandi price, weather, scheme lookup. Never answers from memory. |
| **Bedrock Guardrails** | Contextual grounding check: an answer not supported by the tool results is replaced with a helpline referral |
| **S3 + CloudFront (OAC)** | Public browser demo with no login |
| **EventBridge Scheduler** | Runs the alert poller every 15 minutes: it reads new NDMA SACHET alerts into DynamoDB and texts subscribers whose district is named |
| **CloudWatch** | Custom metrics via the Embedded Metric Format (no extra API calls) and a dashboard created by the stack: answers, reply time, Bedrock tokens, SOS alerts, Lambda errors, dead-letter queue |
| **AWS SAM** | The whole stack is one template |

### Engineering details
- **One SMS, always.** A single `₹` switches an SMS from GSM-7 (160 characters) to UCS-2 (70), doubling or tripling the billed segments. `src/worker/gsm_guard.py` replaces `₹` with `Rs`, normalises quotes and dashes, counts GSM-7 extension characters as 2, and caps every reply at one segment.
- **Abuse limits.** The browser is limited per IP and globally. Real numbers are limited per day, and SOS has its own bucket so it is never blocked. The browser can never choose which real number receives an SMS.
- **Idempotent delivery.** Each inbound SMS or missed call is answered once, even if SQS delivers it twice.
- **Privacy.** Public traces show masked numbers and expire after 7 days. Real-phone traces are kept separate from the public feed. Impact counters store only counts, never numbers or text. Community reporters are stored as one-way hashes.
- **Live impact.** `GET /stats` and the website's *Live impact* panel show answers today, topics, how people typed (English letters vs Devanagari), the one-SMS rate, AWS processing time and AWS cost per answer.
- **Most answers don't need Bedrock.** Menu, certificates, air quality, MSP, prices, weather, reports and SOS are answered deterministically, so they keep working if the model is unavailable.

## 4. Cost

AWS cost per query is small: Lambda, SQS and DynamoDB are fractions of a paisa, and a Nova Lite call costs well under a paisa. The SMS itself dominates, which is why the one-segment guard matters. Exact per-query figures are recorded in each trace (`cost_inr`) and shown in the demo.

## 5. Run and deploy

```bash
# tests (457)
pip install boto3 pytest
cd tests && python -m pytest -q

# deploy: needs AWS CLI, SAM CLI and Python 3.12
cp deploy.env.example deploy.env   # fill in; git-ignored
bash deploy.sh                     # dev stack by default; prints the URLs
```

`deploy.sh` passes every parameter on every deploy, so a redeploy cannot silently wipe the SMS gateway settings.

### Connecting a real phone
- **SMS:** the TextBee app on an Android phone forwards incoming SMS to `POST /webhook/textbee` (HMAC-signed) and sends replies.
- **Missed calls:** on the same phone, MacroDroid's *Call Missed* trigger sends `POST /webhook/missedcall` with header `x-missedcall-secret` and body `{"caller": "<caller number>"}`.
- **Demo window:** `DEMO_OPEN_UNTIL` (epoch seconds) lets any Indian mobile use the service, with small daily limits, during the demo.
- **Production path:** replace the Android gateway with SNS and a TRAI DLT-registered template (`SMS_MODE=SNS_DLT`, already coded), and a missed-call number from a telecom provider.

## 6. Repository

```
template.yaml          AWS SAM: API, Lambdas, SQS, DynamoDB, Guardrail, S3, CloudFront
deploy.sh              build + deploy + frontend upload + cache invalidation
src/ingest/app.py      webhooks, signatures, rate limits, SQS enqueue
src/worker/app.py      routing, cache, SAFE/SOS, missed calls, dispatch, traces
src/worker/applets.py  AGMARKNET and Open-Meteo clients, command parsing
src/worker/understand.py menu; Hindi/Marathi/English and Devanagari input
src/worker/facts.py    air quality (CPCB), MSP, certificates (+ msp.json, certificates.json)
src/worker/community.py water and train community reports
src/worker/stats.py    impact counters and CloudWatch metrics
src/worker/assistant.py Bedrock tool use + Guardrails grounding
src/worker/schemes.json verified scheme and helpline facts
src/worker/safety.py   trusted contacts and SOS
src/worker/gsm_guard.py one-segment SMS guard
src/telemetry/app.py   /traces, /stats and /health
frontend/              React browser handset + live AWS pipeline view
tests/                 unit tests
```
