from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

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


def transfer(client: TestClient, source: str, destination: str, amount: int, key: str | None = None):
    return client.post(
        "/transfers",
        headers={} if key == "" else {"Idempotency-Key": key or str(uuid4())},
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

        key = str(uuid4())
        response = transfer(client, source, destination, 1_001, key)

        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "insufficient_funds"
        assert_balance(client, source, 1_000)
        assert_balance(client, destination, 200)
        assert client.post(
            f"/accounts/{source}/deposits", json={"amount_paise": 1}
        ).status_code == 200
        assert transfer(client, source, destination, 1_001, key).status_code == 200
        assert_balance(client, source, 0)
        assert_balance(client, destination, 1_201)


def test_balances_survive_app_restart(tmp_path):
    database_path = tmp_path / "wallet.db"
    with TestClient(create_app(database_path)) as client:
        source = create_funded_account(client, 1_000)
        destination = create_funded_account(client, 200)
        key = str(uuid4())
        original = transfer(client, source, destination, 300, key)
        assert original.status_code == 200

    with TestClient(create_app(database_path)) as restarted:
        assert_balance(restarted, source, 700)
        assert_balance(restarted, destination, 500)
        replay = transfer(restarted, source, destination, 300, key)
        assert replay.status_code == original.status_code
        assert replay.json() == original.json()
        assert_balance(restarted, source, 700)


def test_transfer_requires_valid_key(tmp_path):
    with TestClient(create_app(tmp_path / "wallet.db")) as client:
        source = create_funded_account(client, 100)
        destination = create_funded_account(client, 1)
        for key in ("", "invalid"):
            assert transfer(client, source, destination, 10, key).status_code == 422
        assert_balance(client, source, 100)
        assert_balance(client, destination, 1)


def test_concurrent_transfer_retries_and_conflict(tmp_path):
    with TestClient(create_app(tmp_path / "wallet.db")) as client:
        source = create_funded_account(client, 100)
        destination = create_funded_account(client, 1)
        key = str(uuid4())
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(transfer, client, source, destination, 10, key)
            second = executor.submit(transfer, client, source, destination, 10, key)
            responses = first.result(), second.result()

        assert all(response.status_code == 200 for response in responses)
        assert responses[0].json() == responses[1].json()
        conflict = transfer(client, source, destination, 11, key)
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["code"] == "idempotency_key_conflict"
        assert_balance(client, source, 90)
        assert_balance(client, destination, 11)


def test_keyed_account_creation_and_deposit_replay(tmp_path):
    with TestClient(create_app(tmp_path / "wallet.db")) as client:
        create_headers = {"Idempotency-Key": str(uuid4())}
        original = client.post("/accounts", headers=create_headers)
        replay = client.post("/accounts", headers=create_headers)
        assert original.status_code == replay.status_code == 201
        assert original.json() == replay.json()
        account_id = original.json()["account_id"]
        path = f"/accounts/{account_id}/deposits"
        body = {"amount_paise": 50}
        conflict = client.post(path, headers=create_headers, json=body)
        assert conflict.status_code == 409
        deposit_headers = {"Idempotency-Key": str(uuid4())}
        original = client.post(path, headers=deposit_headers, json=body)
        assert original.status_code == 200
        assert client.post(path, json=body).status_code == 200
        replay = client.post(path, headers=deposit_headers, json=body)
        assert replay.status_code == 200
        assert replay.json() == original.json()
        assert_balance(client, account_id, 100)
