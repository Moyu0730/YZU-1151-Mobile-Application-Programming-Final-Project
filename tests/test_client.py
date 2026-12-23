import asyncio
import json

import httpx2
import pytest
from agent_framework import Content, Message

from core.client import Account, FailoverTransport, create_client, load_accounts

ACCOUNTS = [
    Account(1, "https://first.openai.azure.com", "key-1", "deployment-1"),
    Account(2, "https://second.openai.azure.com", "key-2", "deployment-2"),
    Account(3, "https://third.openai.azure.com", "key-3", "deployment-3"),
]


class FakeAzure(httpx2.AsyncBaseTransport):
    """Answers 429 for used-up hosts, 404 for hosts without the deployment and 200 for the rest."""

    def __init__(self, used_up: set[str], undeployed: frozenset[str] = frozenset()) -> None:
        self.used_up, self.undeployed = used_up, undeployed
        self.requests: list[httpx2.Request] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if request.url.host in self.used_up:
            return httpx2.Response(429, json={"error": {"code": "insufficient_quota", "message": "used up"}})
        if request.url.host in self.undeployed:
            return httpx2.Response(404, json={"error": {"code": "DeploymentNotFound", "message": "no deployment"}})
        model = json.loads(request.content)["model"] if request.content else ""
        return httpx2.Response(
            200,
            json={
                "id": "resp_1",
                "object": "response",
                "created_at": 0,
                "model": model,
                "status": "completed",
                "output": [],
            },
        )


def send(transport: FailoverTransport, model: str = "deployment-1") -> httpx2.Response:
    async def run() -> httpx2.Response:
        async with httpx2.AsyncClient(transport=transport) as http:
            return await http.post(
                "https://first.openai.azure.com/openai/v1/responses",
                headers={"Authorization": "Bearer key-1"},
                json={"model": model, "input": "hello"},
            )

    return asyncio.run(run())


def test_uses_first_account_when_it_has_quota() -> None:
    azure = FakeAzure(used_up=set())
    response = send(FailoverTransport(ACCOUNTS, azure))
    assert response.status_code == 200
    assert [r.url.host for r in azure.requests] == ["first.openai.azure.com"]


def test_moves_to_next_account_on_429_with_its_key_and_deployment() -> None:
    azure = FakeAzure(used_up={"first.openai.azure.com"})
    response = send(FailoverTransport(ACCOUNTS, azure))
    assert response.status_code == 200
    retried = azure.requests[-1]
    assert retried.url == httpx2.URL("https://second.openai.azure.com/openai/v1/responses")
    assert retried.headers["authorization"] == "Bearer key-2"
    assert json.loads(retried.content)["model"] == "deployment-2"


def test_keeps_using_the_account_that_worked() -> None:
    azure = FakeAzure(used_up={"first.openai.azure.com"})
    transport = FailoverTransport(ACCOUNTS, azure)
    send(transport)
    azure.requests.clear()
    send(transport)
    assert [r.url.host for r in azure.requests] == ["second.openai.azure.com"]


def test_returns_429_when_every_account_is_used_up() -> None:
    azure = FakeAzure(used_up={a.endpoint.removeprefix("https://") for a in ACCOUNTS})
    response = send(FailoverTransport(ACCOUNTS, azure))
    assert response.status_code == 429
    assert len(azure.requests) == len(ACCOUNTS)


def test_skips_an_account_without_the_deployment() -> None:
    azure = FakeAzure(used_up={"first.openai.azure.com"}, undeployed=frozenset({"second.openai.azure.com"}))
    response = send(FailoverTransport(ACCOUNTS, azure))
    assert response.status_code == 200
    assert [r.url.host for r in azure.requests] == [
        "first.openai.azure.com",
        "second.openai.azure.com",
        "third.openai.azure.com",
    ]


def test_does_not_switch_on_a_bad_request() -> None:
    hosts: list[str] = []

    class BadRequest(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            hosts.append(request.url.host)
            return httpx2.Response(400, json={"error": {"message": "bad input"}})

    response = send(FailoverTransport(ACCOUNTS, BadRequest()))
    assert response.status_code == 400
    assert hosts == ["first.openai.azure.com"]


def test_load_accounts_orders_by_number_and_skips_empty_keys() -> None:
    env = {
        "AZURE_OPENAI_ENDPOINT_10": "https://ten.openai.azure.com/",
        "AZURE_OPENAI_API_KEY_10": "key-10",
        "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME_10": "deployment-10",
        "AZURE_OPENAI_ENDPOINT_2": "https://two.openai.azure.com/openai/v1",
        "AZURE_OPENAI_API_KEY_2": "key-2",
        "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME_2": "deployment-2",
        "AZURE_OPENAI_ENDPOINT_3": "",
        "AZURE_OPENAI_API_KEY_3": "",
        "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME_3": "",
    }
    accounts = load_accounts(env)
    assert [a.number for a in accounts] == [2, 10]
    assert accounts[0].endpoint == "https://two.openai.azure.com"
    assert accounts[1].endpoint == "https://ten.openai.azure.com"


def test_load_accounts_rejects_a_key_without_endpoint() -> None:
    with pytest.raises(ValueError, match="Account 1"):
        load_accounts({"AZURE_OPENAI_API_KEY_1": "key-1"})


def test_load_accounts_rejects_an_empty_env() -> None:
    with pytest.raises(ValueError, match="No Azure OpenAI account"):
        load_accounts({})


def test_create_client_uses_the_first_account() -> None:
    env = {
        "AZURE_OPENAI_ENDPOINT_1": "https://first.openai.azure.com",
        "AZURE_OPENAI_API_KEY_1": "key-1",
        "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME_1": "deployment-1",
    }
    chat_client = create_client(env)
    assert chat_client.model == "deployment-1"
    assert str(chat_client.client.base_url) == "https://first.openai.azure.com/openai/v1/"


def test_agent_framework_request_fails_over_end_to_end() -> None:
    env = {
        "AZURE_OPENAI_ENDPOINT_1": "https://first.openai.azure.com",
        "AZURE_OPENAI_API_KEY_1": "key-1",
        "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME_1": "deployment-1",
        "AZURE_OPENAI_ENDPOINT_2": "https://second.openai.azure.com",
        "AZURE_OPENAI_API_KEY_2": "key-2",
        "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME_2": "deployment-2",
    }
    azure = FakeAzure(used_up={"first.openai.azure.com"})
    chat_client = create_client(env, transport=azure)

    async def ask() -> None:
        await chat_client.get_response([Message(role="user", contents=[Content.from_text("hello")])])

    asyncio.run(ask())
    assert [r.url.host for r in azure.requests] == ["first.openai.azure.com", "second.openai.azure.com"]
    assert azure.requests[-1].url.path == "/openai/v1/responses"
    assert json.loads(azure.requests[-1].content)["model"] == "deployment-2"
