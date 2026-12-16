# MissedCall Cloud
## Idea brief

Campus to Cloud Hackathon · Techfest, IIT Bombay · Demo Day, 17 December 2026

### Problem
Almost every rural Indian household has a phone (94.2%, NSO 2022-23). Yet about 710 million people living under mobile broadband coverage do not use mobile internet (GSMA Intelligence 2025). Even in families with a smartphone, it is often shared, the data pack runs out, and the information people need sits in English-language portals behind logins.

That information includes where to apply for an income certificate and the legal deadline, whether the air is safe for an asthmatic parent today, the official MSP for a crop, tomorrow's rain, how to get a pension or an Ayushman card, and which helpline to call. It is published, but in English portals, PDFs and Acts, behind OTPs and captchas. Even people with internet struggle to find it; without internet it is out of reach entirely.

### Who it serves
- **Small farmers** (88% of holdings are under 2 hectares): MSP, mandi prices, weather, PM-KISAN, crop insurance.
- **Elderly people and women:** certificates, pensions, ration cards, air-quality warnings, health schemes, helplines, a trusted-contact SOS, and a daily check-in for people who live alone (5.7% of Indians aged 60+, 9% of older women; LASI Wave 1).
- **Anyone targeted by SMS scams:** forward a doubtful SMS and get a verdict; reworded copies from different people are grouped into one campaign and the district is warned.
- **City residents:** shared reports on water supply and local-train delays where no official live feed exists.
- **Students:** scholarship portals.
- **Anyone** with a basic phone, signal and no data.

### How it works
- The user sends a short SMS in Hindi, Marathi or English (English letters or Devanagari), or simply gives a missed call, to the service number. `HELP` or `मदत` gives a numbered menu. One SMS comes back:
  - `उत्पन्नाचा दाखला`: where to apply, the deadline under the Maharashtra Right to Public Services Act, and whom to appeal to if it is late
  - `hava thane`: live air quality from government monitors, with advice for the elderly and asthma patients
  - `soyabean msp`: the official minimum support price
  - `KANDA LASALGAON`: today's AGMARKNET price, with market and date
  - `wagle pani nahi aaya`: a community water report; `PANI WAGLE` shows what neighbours report, confirmed only once 2+ phones agree
  - `MAUSAM NASHIK`: 2-day rain chance and temperature
  - any question in Hinglish, Marathi or English: an answer from official sources, with the source named, or an honest "not sure" with the right helpline
  - a **missed call**: repeats the caller's last price, weather or air-quality query, at no cost to the caller
  - `SAFE ADD <number>`, then `SOS` or **3 missed calls**: alerts up to 3 trusted contacts and points to 112
  - **Scam Radar:** forward any doubtful SMS. The reply gives a scam verdict (never "safe") and the 1930 cyber-fraud helpline. When 2+ different people report the same scam, even reworded, every subscriber in that district gets a warning SMS. `CHECK <number>` shows how often a number was reported.
  - **Deadline Watch:** `APPLIED UTPANNA 05-12` records the date you applied. If the legal time limit (RTS Act, or 30 days for RTI) passes, an SMS tells you it is late and names the officer to appeal to. `GOT UTPANNA` closes it.
  - **Daily check-in:** `CHECKIN ON 8PM` asks for one free missed call a day. If none comes, trusted contacts are told to call; a later missed call or `OK` tells them all is well.
- On AWS, common questions are answered without AI, so they never fail. For anything else, Amazon Bedrock understands the question and calls tools for live data. Bedrock Guardrails blocks any answer not grounded in that data. A deterministic guard keeps every reply to one SMS segment, the cheapest possible. An EventBridge schedule runs every 15 minutes to send deadline reminders, missed check-ins and district alerts.

### Why it is different
- It works on the phone people already have, with zero data and zero app.
- A missed call is free for the caller and already familiar from banking.
- Answers are grounded in tools, with a refusal path, instead of chatbot guesses.
- Safety alerts work even when typing is unsafe.
- Citizens become the data source for water and trains, where no official feed exists, and for scams: each report protects the next person in the district.
- It acts on the user's behalf over time: it remembers deadlines and check-ins and sends the SMS when it matters, instead of only answering questions.
- A live impact panel and CloudWatch dashboard measure what people ask, in which script, how fast and at what cost.

### Impact and next step
A farmer can compare the mandi price with the MSP before deciding where to sell. A mother can learn the certificate deadline and the appeal officer before paying an agent. An elderly person can find out how to apply for a pension without visiting an office. Someone in danger can alert family with three missed calls. A scam reported by two neighbours reaches the whole district before it reaches the next victim. An older person living alone gets a free daily safety net.

Next, pilot it with one Nashik-district farmer group and one self-help group. Measure task completion, comprehension of the one-SMS answers, and delivery time. Then move from the Android gateway to a DLT-registered SMS route and a telecom missed-call number.

### Links
- [Live prototype](https://d2c7qf5fnxe561.cloudfront.net/)
- [Code repository](https://github.com/manishraje28/MissedCall_Cloud)
- [AGMARKNET dataset, data.gov.in](https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi)
- [Aaple Sarkar (Maharashtra services)](https://aaplesarkar.mahaonline.gov.in/)
