# Wallet service

A FastAPI service for creating accounts, depositing whole paise, transferring funds, and reading balances. Accounts start at zero.

## Run

From the repository root, start the server with `uv run uvicorn main:app`. Open [API docs](http://127.0.0.1:8000/docs) to try the endpoints.

Run the tests with `uv run pytest`.

The service stores balances in `wallet.db` in the working directory. Set `WALLET_DB_PATH` to use a different SQLite file. Reopening the same file after a restart preserves account IDs and balances. To load local settings from a `.env` file, start the app with `uv run --env-file .env uvicorn main:app`.

## API

An account balance contains `account_id` (UUID) and `balance_paise` (integer).

| Method and path | JSON body | Success response |
| --- | --- | --- |
| `POST /accounts` | None | `201` with the new account balance |
| `GET /accounts/{account_id}/balance` | None | `200` with the current account balance |
| `POST /accounts/{account_id}/deposits` | `amount_paise` | `200` with the updated account balance |
| `POST /transfers` | `source_account_id`, `destination_account_id`, `amount_paise` | `200` with updated account balances in `source` and `destination` |

Amounts must be JSON integers between 1 and 9,223,372,036,854,775,807 inclusive. Malformed input, unknown fields in deposit or transfer bodies, and transfers to the same account return `422`.

| Status | `detail.code` | Meaning |
| --- | --- | --- |
| `404` | `account_not_found` | A referenced account does not exist |
| `409` | `insufficient_funds` | The source balance is too low |
| `409` | `balance_limit_exceeded` | The credit would exceed the maximum integer balance |
| `503` | `storage_busy` | SQLite remained busy or locked after the configured timeout |

Business errors also include `detail.message`. A transfer commits its debit and credit together. A refused transfer leaves both balances unchanged.

## What I’d change

I’d add persistent idempotency keys so a client can safely retry a deposit or transfer after losing the response. Currently, repeating a successful request applies the operation again.
