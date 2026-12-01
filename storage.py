import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TypedDict
from uuid import uuid4

from sqlalchemy import CheckConstraint, Column, Integer, MetaData, Table, Text, select, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

MAX_BALANCE = 2**63 - 1

metadata = MetaData()
accounts = Table(
    "accounts",
    metadata,
    Column("id", Text, primary_key=True),
    Column("balance_paise", Integer, nullable=False, server_default=text("0")),
    CheckConstraint(
        "typeof(balance_paise) = 'integer' AND balance_paise >= 0",
        name="valid_balance_paise",
    ),
)


class AccountBalance(TypedDict):
    account_id: str
    balance_paise: int


class TransferBalances(TypedDict):
    source: AccountBalance
    destination: AccountBalance


class WalletError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class Wallet:
    def __init__(self, database_path: str | Path) -> None:
        self.engine = create_async_engine(
            URL.create("sqlite+aiosqlite", database=str(database_path)),
            connect_args={"timeout": 5},
        )

    async def initialize(self) -> None:
        async with self._connection(write=True) as connection:
            await connection.run_sync(metadata.create_all)

    async def close(self) -> None:
        await self.engine.dispose()

    @asynccontextmanager
    async def _connection(self, *, write: bool = False) -> AsyncIterator[AsyncConnection]:
        try:
            async with self.engine.connect() as connection:
                if write:
                    # Reserve the write lock before reading any balances.
                    await connection.exec_driver_sql("BEGIN IMMEDIATE")
                yield connection
                if write:
                    await connection.commit()
        except OperationalError as exc:
            # SQLite's extended error codes retain the primary code in the low byte.
            primary_code = getattr(exc.orig, "sqlite_errorcode", 0) & 0xFF
            if primary_code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise WalletError(503, "storage_busy", "The database is busy.") from exc
            raise

    async def create_account(self) -> AccountBalance:
        account_id = str(uuid4())
        async with self._connection(write=True) as connection:
            await connection.execute(accounts.insert().values(id=account_id))
        return {"account_id": account_id, "balance_paise": 0}

    async def read_balance(self, account_id: str) -> AccountBalance:
        async with self._connection() as connection:
            balance = await self._balance(connection, account_id)
        return {"account_id": account_id, "balance_paise": balance}

    async def deposit(self, account_id: str, amount: int) -> AccountBalance:
        async with self._connection(write=True) as connection:
            balance = await self._balance(connection, account_id)
            new_balance = self._credit(balance, amount)
            await self._set_balance(connection, account_id, new_balance)
        return {"account_id": account_id, "balance_paise": new_balance}

    async def transfer(
        self, source_id: str, destination_id: str, amount: int
    ) -> TransferBalances:
        async with self._connection(write=True) as connection:
            source_balance = await self._balance(connection, source_id)
            destination_balance = await self._balance(connection, destination_id)
            if source_balance < amount:
                raise WalletError(
                    409, "insufficient_funds", "The source balance is too low."
                )

            new_source = source_balance - amount
            new_destination = self._credit(destination_balance, amount)
            await self._set_balance(connection, source_id, new_source)
            await self._set_balance(connection, destination_id, new_destination)

        return {
            "source": {"account_id": source_id, "balance_paise": new_source},
            "destination": {
                "account_id": destination_id,
                "balance_paise": new_destination,
            },
        }

    @staticmethod
    async def _balance(connection: AsyncConnection, account_id: str) -> int:
        balance = await connection.scalar(
            select(accounts.c.balance_paise).where(accounts.c.id == account_id)
        )
        if balance is None:
            raise WalletError(404, "account_not_found", f"Account {account_id} was not found.")
        return balance

    @staticmethod
    async def _set_balance(
        connection: AsyncConnection, account_id: str, balance: int
    ) -> None:
        await connection.execute(
            accounts.update().where(accounts.c.id == account_id).values(balance_paise=balance)
        )

    @staticmethod
    def _credit(balance: int, amount: int) -> int:
        new_balance = balance + amount
        if new_balance > MAX_BALANCE:
            raise WalletError(
                409, "balance_limit_exceeded", "The resulting balance exceeds the limit."
            )
        return new_balance
