# MissedCall Cloud: 3-minute demo script

This is for Demo Day at Techfest IIT Bombay on 17 Dec 2026: a 3-minute demo, then 2 minutes of Q&A.

**The story:** a ₹1,000 phone with no internet gets three things that normally need a smartphone and someone who knows the system:
1. **Neighbours warn each other about a scam** (Scam Radar)
2. **The legal deadline is tracked for you** (Deadline Watch)
3. **Family knows you're OK** (Daily check-in)

Every beat happens on a real phone, and the projector shows the AWS pipeline doing the work.

## Roles
- **A, the speaker.** Does all the talking and drives the laptop.
- **B, phones.** Holds the keypad phone (the "Nokia") and the teammate phone ("Phone B"). B lifts each phone toward the judges when its SMS arrives.

## On the projector
- The live site (CloudFront URL), zoomed to 110–125%.
- The phone emulator and the AWS pipeline both on screen, with the Scam Radar panel just below.

---

## The script (about 380 spoken words; leave pauses for the SMS to arrive)

### 0:00–0:20 · Hook
*(A holds up the Nokia.)*

> "This is a ₹1,000 phone. No internet, no apps. About 710 million Indians live under mobile signal but don't use mobile internet; that's GSMA's 2025 figure. They're exactly who scammers target and government offices keep waiting.
>
> With MissedCall Cloud, this phone sends one SMS or one free missed call. AWS does the thinking and sends one SMS back. Three things, live."

### 0:20–1:20 · Scam Radar: the main moment
*(A turns the laptop to a judge.)*

> "Say you just got this electricity-cut scam. Could you click **'Another person forwards a reworded copy'**?"

*(The judge clicks it. The pipeline lights up and the reply says SCAM ALERT.)*

> "That went API Gateway, then SQS, then a Lambda worker, then Bedrock behind Guardrails. It was flagged as a scam and saved as a **campaign** in DynamoDB."

