# Demo-day deployment verification

Verified on 16 December 2026 in AWS Mumbai (`ap-south-1`).

## Deployed

- Fork branch: `Shubhan9/MissedCall_Cloud:demo-day`, integrated into the owner's `demo-day` branch.
- Round 1 preserved as tag `round1-submitted` at `e481809`.
- Both `missedcall-cloud-dev` and `missedcall-cloud` reached `UPDATE_COMPLETE`.
- Live site: https://d2c7qf5fnxe561.cloudfront.net/
- Live API: https://uhkx78rqcc.execute-api.ap-south-1.amazonaws.com
- Dev API: https://uxrm69lmk7.execute-api.ap-south-1.amazonaws.com
- CloudFront invalidation completed; HTTP 200 served the new frontend bundle.
- Existing TextBee parameters were retained using CloudFormation `UsePreviousValue`; the data.gov.in key and missed-call secret supplied locally were applied without printing them.
- Demo window ends 17 December 2026, 23:59 IST. Guardrails remain enabled.
- Live scheduler `missedcall-cloud-alerts-every15m` is enabled at `rate(15 minutes)`.
- [Live impact dashboard](https://ap-south-1.console.aws.amazon.com/cloudwatch/home?region=ap-south-1#dashboards/dashboard/missedcall-cloud-impact).

## Validation and fixes

- 359 Python tests passed; production frontend build passed.
- All 33 production smoke queries returned traces and one-segment responses. These were emulator requests, not real-phone delivery tests.
- Current CPCB Thane/Wagle air data, dated AGMARKNET alternative-market price, Open-Meteo forecast, India Post PIN data, and NDMA SACHET alerts returned successfully.
- Lasalgaon had no report: the response explicitly identified the alternative Manmad market and date.
- PM-KISAN returned a sourced answer with Bedrock tokens and the Guardrails stage recorded.
- A repeated emulator community report changed the count from one to two; reports remain labelled unverified.
- Emulator SAFE/SOS exercised simulated fanout only. No test alert was sent to a real contact.
- Corrected alert-feed failures so they cannot falsely claim there are no active alerts.
- Made scheduler names stack-specific so dev and live can coexist.
- Removed model thinking tags from SMS output and added a single bounded shortening attempt for oversized answers. Grounding remains required when configured.
- Retained the requested AWS architecture diagram in the build summary.

Python 3.12 was not installed locally (tests ran on Python 3.13). The functions contain source-only Python and JSON with no packaged third-party dependencies. Their ZIPs were uploaded to the private deployment bucket and the SAM template was deployed through CloudFormation's SAM transform. AWS ran the deployed Python 3.12 functions during smoke tests. The literal `bash deploy.sh` path was not used.

## Remaining limitations and manual checks

- Pension and Marathi Ayushman smoke questions still returned a cautious referral fallback; a trace and token count do not prove a useful answer. Do not present these as fully working conversational examples.
- The smoke script prints results; its exit code alone is not an acceptance test for answer quality.
- `deploy.env` has the user-supplied keys, but its TextBee fields were not populated from AWS. Do not use it to redeploy live until all required gateway values are filled in privately.
- Both AWS stacks remain deployed, including their scheduled alert pollers.
- `main` has not been merged. Complete the real-phone checks below before merging `demo-day`.

## Phone checklist

Keep the Samsung gateway online with TextBee gateway and Receive SMS enabled. The second phone can have Wi-Fi and mobile data off, but needs cellular SMS service.

1. From the second phone, send `HELP`, `HAVA THANE`, `KANDA LASALGAON`, and `PIN 422001` to the Samsung. Confirm one reply for each.
2. Install MacroDroid on the Samsung. Create a macro triggered by **Call Missed** from any number.
3. Add an HTTP POST action to `https://uhkx78rqcc.execute-api.ap-south-1.amazonaws.com/webhook/missedcall`, content type `application/json`, header `x-missedcall-secret` set to your private `MISSEDCALL_SECRET`.
4. Set body to `{"caller":"<caller number>"}` and replace the placeholder using MacroDroid's caller-number magic text; do not send the literal placeholder.
5. Save/enable the macro and grant its required phone permissions. Give one missed call from the second phone; a new caller should receive HELP.
6. Send `KANDA LASALGAON`, wait over 60 seconds, then give one missed call to refresh that query.
7. With a consenting test contact, send `SAFE ADD <their number>`. Wait over 60 seconds, then give three missed calls within one minute. Confirm the contact receives the test SOS. This is a pilot alert feature, not an emergency service.
8. Run `docs/DEMO_SCRIPT.md` and merge only after the physical tests pass.
