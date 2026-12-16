# Deploying the demo-day version to the live stack

For the owner of the AWS account that runs https://d2c7qf5fnxe561.cloudfront.net. It takes about 45 minutes. **Do the steps in order.**

## 0. Get the code into your repo (5 min)
In your local clone of `manishraje28/MissedCall_Cloud`:

```bash
git fetch origin
git tag round1-submitted e481809           # the exact version submitted in Round 1
git remote add shubhan https://github.com/Shubhan9/MissedCall_Cloud.git
git fetch shubhan
git checkout -b demo-day shubhan/demo-day
git push origin demo-day round1-submitted
```

Leave `main` alone for now. Merge `demo-day` into `main` (a pull request on GitHub) **only after step 6 passes**, so the repo judges see matches what you demo. The `round1-submitted` tag keeps the old version.

## 1. Tools (skip what you have)
AWS CLI v2, AWS SAM CLI, **Python 3.12** (`sam build` needs exactly 3.12), Node 18+, and Git Bash on Windows.

## 2. Log in to AWS (2 min)
```bash
aws login --region ap-south-1      # or: aws configure
aws sts get-caller-identity        # must show YOUR account
```

## 3. Fill in deploy.env (5 min)
```bash
cp deploy.env.example deploy.env   # git-ignored, never commit it
```

| Setting | Value |
|---|---|
| `STACK_NAME` | `missedcall-cloud-dev` for the first test |
| `DATA_GOV_API_KEY` | your own free key from data.gov.in, or the one Shubhan has |
| `TEXTBEE_SEND_URL`, `TEXTBEE_API_KEY`, `TEXTBEE_WEBHOOK_SECRET`, `TEXTBEE_DEVICE_ID`, `TEXTBEE_TEST_PHONE` | the same values the live stack uses now. AWS can't show them back, so get them from the TextBee dashboard or your notes. |
| `MISSEDCALL_SECRET` | the 32-character secret Shubhan generated. Share it privately, not in a group chat. |
| `DEMO_OPEN_UNTIL` | `1797532140` (17 Dec 2026, 23:59 IST) |
| `ENABLE_GUARDRAIL` | `true` |
| `CREATE_FRONTEND` | `false` for the dev test, `true` for the live stack |

## 4. Test copy first (10 min)
```bash
bash deploy.sh                     # prints "API Endpoint: https://....amazonaws.com"
python scripts/smoke_test.py https://<dev-api-endpoint>
```

**What a pass looks like** (on Windows, run `set PYTHONIOENCODING=utf-8` first so Devanagari prints):
- `HELP` gives the numbered menu, and `3` explains certificates.
- `उत्पन्नाचा दाखला कसा काढायचा` gives the income certificate deadline (15 days) and appeal officer.
- `hava thane` gives a live AQI with today's time. `वागळे हवा` gives the same for "Wagle (Thane)".
- `soyabean msp` gives Rs5708/qtl.
- `कांदा भाव लासलगाव` gives a dated AGMARKNET price or the national median, and the weather question gives a forecast.
- The scheme questions (`Pension kaise milega?`, `PM Kisan ka paisa kitna milta hai`, the Marathi Ayushman one) show **`tok=` above 0** and `BEDROCK` in the steps. That proves Bedrock answers in your account. Prices, weather, air, MSP and certificates are answered without Bedrock, so `tok=0` is correct for them.
- Answers that went through the grounding check also show `GUARDRAIL`.
- The water report then `PANI WAGLE` shows "1 person reported…". Run the script a second time and it says "reported by 2 people".
- `SAFE ADD` and `SOS` work.
- `ALERT RAJASTHAN` (or any state with a warning that day) gives an official NDMA SACHET alert, and `इशारा ठाणे` gives either Thane's alert or "No active official alert for Thane". `FRAUD`, `ROJGAR` (Rs317/day), `RATION PHH 4` (20kg), `PIN 422001` (Nashik) and `FAKE UNI MAHARASHTRA` all answer.
- Forward any scam SMS from a phone (or paste one into the smoke test): the reply starts "SCAM ALERT". `CHECK <that number>` says it was reported. `https://<api>/scams` lists the campaign.
- `APPLIED UTPANNA 20-11` replies "… days LATE … Appeal to Tahsildar". `SAFE ADD <a teammate's number>` then `CHECKIN ON <a time 5 minutes from now, e.g. 2130>`: after that time passes (within 15 minutes) the teammate gets "Check-in missed". A missed call or `OK` then tells them you are fine.
- In the AWS console, EventBridge → Scheduler shows `AlertPollerFunctionEvery15Minutes` as Enabled.
- **Every line says `1seg`.**
- The deploy output includes `ImpactDashboardURL`. Open it in the AWS console to see the CloudWatch graphs.

If Bedrock answers but Guardrails blocks good answers, set `ENABLE_GUARDRAIL=false` and run `bash deploy.sh` again.

## 5. Live stack (10 min)
In `deploy.env`, set:
- `STACK_NAME=missedcall-cloud`
- `CREATE_FRONTEND=true`
- every TextBee value filled in. The script refuses to run without them, so the real SMS path can't be wiped.

```bash
bash deploy.sh                     # updates the same API and CloudFront URL, uploads the new website
python scripts/smoke_test.py https://uhkx78rqcc.execute-api.ap-south-1.amazonaws.com
```

The API URL stays the same, so **the TextBee webhook does not need changing.**

## 6. Real phones (15 min)
1. **SMS:** from any Indian mobile (the demo window is open), text `HELP` to the gateway number. You should get one SMS reply.
2. **Missed calls:** on the gateway phone, install **MacroDroid** and create one macro:
   - Trigger: **Call Missed** (any number)
   - Action: **HTTP Request**
     - Method: POST
     - URL: `https://uhkx78rqcc.execute-api.ap-south-1.amazonaws.com/webhook/missedcall`
     - Header: `x-missedcall-secret` = the secret
     - Content type: `application/json`
     - Body: `{"caller":"<caller number>"}`, inserting the caller number from MacroDroid's magic-text list
3. Give the gateway a missed call from another phone. A first-time caller gets the HELP SMS.
4. Text `KANDA LASALGAON`, then give a missed call. You should get the price again.
5. Text `SAFE ADD <teammate number>`, wait 60 s, then give **3 missed calls within a minute**. The teammate gets the SOS.

Then run the night-before checklist in `docs/DEMO_SCRIPT.md`, and merge `demo-day` into `main`.

## Rolling back to the Round 1 version
With `STACK_NAME=missedcall-cloud` and the TextBee values in `deploy.env`:

```bash
git show demo-day:deploy.sh > deploy-new.sh     # the safe script, kept outside the checkout
git checkout round1-submitted
bash deploy-new.sh                               # passes only parameters the old template knows
git checkout demo-day && rm deploy-new.sh
```
