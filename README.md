# Detox Tech BD Billing

Invoicing, quotation and order-billing for an online PC peripherals retailer in Dhaka.
Django 5, PostgreSQL (SQLite for local use), HTMX, Alpine.js, Tailwind CSS (compiled), WeasyPrint.

## Features

- Roles: Admin, Accountant, Staff.
- Clients: retail and corporate, BIN and TIN, delivery zone, credit limit, per-client ledger.
- Catalog: SKU, brand, category, warranty period, default VAT, stock tracking with a movement ledger.
- Quotations and invoices: auto-numbering (`DTB-2026-0001`, `QTN-2026-0001`), one-click quotation to invoice,
  live line-item builder, VAT per invoice, AIT, discount, Pathao courier charge and consignment ID, COD flag,
  serial number and warranty note per line, duplicate, cancel with stock return.
- Payments: cash/COD, bKash, Nagad, Rocket, bank, card. TrxID is required for non-cash methods and unique per method.
- A4 PDF in English, Bangla or both, with a QR code that opens a public verification page.
- Email with PDF attachment, plus a cron-friendly overdue reminder command.
- Reports: sales, VAT summary, aging receivables, with CSV and XLSX export. Dashboard with KPIs and a 12-month chart.
- Audit log with field-level changes, sign-in and export events.

## Local setup

Requirements: Python 3.12, Node 18 or newer. PDF output also needs the WeasyPrint system libraries (see Troubleshooting).

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env                 # DEBUG=True is fine locally
npm install
npm run build                        # copies htmx, alpine, chart.js to static/vendor and builds static/css/app.css

python manage.py migrate          # migrations are included; run makemigrations only after you change models
python manage.py seed_detox_data
python manage.py seed_detox_invoices
python manage.py test
python manage.py runserver
```

Initial migrations for all apps are included in this archive. If you later change models, run
`python manage.py makemigrations accounts core clients catalog invoices payments reports` and commit the result.
The Docker image refuses to start without the `migrations/` folders.

Open http://localhost:8000. The seed command prints the demo sign-ins (`admin`, `accounts`, `staff`) and a demo password.
Change those passwords, or skip them with `--skip-users` and run `python manage.py createsuperuser` instead.

During development run `npm run dev` in a second terminal so Tailwind rebuilds on every change.

## First things to configure

Sign in as Admin and open Company settings:

1. Business profile, logo and brand colour.
2. BIN and TIN. VAT invoices should carry the seller BIN.
3. bKash, Nagad, Rocket and bank details. The PDF payment block prints exactly what you enter here.
4. Courier charges (defaults: inside Dhaka 60/80, outside Dhaka 120/150) and payment terms.
5. Warranty terms, RMA hours and signatory.

The seed data uses illustrative prices, `example.com` emails and `SEED-` consignment IDs. Replace it with real data before use.

## Roles

| Role | Can do |
|---|---|
| Admin | Everything, including users, company settings, audit log, deleting clients and products |
| Accountant | Payments, reports, stock ledger, catalog editing, client ledger, cancel and convert documents |
| Staff | Clients, quotations, invoices (create, issue, PDF, email), stock adjustments, courier tracking |

## Configuration (`.env`)

| Variable | Purpose |
|---|---|
| `DEBUG` | `True` only for local work. Must be `False` in production |
| `SECRET_KEY` | Required when `DEBUG=False` |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | Your domain, and `https://your-domain` for the latter |
| `SITE_URL` | Public base URL. It is encoded in each invoice QR code, so set it to the real domain |
| `DATABASE_URL` | `sqlite:///db.sqlite3` or `postgres://user:pass@host:5432/db` |
| `REDIS_URL` | Optional cache. Empty uses local memory |
| `HTTPS_ENABLED`, `SECURE_SSL_REDIRECT`, `HSTS_SECONDS` | Turn on when served over HTTPS behind a proxy |
| `EMAIL_*`, `DEFAULT_FROM_EMAIL` | SMTP. The default backend prints emails to the console |
| `OVERDUE_REMINDER_DAYS` | Reminder stages in days after the due date, default `1,7,14` |

## Docker deployment

1. Make sure the `migrations/` folders are committed (they are included in this archive).
2. Create `.env` from `.env.example` and set at least:

   ```ini
   DEBUG=False
   SECRET_KEY=<long random string>
   POSTGRES_PASSWORD=<letters and digits only>
   ALLOWED_HOSTS=billing.example.com
   CSRF_TRUSTED_ORIGINS=https://billing.example.com
   SITE_URL=https://billing.example.com
   HTTPS_ENABLED=True
   EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
   EMAIL_HOST=...
   DJANGO_SUPERUSER_USERNAME=admin
   DJANGO_SUPERUSER_PASSWORD=<strong password>
   DJANGO_SUPERUSER_EMAIL=you@example.com
   ```

   Keep the database password free of `@`, `:` and `/`, because it is placed inside a URL.
