# SnackSlot Vending — Web Ordering App

A full-stack food vending / ordering web app: customers browse the live "machine"
menu, order ahead, and pay by M-Pesa or at pickup; staff manage stock and orders
from a dashboard, and customers get SMS/email updates as their order moves along.

Backend is Python (Flask + SQLite). Frontend is plain HTML, CSS and JavaScript —
no build step required.

## Features

**Customer storefront** (`/`)
- Browse menu by category, live stock, vending "slot codes" (A1, B2…)
- Cart, checkout with name + phone + optional email
- **Pay with M-Pesa** (STK push prompt to their phone) or **pay at pickup**
- Live payment status while waiting for the M-Pesa prompt to be accepted
- Instant pickup code and order tracking by code
- SMS + email notifications: order confirmed, payment confirmed, status updates
- Fully responsive, from small phones to desktop
- Product photos (optional) with automatic emoji fallback
- Branding (name, tagline, currency, logo) driven by config, not hardcoded

**Staff dashboard** (`/admin`)
- Primary administrator login plus admin-created staff accounts
- Permission controls for Orders and Menu items; only the primary administrator
  can manage staff accounts
- Today's orders, revenue, pending/preparing counts, low-stock alert
- Order list with payment status (paid / awaiting M-Pesa / pay at pickup),
  customer contact info, filtering, and one-click status updates
  (each status change texts/emails the customer automatically)
- Full menu CRUD: add, edit, delete items; assign a product photo from a
  simple dropdown (drop product files on the server)
- Set or reset the storefront hero background image from the staff dashboard

## Project structure

```
vending_app/
├── app.py                # Flask app & all API routes
├── database.py            # SQLite data access layer (no ORM dependency)
├── mpesa.py                # Safaricom Daraja STK Push integration
├── notifications.py         # Twilio SMS + Gmail SMTP email
├── requirements.txt
├── Procfile                 # gunicorn start command for deployment
├── .env.example               # every environment variable, documented
├── templates/
│   ├── index.html
│   └── admin.html
└── static/
    ├── css/ (style.css, admin.css)
    ├── js/  (app.js, admin.js)
    ├── product_images/     # drop product photos here (see its README.md)
    └── branding/            # drop logo.png here (see its README.md)
```

## Running locally

```bash
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env            # then edit values as needed

python app.py
```

The app loads `.env` from the project directory automatically when it starts.
Values already set in the process environment take precedence. Restart the app
after changing `.env` for the updates to take effect. When using Podman Compose,
the branding values in `.env` are passed into the container.

Visit `http://localhost:5000` for the storefront and `http://localhost:5000/admin`
for the staff dashboard. On first run, the SQLite database (`vending.db`) is
created automatically and seeded with a starter menu — replace or edit these
items from the admin dashboard.

Default admin login (**change this before going live**):
- **Username:** `admin`
- **Password:** `vending123`

