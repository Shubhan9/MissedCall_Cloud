# Deploy everything to live (for the stack owner's coding agent)

This puts the latest work on the live stack `missedcall-cloud` (ap-south-1) and its CloudFront site.
It is one branch, `live-release` on https://github.com/Shubhan9/MissedCall_Cloud, and one `./deploy.sh` run.

## What changes on live

- **New website** (same CloudFront URL): demo console with three scenarios (Scam Radar, Deadline Watch,
  Family Check-in), live AWS pipeline graph per SMS, Scam Radar tab, Tech & Impact tab, light/dark theme.
- **New SMS command, trains**, from the RailRadar API:
  - `TRAIN THANE KURLA` / `TRAIN PUNE TO MUMBAI`: next 3 direct trains in the order they will come (timetable + live delay).
  - `TRAIN 12110`: one train's delay and position.
  - Without a key, or if RailRadar fails, it replies with the official 139 enquiry. Nothing else breaks.
- **Docs**: demo script, idea brief, README.
- **Unchanged**: everything already on live. The branch contains all of `demo-day` (checked: `demo-day` is an ancestor).
  No table, queue, scheduler or secret is replaced. One new optional stack parameter: `RailRadarApiKey` (NoEcho).

## Rules for the agent

- Never print, echo, log or commit any value from `deploy.env`. Check secrets only by length or `grep -c`.
- Never commit `deploy.env` (it is git-ignored; keep it that way).
- The human pastes the RailRadar key into `deploy.env` themselves. Do not ask for it in chat.
- Stop and report if any step fails. Do not "fix" by changing stack names, deleting resources or disabling checks.

## Steps

### 0. Preconditions (check, do not change)

```bash
aws sts get-caller-identity --query Account --output text   # must be the account that owns missedcall-cloud
aws cloudformation describe-stacks --stack-name missedcall-cloud --region ap-south-1 \
  --query "Stacks[0].StackStatus" --output text              # must end in _COMPLETE
sam --version && node --version && python3 --version        # SAM CLI, Node 20+, Python 3.12 (same as last deploy)
```

From the repo folder used for the last live deploy (the one with the live `deploy.env`):

```bash
grep -E "^STACK_NAME=" deploy.env            # must be STACK_NAME=missedcall-cloud
grep -cE "^CREATE_FRONTEND=false" deploy.env # must be 0 (true or missing = website is deployed)
git status --short                           # note anything uncommitted; do not discard it
git rev-parse --abbrev-ref HEAD; git rev-parse --short HEAD   # write this down: it is the rollback point
```

### 1. Get the release branch

```bash
git remote add shubhan https://github.com/Shubhan9/MissedCall_Cloud.git 2>/dev/null || true
git fetch shubhan
git checkout -b live-release shubhan/live-release
git log --oneline -1      # expect "Merge branch 'trains' into live-release" or a later commit on that branch
```

### 2. Add the RailRadar key (human does this)

The human opens `deploy.env` and adds one line at the end, pasting the key Shubhan sent privately:

```
RAILRADAR_API_KEY=rg_...
```

Agent checks only that it is there:

```bash
grep -cE "^RAILRADAR_API_KEY=rg_.+" deploy.env   # expect 1
```

If the key is not available, skip this step. Trains will answer with the 139 referral; everything else works.

### 3. Test before deploying

```bash
python3 -m pip install -q pytest boto3     # if not already installed
python3 -m pytest -q tests                 # expect: 458 passed
cd frontend && npm ci && npm run build && cd ..   # expect "built in ..." and no errors
rm -rf frontend/dist
```

### 4. Deploy (backend + website)

```bash
./deploy.sh
```

It runs `sam build`, `sam deploy` (reads `deploy.env`), builds the website with the live API URL,
syncs it to the S3 bucket and invalidates CloudFront. Takes about 5 minutes.
Expect at the end: `Deployment complete!` and the CloudFront URL `https://d2c7qf5fnxe561.cloudfront.net`.

### 5. Verify on live

```bash
API=https://uhkx78rqcc.execute-api.ap-south-1.amazonaws.com
curl -s $API/health                     # expect {"status": "ok", ...}

# Browser-style test message: never texts a real phone.
curl -s -X POST $API/webhook -H "Content-Type: application/json" \
  -d '{"phone":"+910000000000","channel":"EMULATOR","text":"TRAIN THANE KURLA","lang":"auto","simulate_rupee_trap":false,"session":"deploy-check"}'
sleep 8
curl -s "$API/traces?limit=5" | python3 -c "import sys,json;[print(t['intent'],'|',t['reply']) for t in json.load(sys.stdin)['traces'][:3]]"
```

Expect a line starting `TRAIN_NEXT | TNA>CLA next: ...` with times after the current time.
If it says `Train data is unavailable ... 139`, the key is missing or wrong (step 2); the rest of live is fine.

Then open https://d2c7qf5fnxe561.cloudfront.net (hard refresh, Ctrl+Shift+R):
- Tab title is "MissedCall Cloud · live demo console", top right says "AWS connected".
- Scam Radar scenario: "Forward suspicious SMS" gets a HIGH RISK reply and the pipeline graph lights up.
- Under "Everything else, by SMS", Trains, "Next trains, A to B" gets a train list.

Optional real-phone check: from the keypad phone, SMS `TRAIN THANE KURLA` to the gateway number. Expect one SMS back.

### 6. Put the code in the submission repo (only after step 5 passes)

```bash
git push origin live-release
git push origin live-release:main     # fast-forward; refuses if main has commits not in this branch, then stop and report
```

`main` then matches what is live. Skip this if the team wants `main` left as is.

## Rollback

If the new site or anything else misbehaves:

```bash
git checkout <the branch/commit written down in step 0>   # e.g. demo-day
./deploy.sh
```

That restores the previous backend and website. The extra `RAILRADAR_API_KEY` line in `deploy.env` is
ignored by older versions (deploy.sh only passes parameters the template declares). No data is lost either way.

## Notes

- RailRadar free plan: 500 requests a month, non-commercial. The code caches results in DynamoDB and stops
  calling RailRadar after 40 calls a day, replying with the 139 referral instead.
- RailRadar is third-party and crowdsourced, not Indian Railways. Live replies say so.
- The demo script's button names are for the old site. On the new site: Scam Radar scenario, then
  "Forward suspicious SMS" and "Simulate another citizen's report"; Deadline Watch, then "Check my deadline";
  Family Check-in, then steps 1 to 4.
