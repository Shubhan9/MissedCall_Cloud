# Run the new demo site (branch `redesign-console`)

This is the redesigned demo console. It runs on your laptop and talks to the **live AWS backend**, so nothing needs deploying and the current live website stays as it is.

You need Node.js 18 or newer (`node -v`).

```powershell
git clone https://github.com/Shubhan9/MissedCall_Cloud.git
cd MissedCall_Cloud
git checkout redesign-console
cd frontend
npm ci
npm run demo
```

The browser opens at http://localhost:5173 and shows **AWS connected** at the top right.

If you already cloned the repo, run these instead, then `cd frontend`, `npm ci` and `npm run demo`:

```powershell
git fetch origin
git checkout redesign-console
git pull
```

## On the day
- The sun/moon button at the top right switches between the light theme (default, best on a projector) and the dark theme.
- The tabs are **Experience**, **Scam Radar** and **Tech & Impact**. Each one has its own link: `#experience`, `#scam-radar`, `#tech-impact/architecture`.
- Everything typed on the site is answered by the real AWS backend, but **no real SMS is ever sent** from the browser.
- To switch back to the old site, open https://d2c7qf5fnxe561.cloudfront.net

## Putting it on the live URL later (team leader only)
These are the same frontend deploy commands as before, run from this branch. `npm run build` reads the API URL from `VITE_API_URL`.
