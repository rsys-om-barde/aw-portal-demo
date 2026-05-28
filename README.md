# AW Client Report Portal — Demo

Working demo for the Sagan AI engineer test: a portal where the EF team enters client financial data and generates **SACS** (cashflow) and **TCC** (net worth) PDF reports.

Built to match **PRD v1.0** stack:

| Layer | PRD | This demo |
|-------|-----|-----------|
| Hosting | Railway | Ready via `Procfile` + `railway.toml` |
| Frontend | HTML + CSS + JS | `templates/` + `static/` |
| Backend | Python | Flask |
| Database | SQLite on Railway volume | `RAILWAY_DATABASE_PATH` env |
| PDF | ReportLab | `pdf_sacs.py`, `pdf_tcc.py` |
| AI | None (V1) | None |

## Features (user stories)

1. **Client profile** — Add/edit clients, account structure, static SACS fields
2. **Quarterly report** — Pre-filled form, live calculations, validation
3. **PDF generation** — Download SACS + TCC matching video/PRD layout
4. **Export** — PDF download

### Calculation rules (from PRD / video)

- SACS excess = Inflow − Outflow  
- Target = 6 × monthly expenses + insurance deductibles (or manual override)  
- TCC grand total = C1 retirement + C2 retirement + non-retirement + trust  
- Trust **not** included in non-retirement total  
- Liabilities **separate** — not subtracted from net worth  

## Local run

```bash
cd ~/Downloads/aw-portal-demo
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://localhost:5050 — two seeded clients are created on first run:

- `Sample Client` — full video-aligned profile (20 accounts)
- `PRD Story Sample` — compact profile using explicit PRD example values
- `Nguyen Wealth Family` — large married portfolio (5 retirement accts, vacation home, 3 liabilities)
- `Patel Solo Plan` — single-client showcase (no spouse, no trust)
- `Chen-Williams Trust` — mid-size married couple with pension + HELOC

(Uses port **5050** locally because macOS often reserves 5000 for AirPlay.)

To reset sample data after pulling updates:

```bash
rm aw_portal.db && python app.py
# or: FORCE_RESEED=1 python app.py
```

## Step-by-step: add client, generate report, and verify calculations

Use this section as a quick manual test.

### 1) Start the app

```bash
cd ~/Downloads/aw-portal-demo
source .venv/bin/activate
python app.py
```

Open `http://localhost:5050`.

### 2) Add a test client (exact values)

Go to **Add Client** and enter:

- Display name: `QA Test Family`
- Client 1: `Alex Test`, DOB `1985-01-10`, SSN last4 `1111`
- Client 2: `Jamie Test`, DOB `1987-02-20`, SSN last4 `2222`
- Monthly inflow: `10000`
- Monthly outflow: `7000`
- Insurance deductibles: `3000`
- Private reserve target: leave blank (auto-calc)
- Trust address: `123 Test St, Atlanta, GA`
- Inflow split: `6000` and `4000`

Add these accounts:

- `client1`, `retirement`, account type `IRA`, label `IRA`, last4 `1111`
- `client2`, `retirement`, account type `401K`, label `401K`, last4 `2222`
- `joint`, `non_retirement`, account type `Checking`, label `Checking`, last4 `3333`
- `joint`, `trust`, account type `Trust`, label `Family Trust`
- `joint`, `liability`, account type `Mortgage`, label `Mortgage`, interest rate `4.0`

Save client.

### 3) Generate a report (exact balances)

Open the client, click **Generate Report**, and use:

- Report date: any date (ex: `2026-05-28`)
- Private reserve balance: `25000`
- Schwab brokerage balance: `30000`
- Schwab cash balance: `2000`
- Trust value: `500000`
- IRA balance: `120000`, IRA cash: `1000`
- 401K balance: `80000`
- Checking balance: `15000`
- Mortgage balance: `200000`

Submit and generate the report.

### 4) Expected results (pass/fail check)

#### SACS expected

- Inflow = `10000`
- Outflow = `7000`
- Excess = `3000` (Inflow - Outflow)
- Target = `45000` (`6 x 7000 + 3000`)
- Private reserve balance = `25000`

#### TCC expected

- C1 retirement total = `120000`
- C2 retirement total = `80000`
- Non-retirement total = `15000`
- Trust value = `500000`
- Grand total = `715000` (`120000 + 80000 + 15000 + 500000`)
- Liabilities total = `200000` (shown separately, not subtracted)