*(B forwards the scam from the Nokia. It's the other wording, saved on the phone that morning.)*

> "Now a second person, on a keypad phone, forwards the same scam **in different words**."

*(The reply arrives. B reads it out:* **"SCAM ALERT: … 2 people reported it today."** *)*

> "It knew these were the same scam even though the words differ. Look at the Scam Radar panel: the campaign just turned **Spreading**."

*Say the next line only if it passed on live tonight: Phone B, which sent `ALERT ON THANE`, gets "SCAM WARNING Thane: … SMS spreading".*

> "…and everyone in that district who signed up was just warned **before** the scam reached them. Numbers are partly hidden, reporters are never shown, and we never tell anyone a message is 'safe'."

### 1:20–1:55 · Deadline Watch
*(A types on the site: `APPLIED UTPANNA 20-11`.)*

> "Most people don't know an income certificate has a **15-day legal limit** under Maharashtra's Right to Public Services Act. You just text the day you applied."

*(The reply reads:* "12 days LATE: Income certificate was due 05-12 (15 days by law, RTS Act). Appeal to Tahsildar with your application number…" *)*

> "It says you're 12 days late, and who to appeal to. Text it on the day you apply, and an **EventBridge** schedule checks every 15 minutes and texts you the morning after the deadline passes. It also covers caste and domicile certificates and RTI. Under the RTI Act, no reply in 30 days counts as a refusal."

### 1:55–2:35 · Daily check-in
*(B holds up Phone B. It already shows the alert, which was set up before the demo.)*

> "This grandmother lives alone. She turned on a daily check-in: **one free missed call a day**. Today she didn't call, so her son automatically got this:"

*(B reads:* **"Check-in missed: … has not given their daily missed call. Please call them…"** *)*

> "Now she remembers."

*(B gives **one** missed call from the Nokia to the gateway number: one ring, then hang up.)*

*(Phone B buzzes:* **"Update: … checked in and says they are OK."** *)*

> "It cost her nothing, and her son can stop worrying."

### 2:35–3:00 · Why AWS, and the close
*(A points at the pipeline.)*

> "It's all serverless in AWS Mumbai, in one SAM template. API Gateway and SQS with a dead-letter queue. Lambda workers. Bedrock Nova behind Guardrails, falling back to verified answers. DynamoDB with conflict-safe writes. EventBridge for reminders. CloudWatch metrics. Every reply fits in one SMS, and 439 automated tests run on it.
>
> Any phone, no internet. MissedCall Cloud. Thank you."

---

## If something fails on stage
| Failure | Say | Do |
|---|---|---|
| The Nokia's scam reply hasn't arrived after 15 s | "Mobile network at a venue with a thousand phones. Here's the same thing on AWS." | Click **"Forward a scam SMS"** on the site. The count and the Spreading card show the same thing. Keep talking; the SMS usually arrives mid-sentence. |
| The district warning doesn't reach Phone B | Nothing. | Point at the "neighbours warned" tile on the Scam Radar panel. |
| The missed call isn't detected after 15 s | "Or she can just text OK." | B sends `OK` from the Nokia. The same update goes to Phone B. |
| Phone B shows no "Check-in missed" | "Here's what her son receives." | Show the CHECKIN_MISSED trace in the pipeline or recent traces. |
| Bedrock is slow or failing | Nothing. The verified fallback answers automatically. | Carry on. |
| Everything is down | "We recorded this run last night." | Play the backup video. |

> ⚠️ **Never give 3 missed calls within a minute: that triggers SOS.** For the check-in, give one ring, then hang up.

---

## Checklist

### Tonight (16 Dec)
- [ ] The team leader deploys `demo-day` to live (backend redeploy, then frontend). Check that `/health` and the CloudFront page load.
- [ ] `DEMO_OPEN_UNTIL` covers all of 17 Dec (`1797532140` = 17 Dec 23:59 IST).
- [ ] **Test the two parts that haven't been tested on live yet**:
  - the district SCAM WARNING reaching Phone B
  - a single missed call being detected (live stats show 0 missed calls so far)

  If either fails, cut that line from the script and use the fallback.
- [ ] **Gateway phone:**
  - TextBee is receiving.
  - MacroDroid's *Call Missed → HTTP POST* works.
  - TextBee and MacroDroid batteries are set to **Unrestricted**.
  - Mobile data is on, and the charger is packed.
  - Check the SIM's daily SMS cap and balance.
- [ ] Rehearse the whole script twice **on the website only**. The Nokia only gets 8 SMS a day, so save them for tomorrow. Time it; if it runs over 3:00, shorten Deadline Watch first.
- [ ] **Record a backup video** of the full flow.
- [ ] Bring a phone hotspot for the laptop and gateway phone.

### Morning of 17 Dec
- [ ] From another phone, send the reworded scam text (the `SCAM_2` wording in `frontend/src/App.tsx`) **to the Nokia**, so on stage B only has to press Forward.
- [ ] From the Nokia, send `SAFE ADD <Phone B number>`, then `CHECKIN ON <time>`.
  - Set the time **at least 30 minutes before your slot**, because the sweep runs every 15 minutes.
  - After that, **don't call from the Nokia** until the demo.
- [ ] Phone B sends `ALERT ON THANE` (only if the district warning passed tonight).
- [ ] Nokia SMS budget: 2 before the demo and 1–2 on stage, so it stays under 8.

### 30 minutes before the slot
- [ ] Phone B already shows "Check-in missed". If it doesn't, wait for the next 15-minute sweep.
- [ ] Optional clean slate: the team leader deletes the DynamoDB item `SCAM#CAMPAIGNS` / `ACTIVE`, so the count goes from 1 to 2 on stage.
- [ ] Laptop: open the site, zoom in, close the other tabs.
- [ ] **Phones off silent**, so the judges hear each SMS arrive.

---

## Q&A (2 minutes; keep each answer under 20 seconds)

**"Everyone has smartphones now. Why SMS?"**
We build for the floor, not the ceiling. Shared family phones, empty data packs, weak signal, and portals that need a login all shut people out. SMS and missed calls need none of that, and a missed call costs nothing.

**"How do you catch a reworded scam?"**
We match on what a scam needs, not on its exact words: its type, the phone numbers and links in it, and key phrases. Reports that look alike are grouped into one campaign. A district is only warned once **2 or more different people** report it, so one person can't trigger an alert.

**"Could people abuse it to spread false warnings?"**
A warning needs several different reporters. Each number is rate-limited, and the warning text is fixed by us. Nobody can write their own warning.

**"How do you stop the AI giving wrong information?"**
Deadlines, legal sections and scam rules come from fixed tables, never from the model. Bedrock only writes free-text answers, behind Guardrails and a one-SMS length check. If it fails, the user gets verified text with the official website. Scam checks never say "safe".

**"Where do the deadlines come from?"**
Maharashtra's Right to Public Services notified time limits, and the RTI Act: 30 days, 48 hours where life or liberty is at risk, deemed refusal under s7(2), and first appeal under s19(1). We quote no fees, because they change.

**"What if 10,000 people text at once?"**
SQS absorbs the burst and Lambda drains it with a fixed cap on how many workers run at once. Failures retry 3 times, then go to a dead-letter queue. Shared items like campaigns use versioned conditional writes, so two Lambdas never overwrite each other's update. We have race-condition tests for that.

**"Does an Android gateway phone scale?"**
No, and we don't pretend it does. It's for the pilot. The production path, Amazon SNS with a TRAI DLT-registered template, is already in the code behind a setting. Everything behind the webhook stays the same.

**"Who pays for SMS? What does it cost?"**
The service pays, so the user pays nothing for a missed call. AWS cost is under a paisa per answer and is recorded in every trace. The SMS itself is the real cost, which is why every reply fits in one segment.

**"Privacy?"**
Scam numbers are partly hidden, and reporters are stored as hashes and never shown. Traces expire after 7 days, and real-phone traces stay out of the public feed. Trusted contacts are stored only to send alerts.

**"What else can it do?"**
Live mandi prices, weather and district disaster alerts. Answers in Marathi, Hindi and English, including Hinglish like "hava thane". Scheme and certificate guidance, and SOS. If there's time, show one: send `KANDA LASALGAON` on the site.

**"With one more month?"**
A pilot with one senior-citizens' group and one farmer group, measuring scams reported, late applications chased and missed check-ins. Then voice call-backs in Marathi and Hindi with Amazon Polly, for people who can't read.

## Numbers to have ready (sourced in the README)
- **~710 million** people under mobile broadband coverage don't use mobile internet (GSMA Intelligence 2025)
- **94.2%** of rural households have a phone (NSO 2022-23)
- **5.7%** of people aged 60+ live alone; for women, 9% (LASI Wave 1)
- **15 days**: income certificate limit (Maharashtra RTS); **30 days**: RTI reply (s7(1))
- **439** automated tests
