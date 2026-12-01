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
| `409` | `idempotency_key_conflict` | The key was used with a different operation or inputs |
| `503` | `storage_busy` | SQLite remained busy or locked after the configured timeout |

Business errors also include `detail.message`. A transfer commits its debit and credit together. A refused transfer leaves both balances unchanged.

## Idempotency

Send a UUID in the `Idempotency-Key` header for every transfer. The header is optional for account creation and deposits. Missing transfer keys and malformed keys return `422`.

Generate a fresh key for each intended write and reuse it on retries. For example, send `Idempotency-Key: 2ef163cd-df19-4b10-9859-3d089ebe73a1` with a transfer. A matching retry returns the original result, including its balance snapshot. Use the balance endpoint to read the current balance.

Keys are shared across write endpoints and retained for the lifetime of the SQLite database. The service records successful writes only. For example, you can retry an insufficient-funds transfer with the same key after funding the source account.

## What I’d change

I’d add a transaction history so clients can reconcile deposits and transfers against their balances.
