"""Shared chat client that fails over across the numbered Azure OpenAI accounts in .env.

Each account is AZURE_OPENAI_ENDPOINT_<n>, AZURE_OPENAI_API_KEY_<n> and
AZURE_OPENAI_CHAT_DEPLOYMENT_NAME_<n>; lower numbers are tried first. Failover happens in the
HTTP transport, so MAF (tool calls, streaming, web search) never sees which account answered.
"""

import json
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import httpx2
from agent_framework.openai import OpenAIChatClient
from dotenv import load_dotenv
from openai import AsyncOpenAI, DefaultAsyncHttpxClient

API_PATH = "/openai/v1/"
# The account cannot answer: wrong key (401), no access (403), deployment missing (404), quota used up (429).
SWITCH_ACCOUNT = frozenset({401, 403, 404, 429})
_KEY_NAME = re.compile(r"^AZURE_OPENAI_API_KEY_(\d+)$")


@dataclass(frozen=True)
class Account:
    number: int
    endpoint: str  # resource root, without /openai/v1
    api_key: str
    deployment: str


def load_accounts(env: Mapping[str, str]) -> list[Account]:
    """Read the numbered accounts in priority order, skipping accounts with an empty key."""
    numbers = sorted(int(match.group(1)) for name in env if (match := _KEY_NAME.match(name)))
    accounts = []
    for number in numbers:
        api_key = env[f"AZURE_OPENAI_API_KEY_{number}"].strip()
        if not api_key:
            continue
        endpoint = env.get(f"AZURE_OPENAI_ENDPOINT_{number}", "").strip().rstrip("/").removesuffix("/openai/v1")
        deployment = env.get(f"AZURE_OPENAI_CHAT_DEPLOYMENT_NAME_{number}", "").strip()
        if not endpoint or not deployment:
            raise ValueError(f"Account {number} in .env has a key but no endpoint or deployment name")
        accounts.append(Account(number, endpoint, api_key, deployment))
    if not accounts:
        raise ValueError("No Azure OpenAI account in .env: set AZURE_OPENAI_API_KEY_1 and its endpoint and deployment")
    return accounts


def _retarget(request: httpx2.Request, body: bytes, account: Account) -> httpx2.Request:
    """Copy a request so it is sent with another account's endpoint, key and deployment."""
    target = httpx2.URL(account.endpoint)
    url = request.url.copy_with(scheme=target.scheme, host=target.host, port=target.port)
    headers = httpx2.Headers(request.headers)
    headers["authorization"] = f"Bearer {account.api_key}"
    for name in ("host", "content-length"):  # recomputed by httpx2 for the new URL and body
        headers.pop(name, None)
    if body and headers.get("content-type", "").startswith("application/json"):
        payload = json.loads(body)
        if isinstance(payload, dict) and "model" in payload:
            payload["model"] = account.deployment
            body = json.dumps(payload).encode()
    return httpx2.Request(request.method, url, headers=headers, content=body, extensions=request.extensions)


class FailoverTransport(httpx2.AsyncBaseTransport):
    """Sends each request with the current account and moves to the next one when it cannot answer.

    The account that last answered stays current, so later requests skip accounts that cannot.
    """

    def __init__(self, accounts: Sequence[Account], transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._accounts = list(accounts)
        self._current = 0
        self._transport = transport or httpx2.AsyncHTTPTransport()

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        body = await request.aread()
        start = self._current
        for offset in range(len(self._accounts)):
            index = (start + offset) % len(self._accounts)
            response = await self._transport.handle_async_request(_retarget(request, body, self._accounts[index]))
            is_last = offset == len(self._accounts) - 1
            if response.status_code not in SWITCH_ACCOUNT or is_last:
                if response.status_code not in SWITCH_ACCOUNT:
                    self._current = index
                return response  # the last failure goes back to the SDK, which raises its error
            await response.aclose()
        raise AssertionError("unreachable: load_accounts never returns an empty list")

    async def aclose(self) -> None:
        await self._transport.aclose()


def create_client(env: Mapping[str, str], transport: httpx2.AsyncBaseTransport | None = None) -> OpenAIChatClient:
    """Build the chat client; `transport` replaces the real network (tests only)."""
    accounts = load_accounts(env)
    first = accounts[0]
    # Foundry needs the OpenAI-compatible /openai/v1/ path, otherwise it returns 404.
    async_client = AsyncOpenAI(
        base_url=first.endpoint + API_PATH,
        api_key=first.api_key,
        http_client=DefaultAsyncHttpxClient(transport=FailoverTransport(accounts, transport)),
    )
    return OpenAIChatClient(model=first.deployment, async_client=async_client)


load_dotenv()
client = create_client(os.environ)