3. Build and start:

   ```bash
   docker compose up -d --build
   docker compose logs -f web
   ```

   The container applies migrations on start and creates the superuser if the variables are set.
   Remove the superuser password from `.env` afterwards.
4. Optional demo data: `docker compose exec web python manage.py seed_detox_data --force`.

Services: `web` (Gunicorn with WhiteNoise), `db` (PostgreSQL 16), `redis` (cache) and `reminders`
(runs `send_overdue_reminders` daily at `REMINDER_HOUR`, default 10:00 Asia/Dhaka).

### HTTPS

Put a reverse proxy in front of port 8000. With Caddy, for example:

```
billing.example.com {
    reverse_proxy localhost:8000
}
```

The proxy must send `X-Forwarded-Proto`. Caddy and nginx's usual configs do.

### Overdue reminders without the `reminders` container

Use host cron instead and remove that service:

```
0 10 * * * cd /srv/detox-billing && docker compose exec -T web python manage.py send_overdue_reminders >> /var/log/detox-reminders.log 2>&1
```

Test safely first: `python manage.py send_overdue_reminders --dry-run`.

### Backups

```bash
docker compose exec -T db pg_dump -U detox detox_billing | gzip > backup-$(date +%F).sql.gz
docker run --rm -v detox-billing_media:/media -v "$PWD":/out alpine tar czf /out/media-$(date +%F).tgz -C /media .
```

### Updating

```bash
git pull
docker compose up -d --build
```

If you changed models, generate and commit the new migration first.

## Useful commands

| Command | Purpose |
|---|---|
| `seed_detox_data` | Demo users, clients and catalog |
| `seed_detox_invoices` | Demo quotations, invoices and payments |
| `send_overdue_reminders [--dry-run --today YYYY-MM-DD --limit N --no-pdf]` | Email overdue reminders |
| `python manage.py test` | Run the test suite |

## How the numbers work

- Discount is spread across lines in proportion to line value, then VAT is charged on each line's discounted value.
- The courier charge is outside the VAT base.
- AIT is calculated on the VAT-exclusive taxable amount and deducted. The grand total is the net amount the client pays.
- Totals, balances, ledgers and aging all derive from the stored grand total and the recorded payments.
- Issued invoices are locked. To correct one, cancel it (only possible with no payments) and duplicate it.

## Project layout

```
config/      settings, urls, date and number formats
accounts/    custom user, roles, permissions
core/        company settings, audit log, template tags, shared form and view mixins
clients/     clients and the ledger
catalog/     products and stock movements
invoices/    quotations and invoices, services.py (math and state), PDF and email helpers
payments/    payments and their services
reports/     dashboard, reports, exports, overdue reminders
templates/   HTML, PDF and email templates
static/src/  Tailwind input
docker/      entrypoint and reminder scheduler
```

## Troubleshooting

- **PDF button shows "PDF generation is unavailable".** WeasyPrint needs Pango. Debian or Ubuntu:
  `sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-noto-core fonts-beng`.
  macOS: `brew install pango`. On Windows, install the GTK runtime described in the WeasyPrint documentation,
  or develop inside Docker.
- **Bangla text or the ৳ sign shows as boxes in the PDF.** No Bengali font is installed. Install `fonts-noto-core`
  or Hind Siliguri on the host. The Docker image already includes Noto Sans Bengali.
- **Pages look unstyled.** Run `npm run build`. `static/css/app.css` and `static/vendor/` are not committed.
- **`ValueError: Missing staticfiles manifest entry` in production.** Run `collectstatic`. The Docker build does it for you.
- **Emails only appear in the console.** Set `EMAIL_BACKEND` to the SMTP backend in `.env`.
- **Container exits with "Missing migrations".** Generate and commit them, then rebuild.

## Limits to be aware of

- The VAT summary is a working report for preparing your return. It does not reproduce NBR Mushak form layouts.
  The PDF is titled Invoice, not a Mushak challan. Check the required format and rates with your VAT consultant.
- Aging is always as of today and excludes client opening balances. The client ledger includes them.
- White text on the default emerald `#059669` has about 3.8:1 contrast. Choose `#047857` or darker for WCAG AA.
