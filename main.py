import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Self
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from storage import MAX_BALANCE, Wallet, WalletError

AmountPaise = Annotated[int, Field(strict=True, gt=0, le=MAX_BALANCE)]


class DepositRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_paise: AmountPaise


class TransferRequest(DepositRequest):
    source_account_id: UUID
    destination_account_id: UUID

    @model_validator(mode="after")
    def validate_distinct_accounts(self) -> Self:
        if self.source_account_id == self.destination_account_id:
            raise ValueError("Source and destination accounts must differ")
        return self


class AccountBalance(BaseModel):
    account_id: UUID
    balance_paise: int


class TransferResult(BaseModel):
    source: AccountBalance
    destination: AccountBalance


def create_app(database_path: str | Path | None = None) -> FastAPI:
    if database_path is None:
        database_path = os.getenv("WALLET_DB_PATH", "wallet.db")
    wallet = Wallet(database_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            await wallet.initialize()
            yield
        finally:
            await wallet.close()

    app = FastAPI(title="Wallet API", lifespan=lifespan)

    @app.exception_handler(WalletError)
    async def wallet_error(request: Request, error: WalletError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": {"code": error.code, "message": error.message}},
        )

    @app.post("/accounts", status_code=201, response_model=AccountBalance)
    async def create_account():
        return await wallet.create_account()

    @app.get("/accounts/{account_id}/balance", response_model=AccountBalance)
    async def read_balance(account_id: UUID):
        return await wallet.read_balance(str(account_id))

    @app.post("/accounts/{account_id}/deposits", response_model=AccountBalance)
    async def deposit(account_id: UUID, body: DepositRequest):
        return await wallet.deposit(str(account_id), body.amount_paise)

    @app.post("/transfers", response_model=TransferResult)
    async def transfer(body: TransferRequest):
        return await wallet.transfer(
            str(body.source_account_id),
            str(body.destination_account_id),
            body.amount_paise,
        )

    return app


app = create_app()
