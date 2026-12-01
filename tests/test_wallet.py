from fastapi.testclient import TestClient

from main import create_app


def create_funded_account(client: TestClient, amount: int) -> str:
    account = client.post("/accounts")
    assert account.status_code == 201
    account_id = account.json()["account_id"]
    assert account.json()["balance_paise"] == 0

    deposit = client.post(
        f"/accounts/{account_id}/deposits", json={"amount_paise": amount}
    )
    assert deposit.status_code == 200
    assert deposit.json() == {"account_id": account_id, "balance_paise": amount}
    return account_id


def transfer(client: TestClient, source: str, destination: str, amount: int):
    return client.post(
        "/transfers",
        json={
            "source_account_id": source,
            "destination_account_id": destination,
            "amount_paise": amount,
        },
    )


def assert_balance(client: TestClient, account_id: str, expected: int) -> None:
    response = client.get(f"/accounts/{account_id}/balance")
    assert response.status_code == 200
    assert response.json() == {"account_id": account_id, "balance_paise": expected}


def test_transfer_updates_both_balances(tmp_path):
    with TestClient(create_app(tmp_path / "wallet.db")) as client:
        source = create_funded_account(client, 1_000)
        destination = create_funded_account(client, 200)

        response = transfer(client, source, destination, 300)

        assert response.status_code == 200
        assert response.json() == {
            "source": {"account_id": source, "balance_paise": 700},
            "destination": {"account_id": destination, "balance_paise": 500},
        }
        assert_balance(client, source, 700)
        assert_balance(client, destination, 500)


def test_transfer_refused_leaves_both_balances_unchanged(tmp_path):
    with TestClient(create_app(tmp_path / "wallet.db")) as client:
        source = create_funded_account(client, 1_000)
        destination = create_funded_account(client, 200)

        response = transfer(client, source, destination, 1_001)

        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "insufficient_funds"
        assert_balance(client, source, 1_000)
        assert_balance(client, destination, 200)


def test_balances_survive_app_restart(tmp_path):
    database_path = tmp_path / "wallet.db"
    with TestClient(create_app(database_path)) as client:
        source = create_funded_account(client, 1_000)
        destination = create_funded_account(client, 200)
        assert transfer(client, source, destination, 300).status_code == 200

    with TestClient(create_app(database_path)) as restarted:
        assert_balance(restarted, source, 700)
        assert_balance(restarted, destination, 500)
