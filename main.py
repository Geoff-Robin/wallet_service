import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from routes import create_router
from storage import Wallet, WalletError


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

    app.include_router(create_router(wallet))
    return app


app = create_app()
