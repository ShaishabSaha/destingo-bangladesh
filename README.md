# DestinGo Bangladesh

Bus-travel platform: passengers search routes, track buses, board by QR, pay from a wallet, hold digital tickets and prepaid route passes. Operators manage companies, buses, routes and fares. Administrators approve companies and oversee the platform.

Stack: Python, Django, Django REST Framework (tracking/crowd APIs), server-rendered Django templates, CSS, vanilla JavaScript, PostgreSQL (SQLite for local development only), Barikoi Maps and Routing API.

## What is real and what needs outside setup

| Area | Status in this repository |
|---|---|
| Accounts, roles, approval, routes, stops, fares, search, QR boarding, tickets, ledger, passes, complaints, notifications, reports | Implemented and covered by automated tests |
| Bus locations | **Real only.** Stored from an authenticated driver's phone (browser geolocation) via `POST /tracking/api/location/`. There is no simulator. Without updates the UI shows "No location received yet". Barikoi draws the map; it does **not** provide the bus position. |
| ETA | Computed by the Barikoi Routing API from a *live* GPS fix. Needs `BARIKOI_API_KEY`; otherwise "ETA unavailable". |
| Barikoi Maps / Search / Routing | The browser map, place autocomplete, server-side route lookup, and ETA all use the Barikoi API key from `backend/.env`. |
| Wallet funding | Disabled until `PAYMENT_PROVIDER` is configured. SSLCommerz integration is written from its published session/validation API but **has not been run against the sandbox or live gateway**. It needs a merchant account (sandbox: https://developer.sslcommerz.com/registration/). Verify against SSLCommerz's current documentation before going live. bKash and others are not implemented; add a class in `payments/providers/`. |
| Notifications | In-app only: payment, ticket, route-pass purchase and expiry reminder, complaint response, company approval. Bus arrival and delay alerts are **not** implemented. No SMS, email or push. |
| Deployment | Not deployed or verified by the author. |

## Repository layout

```
backend/    Django project: config/, apps (models, views, APIs, admin, tests), manage.py,
            requirements.txt, Procfile, .env.example
frontend/   templates/  Django HTML templates (server-rendered)
            static/     css/app.css and vanilla JavaScript (js/*.js)
```
The frontend folder holds all HTML, CSS and JavaScript; the backend holds all Python. Django still renders the templates (they are loaded from `frontend/templates` via `FRONTEND_DIR` in `backend/config/settings.py`), so the backend must be run with the frontend folder beside it. This is a folder-level split, not two separately deployable apps. Run all commands below from `backend/`.

## Architecture

- `accounts` custom user (roles: passenger, operator, driver/conductor, admin), registration, profile.
- `operators` company registration/approval, operator dashboard, CRUD, drivers, QR, crowd entry.
- `transport` stops, routes, ordered route stops, fare rules, buses (unique Bus ID), crowd status, fare calculation and route search.
- `tracking` location ingestion, freshness rules, bus-state/ETA/crowd APIs, live-map and driver pages.
- `payments` wallet ledger, payment records, provider interface (`providers/`), callbacks.
- `tickets` QR boarding, ticket issuance, verification. `passes` prepaid route passes.
- `feedback` complaints. `reports` operator and admin reports. `core` notifications, audit log, rate limiting.
- (App split differs slightly from the suggested list: notifications and the audit log live in `core`, and reports have their own app.)
- The administrator panel is Django admin (customised): approve/reject/suspend companies, suspend/reactivate users, read-only payments/ledger/tickets, audited wallet adjustment (superusers), complaints. Plus an overview at `/reports/admin/`.

Key rules: fares are always computed on the server; the wallet has no stored balance (balance = sum of immutable ledger entries); tickets are issued in one database transaction with the debit or pass-token redemption; payments are credited only after server-side confirmation with the provider and are idempotent; the bus for a location update comes from the driver's assignment, never from client input.

Real-time updates use **polling** every 10 seconds (ETA every 30 s). This works on any host. WebSockets are not used.

## Local setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # backend/.env is loaded automatically; real environment variables still win
export DJANGO_DEBUG=1
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Open http://localhost:8000. Browser geolocation and camera scanning need HTTPS except on `localhost`.

Quick demo data: `python manage.py seed_demo` (add `--with-locations` for demo GPS fixes on the live map; they go stale after 60 s, rerun to refresh). It prints every login (password `Demo@12345`) and each bus's boarding code. Safe to run repeatedly.

Set up data: register a bus company at `/accounts/register/operator/`, approve it in `/admin/` (Bus companies → action "Approve"), then as the operator add stops, routes (stops in order and a fare rule, then publish), a driver account, and buses (assign the driver). Print the bus QR from the Buses page.

## Connecting a real GPS source

1. The operator creates a driver account and assigns it to a bus.
2. The driver logs in on the phone in the bus (HTTPS), opens **My bus**, taps **Start sharing**, and allows location access. A fix is sent about every 5 seconds while sharing is on.
3. Updates are validated: authenticated driver, assigned active bus of an approved company, coordinate ranges, timestamp within 2 minutes of server time, accuracy up to 1000 m, one update per 2 seconds per bus.
4. Freshness: live (≤ 60 s), delayed (≤ 15 min, shown faded and labelled out of date), otherwise unavailable and no coordinates are shown. Tune with `LOCATION_LIVE_SECONDS` / `LOCATION_STALE_SECONDS`.

**Hardware or a GPS provider:** create a dedicated driver-role user for each device and have the device or provider gateway call `POST /tracking/api/location/` with a session cookie and CSRF token, or add a token-authenticated endpoint in `tracking/views.py` that calls `tracking.services.record_location`. This repository ships only the browser path; a provider feed has not been implemented.

## Crowd information

Drivers/conductors tap a level on their page, or an operator sets it on the dashboard. Reports older than `CROWD_STALE_MINUTES` show "Crowd information unavailable".

## Barikoi setup

1. Create an account and API key at the [Barikoi developer portal](https://developer.barikoi.com/register).
2. Set `BARIKOI_API_KEY` in `backend/.env`. The same key is used by the browser map/autocomplete and server-side routing ETA.
3. Set `BARIKOI_MAP_STYLE` if you want a different Barikoi map style. The default is `https://map.barikoi.com/styles/osm-liberty/style.json`.
4. Restrict the key to your allowed web origins in the Barikoi dashboard and keep `backend/.env` private.

## Payments (SSLCommerz)

1. Get sandbox credentials. Set `PAYMENT_PROVIDER=sslcommerz`, `SSLCOMMERZ_STORE_ID`, `SSLCOMMERZ_STORE_PASSWORD`, `SSLCOMMERZ_SANDBOX=1`, and `SITE_BASE_URL` (public HTTPS, reachable by the gateway).
2. In the SSLCommerz merchant panel set the IPN URL to `https://<host>/payments/callback/ipn/`.
3. Flow: pending `Payment` → gateway checkout → callback → server calls the validation API with `val_id` and checks status, transaction id, amount and currency → wallet credited once (unique ledger reference). Browser-supplied status is never trusted.
4. Go live only after testing every path in the sandbox (success, failure, cancel, duplicate IPN). Switch `SSLCOMMERZ_SANDBOX=0`.

Administrative adjustments: Admin → Wallets → "Adjust balance" (superuser; note required; recorded in ledger and audit log).

## Tests

```bash
python manage.py test
```
Covers fares, search, wallet ledger and immutability, payment idempotency, forged callbacks, ticket/QR validation, duplicate checkout, pass redemption and the zero floor, tracking validation and freshness, ETA behaviour, ownership and role permissions, and page rendering. Concurrency guarantees (row locks) apply on PostgreSQL; SQLite does not support `select_for_update`.

Scheduled job (daily): `python manage.py notify_expiring_passes`.

## Deployment

Django is a persistent server app; it cannot run as a static site on Vercel or Netlify. Supported architecture:

- **Recommended:** run the whole app (templates, API, static files via WhiteNoise) on a host with a persistent Python process and PostgreSQL (Render, Railway, Fly.io, a VPS). A `Procfile` is included: gunicorn plus migrate/collectstatic on release.
- **Vercel/Netlify (optional):** can only front the Django site by proxying/rewriting to the Django host. Because pages are server-rendered by Django, nothing meaningful runs only on Vercel/Netlify. Cookies, CSRF and geolocation must work on the final HTTPS domain; set `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` accordingly.

Steps (example, any container/PaaS host):
1. Provision PostgreSQL; set all variables from `.env.example` (`DJANGO_DEBUG=0`).
2. `pip install -r requirements.txt && python manage.py migrate && python manage.py collectstatic --noinput`.
3. Start `gunicorn config.wsgi`. Terminate HTTPS at the host/proxy and forward `X-Forwarded-Proto`.
4. `python manage.py createsuperuser`. Run `python manage.py check --deploy`.
5. With multiple workers set `REDIS_URL`, otherwise rate limits are per process.
6. Schedule `notify_expiring_passes`.

Not yet addressed: location-history retention/cleanup, Bangla translation (UI is English with ৳ amounts), and a load test.
