# AI Expense Agent — Multi-user edition

A Flask personal finance app with account registration/login, per-user expense records, income, category auto-classification, monthly dashboard and charts, category budgets and threshold alerts, CSV import/export, and an AI Help chat. The AI chat uses OpenAI when `OPENAI_API_KEY` is configured; otherwise it provides a small built-in data-aware assistant.

## Included features
- User registration and login with password hashing; session-based login/logout
- User-isolated expenses, income and budgets
- Dashboard with monthly totals, transaction count, all-time total, recorded income/net, category chart and insights
- Add/delete expenses, optional category auto-classification, payment method and date
- CSV export and CSV import (Date, Description, Category, Method/Payment Method, Amount)
- Category budgets with 80% and reached/exceeded budget alerts
- Record income
- AI Help: questions based on the current user's current-month data; API-backed chat when configured
- Responsive UI and deployment configuration for Render
- PostgreSQL via `DATABASE_URL`; SQLite fallback for local development

## Run locally
1. Python 3.10+ recommended.
2. `python -m venv .venv`
3. Windows: `.venv\\Scripts\\activate` | macOS/Linux: `source .venv/bin/activate`
4. `pip install -r requirements.txt`
5. Set `SECRET_KEY` to a strong random value (recommended).
6. Optional: set `OPENAI_API_KEY` for full AI responses.
7. `python app.py` and open http://127.0.0.1:5000

## Render deployment
1. Push the project to GitHub.
2. Create a PostgreSQL database in Render and copy its Internal Database URL.
3. Create a Web Service from the repo. Build: `pip install -r requirements.txt`; start: `gunicorn app:app`.
4. Set `DATABASE_URL` to the PostgreSQL Internal Database URL, `SECRET_KEY` to a strong secret, and (optionally) `OPENAI_API_KEY`.
5. Deploy and register an account.

## CSV format
Recommended headers: `Date,Description,Category,Method,Amount`. Category and Method are optional; blank category is auto-classified. Import supports `Payment Method` as an alternate method column.

## Notes
- This is a demonstration app, not a regulated financial product. It is not audited for production security, and the AI output is not professional financial advice.
- Configure HTTPS, a strong secret, database backups, rate limiting, CSRF protection, and additional security review before production use.
- The AI endpoint sends the current authenticated user's month summary and transaction details to the configured AI provider. Configure and review provider privacy terms before use.
