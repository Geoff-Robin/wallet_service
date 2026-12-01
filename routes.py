from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Header
from pydantic import BaseModel, ConfigDict, Field, model_validator

from storage import MAX_BALANCE, Wallet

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


def create_router(wallet: Wallet) -> APIRouter:
    router = APIRouter()

    @router.post("/accounts", status_code=201, response_model=AccountBalance)
    async def create_account(
        idempotency_key: Annotated[UUID | None, Header()] = None,
    ):
        return await wallet.create_account(str(idempotency_key) if idempotency_key else None)

    @router.get("/accounts/{account_id}/balance", response_model=AccountBalance)
    async def read_balance(account_id: UUID):
        return await wallet.read_balance(str(account_id))

    @router.post("/accounts/{account_id}/deposits", response_model=AccountBalance)
    async def deposit(
        account_id: UUID,
        body: DepositRequest,
        idempotency_key: Annotated[UUID | None, Header()] = None,
    ):
        return await wallet.deposit(
            str(account_id), body.amount_paise,
            str(idempotency_key) if idempotency_key else None,
        )

    @router.post("/transfers", response_model=TransferResult)
    async def transfer(body: TransferRequest, idempotency_key: Annotated[UUID, Header()]):
        return await wallet.transfer(
            str(body.source_account_id),
            str(body.destination_account_id),
            body.amount_paise,
            str(idempotency_key),
        )

    return router