Every integration below (M-Pesa, SMS, email) is **optional** — leave its
environment variables blank and that feature quietly disables itself
(the storefront just won't offer it) without breaking anything else.

---

## Setting up M-Pesa payments

This uses Safaricom's Daraja API, specifically **STK Push / Lipa Na M-Pesa
Online** — the customer gets a prompt on their phone and enters their PIN.

1. Create a free account at **https://developer.safaricom.co.ke**.
2. Create a new app in the dashboard — this gives you a **Consumer Key** and
   **Consumer Secret** for the **sandbox** environment.
3. Under "Test Credentials" / the Lipa Na M-Pesa Online sandbox app, note the
   default sandbox shortcode (`174379`) and passkey (Safaricom publishes a
   standard sandbox passkey in their docs — copy it from there).
4. Set these in your `.env` / hosting environment variables:
   ```
   MPESA_ENV=sandbox
   MPESA_CONSUMER_KEY=...
   MPESA_CONSUMER_SECRET=...
   MPESA_SHORTCODE=174379
   MPESA_PASSKEY=...
   MPESA_CALLBACK_URL=https://yourdomain.com/api/mpesa/callback
   ```
5. **`MPESA_CALLBACK_URL` must be a public HTTPS URL** — Safaricom's servers
   POST the payment result to it. `localhost` will not work. While developing
   locally, use a tunnel like **ngrok** (`ngrok http 5000`) and put the
   generated `https://....ngrok-free.app/api/mpesa/callback` URL here.
6. Test with the sandbox test phone number Safaricom provides in their docs
   (in sandbox mode, no real money moves).
7. **Going live:** apply for production (Go-Live) credentials from Safaricom
   for your actual Paybill/Till number, then set `MPESA_ENV=production` and
   swap in the production key/secret/shortcode/passkey.

If these variables are left blank, the storefront simply won't show the
"Pay with M-Pesa" option — customers will only see "pay at pickup," and
nothing else breaks.

## Setting up SMS notifications (Twilio)

1. Create an account at **https://console.twilio.com** and buy/verify a
   phone number capable of sending SMS (Twilio trial accounts include a
   free number and free credit).
2. From the console dashboard, copy your **Account SID** and **Auth Token**.
3. Set:
   ```
   TWILIO_ACCOUNT_SID=...
   TWILIO_AUTH_TOKEN=...
   TWILIO_FROM_NUMBER=+1XXXXXXXXXX
   ```
4. Customer phone numbers are normalized to E.164 assuming Kenya (`+254...`)
   by default — see `_to_e164()` in `notifications.py` if you serve a
   different country and need to adjust this.

Leave these blank to disable SMS — the app just won't send texts.

## Setting up email notifications (Gmail SMTP)

1. Turn on **2-Step Verification** on the Gmail account you want to send from
   (required for App Passwords): https://myaccount.google.com/security
2. Generate an **App Password** at https://myaccount.google.com/apppasswords
   (choose "Mail" as the app). Copy the 16-character password.
3. Set:
   ```
   SMTP_EMAIL=you@gmail.com
   SMTP_APP_PASSWORD=xxxxxxxxxxxxxxxx
   SMTP_FROM_NAME=SnackSlot
   ```
Leave these blank to disable email — SMS-only (or neither) still works fine.
Email is only sent to customers who provide an email address at checkout
(it's optional on the form).

## Rebranding

All of this is environment-variable driven — no code edits needed:

```
BUSINESS_NAME=Your Business Name
BUSINESS_TAGLINE=Your tagline here
CURRENCY_SYMBOL=KES     # or "$", "€", "R", etc. — include a trailing space if you want one
```

**Logo:** drop a `logo.png` into `static/branding/`. It automatically appears
in the storefront header, admin header, and staff login screen. No logo? A 🥤
emoji is shown instead — nothing breaks either way.

**Colors:** all defined as CSS variables at the top of `static/css/style.css`:
```css
:root {
  --coral: #FF5A5F;
  --teal: #0B7A75;
  --mango: #FFB627;
  /* ...etc. */
}
```
Change these values to re-theme the whole app in one place.

**Product photos:** drop image files into `static/product_images/`, then in
the admin dashboard (Menu items → Edit/Add item), pick the file from the
"Photo" dropdown. Items without a photo show their emoji instead.



**Storefront hero background:** in the admin dashboard, open Menu items and
upload a PNG, JPG, WEBP, or GIF image (up to 5 MB). Use “Use default
background” to restore the gradient.

---

## Deploying to production

**Recommended for this app: Render**, on the low-cost **Starter** web
service plan (~$7/mo) with a small **persistent disk** (~$1–2/mo for 1–2GB).
This gets you: an always-on server (needed so Safaricom's M-Pesa callback
always has somewhere to land), a stable public HTTPS URL (needed for the
M-Pesa callback and for outbound calls to Twilio/Gmail), and persistent
storage for the SQLite database — all for roughly **$8–9/month total**,
with a simple, beginner-friendly dashboard and Git-based deploys.

(Render's *free* tier looks tempting but isn't a good fit here: it spins
down after 15 minutes of inactivity — so a customer's M-Pesa payment could
complete while your server is asleep and Safaricom's callback would be
missed — and its filesystem is not persistent, so your menu/orders would
reset on every restart.)

### Step-by-step (Render)

1. **Push this project to GitHub** (or GitLab/Bitbucket). Render deploys
   straight from a Git repo.
   ```bash
   cd vending_app
   git init
   git add .
   git commit -m "Initial commit"
   git branch -M main
   git remote add origin https://github.com/fitz/vending_app.git
   git push -u origin main
   ```

2. **Create a Render account** at https://render.com and click
   **New → Web Service**, then connect your GitHub repo.

3. **Configure the service:**
   - **Name:** e.g. `snackslot-vending`
   - **Region:** pick the one closest to your customers
   - **Branch:** `main`
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app --bind 0.0.0.0:$PORT --workers 3 --timeout 60`
   - **Instance Type:** Starter ($7/mo) — do *not* pick Free, for the reasons above

4. **Add a persistent disk** (so your SQLite database survives deploys):
   - In the service settings, go to **Disks** → **Add Disk**
   - Mount path: `/data`
   - Size: 1GB is plenty to start
   - This costs roughly $0.25/GB/month on Render (check current pricing)

5. **Set environment variables** (Settings → Environment):
   ```
   SECRET_KEY=<generate a long random string>
   ADMIN_USERNAME=<your choice>
   ADMIN_PASSWORD=<a strong password>
   VENDING_DB_PATH=/data/vending.db
   BUSINESS_NAME=Your Business Name
   BUSINESS_TAGLINE=Your tagline
   CURRENCY_SYMBOL=KES 
   MPESA_ENV=production
   MPESA_CONSUMER_KEY=...
   MPESA_CONSUMER_SECRET=...
   MPESA_SHORTCODE=...
   MPESA_PASSKEY=...
   MPESA_CALLBACK_URL=https://your-service-name.onrender.com/api/mpesa/callback
   TWILIO_ACCOUNT_SID=...
   TWILIO_AUTH_TOKEN=...
   TWILIO_FROM_NUMBER=...
   SMTP_EMAIL=...
   SMTP_APP_PASSWORD=...
   SMTP_FROM_NAME=Your Business Name
   ```
   (You can leave any of the M-Pesa/Twilio/SMTP block blank if you're not
   using that feature yet — add it later without redeploying code.)

6. **Deploy.** Render builds and starts the service automatically. You'll get
   a URL like `https://snackslot-vending.onrender.com`. Use that same domain
   in `MPESA_CALLBACK_URL` above (update it once you know the final URL, then
   redeploy or just update the env var — Render restarts automatically).

7. **Add a custom domain** (optional): Settings → Custom Domain → follow the
   DNS instructions. Render provisions HTTPS automatically via Let's Encrypt.

8. **Test end-to-end** before telling customers about it:
   - Place a test order with "pay at pickup" — confirm it appears in `/admin`
   - Place a test order with M-Pesa (start in `MPESA_ENV=sandbox` if you
     want to test safely first) — confirm the phone prompt arrives and the
     order flips to "paid" after you complete it
   - Confirm SMS/email notifications arrive if configured

### Cheaper alternative: Fly.io

If you're comfortable with a command-line deploy tool, **Fly.io** is
typically the cheapest option for a small always-on app like this
(often $3–5/month total with a small persistent volume), but requires
installing the `flyctl` CLI and is a bit more hands-on. Render is
recommended above for its simpler, fully browser-based setup.

### Any VPS you already pay for (DigitalOcean, Linode, etc.)

If you already have a small VPS, this app runs happily there for no extra
cost:
```bash
pip install -r requirements.txt
gunicorn app:app --bind 0.0.0.0:8000 --workers 3 --timeout 60
```
Put it behind Nginx or Caddy for free HTTPS (Caddy does this automatically),
and run it under `systemd` so it restarts on crash/reboot.

---

## Notes on scaling beyond this starter

- SQLite is ideal for a single vending location or low-to-moderate traffic.
  For multiple locations or high concurrency, swap `database.py` for
  PostgreSQL — the function signatures can stay the same.
- Stock is decremented as soon as an order is placed (including M-Pesa
  orders still "awaiting payment"), to keep the logic simple. If you get a
  lot of abandoned M-Pesa prompts, consider adding a background job that
  releases stock back after e.g. 10 minutes of no payment confirmation.
- Staff accounts are managed by the primary administrator in the **Staff
  users** tab. Each account can be granted Orders access, Menu items access,
  or both; staff passwords are stored as hashes. The primary administrator is
  the `ADMIN_USERNAME` / `ADMIN_PASSWORD` account configured in the environment
  and retains access to all areas.
- Twilio and Daraja calls happen synchronously inside the request — fine at
  vending-machine scale. At higher volume, consider moving these to a
  background task queue (e.g. Celery, RQ) so a slow SMS/M-Pesa API call
  never delays the customer's checkout response.