If your generated SACS/TCC values match these numbers, calculations are correct.

### 5) Quick regression check using seeded Sample Client

Seeded sample values currently compute to:

- SACS excess = `$3,000.00`, target = `$77,000.00`
- TCC grand total = `$326,500.91`
- TCC liabilities total = `$416,030.07` (separate, not subtracted)

### 6) PRD story sample (seeded) expected values

`PRD Story Sample` is pre-seeded to mirror PRD example numbers:

- Inflow = `$15,000`, Outflow = `$11,000`, Excess = `$4,000`
- SACS target = `$69,000` (`6 x 11,000 + 3,000 deductibles`)
- Retirement total = `$26,000` (`IRA 11,000 + Roth IRA 15,000`)
- Non-retirement total = `$50,000` (brokerage)
- Trust value = `$450,000`
- TCC grand total = `$526,000` (`26,000 + 50,000 + 450,000`)
- Liabilities total = `$200,000` (shown separately; not subtracted)

## Deploy to Railway (PRD hosting)

1. Push this folder to a GitHub repo.
2. Create a project at [railway.app](https://railway.app) → **Deploy from GitHub**.
3. Add a **Volume** mounted at `/data`.
4. Set environment variables:
   - `RAILWAY_DATABASE_PATH=/data/aw_portal.db`
   - `SECRET_KEY=<random-secret>`
5. Railway detects `Procfile` and runs `gunicorn app:app`.

## Optional: Canva export

The PRD lists Canva export as a "nice-to-have for V1 — PDF download is the primary output." The portal supports it as a fully optional integration backed by the **Canva Connect API** (OAuth 2.0 + PKCE).

### Setup (one-time)

1. Create a Canva Connect app: <https://www.canva.com/developers/>
2. In the Canva developer console, set the **Authentication → Redirect URLs** to exactly match the URL the app will use, e.g.:
   - Local: `http://localhost:5050/canva/callback`
   - Production: `https://<your-deploy-host>/canva/callback`
3. Copy the **Client ID** and **Client Secret** into your environment (`.env` locally, Variables tab on Railway):

   ```
   CANVA_CLIENT_ID=<from canva developer console>
   CANVA_CLIENT_SECRET=<from canva developer console>
   CANVA_REDIRECT_URI=http://localhost:5050/canva/callback   # must match exactly
   ```

   Optional overrides:
   - `CANVA_SCOPES` — defaults to `asset:write design:content:write design:meta:read`
   - `CANVA_API_TOKEN` — power-user fallback (skips OAuth entirely)

4. Restart the app. The header now shows a **Connect Canva** button.

### Connecting

- Any team member clicks **Connect Canva** in the header → they're redirected to Canva, sign in, approve the requested scopes, and are bounced back to the portal.
- Access + refresh tokens are stored in SQLite (`canva_tokens` table). Access tokens are auto-refreshed when they're within 60 seconds of expiry, so the team only has to authorize once.
- Click **Disconnect** in the header at any time to clear the stored token.

### Using

On any report result page, an "Open in Canva (optional)" card now offers **Send SACS to Canva** and **Send TCC to Canva** buttons. On click the portal:

1. Generates the PDF in-memory.
2. Uploads it as an asset via `POST /v1/asset-uploads` and polls the async job.
3. Creates a new design from the asset via `POST /v1/designs` (`design_type: doc`).
4. Opens the returned `edit_url` in a new tab so the team can polish the report visually before sending it to clients.

If `CANVA_CLIENT_ID` / `CANVA_CLIENT_SECRET` are not set the entire UI is hidden and the app behaves exactly as before — PDF download remains the primary output.

## Assumptions (for Loom)

- Sample PDFs from Dropbox were not provided; PDF layouts approximated from PRD + video walkthrough.
- No external APIs (Schwab, Zillow, RightCapital) — manual entry only for V1.
- Canva export is supported via an optional `CANVA_API_TOKEN`; PDF download is the primary output (per PRD).
- No authentication (3-person internal team).

## Project structure

```
app.py              # Flask routes
database.py         # SQLite + seed
calculations.py     # SACS/TCC math
pdf_sacs.py         # SACS ReportLab PDF
pdf_tcc.py          # TCC ReportLab PDF
canva_client.py     # Optional Canva Connect API integration
templates/          # HTML
static/css|js/      # Frontend
requirements.txt
Procfile            # gunicorn for Railway
railway.toml
.env.example
```
