# Kirana WhatsApp Inventory Bot

Kirana shops get orders like *"2 kg atta, 1 amul butter 100g, maggi 4 packet"* in Hindi, English or Hinglish, and track stock from memory.
This bot turns a WhatsApp message into an itemised bill, deducts stock once the customer confirms, and warns the owner before items run out.

```
WhatsApp ──► /webhook (FastAPI) ──► parser (LLM, extract only) ──► matcher (RapidFuzz) ──► bill + Confirm
                                                                                              │
                                     owner dashboard ◄── Postgres (stock_movements audit) ◄───┘
```

## Status

| Week | Goal | State |
|---|---|---|
| 1 | Webhook + echo bot | ✅ code done. Needs a Meta app and ngrok to try on a real phone |
| 2 | Schema, migrations, seed catalogue, message dedupe | ✅ done (SQLite locally). Swap in a real shop's product list |
| 3 | LLM extraction + 50-order test set | ⏳ |
| 4 | Matching, units, bill with buttons | ⏳ |
| 5 | State machine, stock deduction, low-stock alert | ⏳ |
| 6 | Owner dashboard (React) | ⏳ |
| 7 | Deploy, rate limit, Sentry | ⏳ (webhook signature check already in place) |
| 8 | Pilot + metrics | ⏳ |

## Setup (Windows / PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy .env.example .env        # then fill in the values
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m app.seed
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

Run the tests with `.\.venv\Scripts\python -m pytest`.

Without WhatsApp credentials the bot runs in **dry-run** mode. It logs the reply it would send instead of calling Meta.

## Connecting WhatsApp (Week 1 demo)

1. Go to [developers.facebook.com](https://developers.facebook.com), create an app (type *Business*), and add the **WhatsApp** product.
2. Under *WhatsApp → API Setup*, copy the **temporary access token** and **Phone number ID** into `.env`. Add your own phone as a test recipient.
3. Run `ngrok http 8000` and copy the `https://…ngrok…` URL.
4. Under *WhatsApp → Configuration → Webhook*, set the callback URL to `https://<ngrok-url>/webhook` and the verify token to the same value as `WHATSAPP_VERIFY_TOKEN`. Then subscribe to the **messages** field.
5. Message the test number from your phone. The bot replies "You said: …".
6. Optional: put the App secret (*App settings → Basic*) in `WHATSAPP_APP_SECRET`. The webhook then rejects requests that don't carry Meta's signature.

The temporary token expires after about 24 hours. For anything longer, create a System User token.

## Design rules

- **Money in paise** (integers), never floats.
- **Stock is never edited directly.** Every change is a `stock_movements` row, including opening stock.
- **The LLM only extracts items.** Matching, pricing and stock logic are plain Python with tests.
- **Webhook retries are harmless.** `messages.wa_message_id` is unique, so a message delivered twice is processed only once.
- The webhook always returns 200 quickly and sends replies in a background task, so Meta doesn't retry.

## Layout

```
backend/
  app/
    main.py       webhook endpoints (GET verify, POST receive)
    whatsapp.py   Cloud API client, payload parsing, signature check
    messages.py   message log + dedupe
    models.py     the six tables
    seed.py       50 sample products with Hinglish/Devanagari aliases
    config.py     settings from .env
  alembic/        migrations
  tests/
```

## Notes

- `products.aliases` is a JSON column, so the same schema runs on SQLite and Postgres. If you later want `pg_trgm` matching, it can become `text[]`.
- `messages` has an extra `wa_phone` column that isn't in the plan, so conversations can be read per customer.
- The seed prices and stock are placeholders. Replace them with a real shop's list.
