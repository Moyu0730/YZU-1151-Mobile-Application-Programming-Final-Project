import json

import httpx2
import pytest
from openai import APIConnectionError, APIStatusError

from core import errors
from core.errors import explain

REQUEST = httpx2.Request("POST", "https://example.test")


def wrapped(cause: Exception) -> Exception:
    error = Exception("<class 'Client'> service failed to complete the prompt")
    error.__cause__ = cause
    return error


@pytest.mark.parametrize(
    ("status", "message", "code", "expected"),
    [
        (400, "The image you provided requires 122880 patches", None, errors.IMAGE),
        (400, "Bad request", None, errors.REFUSED),
        (400, "The image was filtered", "content_filter", errors.FILTERED),
        (401, "Wrong key", None, errors.ACCOUNTS),
        (404, "No deployment", None, errors.ACCOUNTS),
        (429, "Too many requests", None, errors.BUSY),
        (503, "Unavailable", None, errors.DOWN),
    ],
)
def test_explains_the_ai_service(status: int, message: str, code: str | None, expected: str) -> None:
    response = httpx2.Response(status, request=REQUEST)
    assert explain(wrapped(APIStatusError(message, response=response, body={"code": code}))) == expected


def test_explains_the_other_problems() -> None:
    assert explain(wrapped(APIConnectionError(request=REQUEST))) == errors.OFFLINE
    assert explain(json.JSONDecodeError("Expecting value", "x", 0)) == errors.UNREADABLE
    assert explain(KeyError("figures")) == errors.UNREADABLE
    assert "Cats.docx" in explain(PermissionError(13, "Permission denied", "Cats.docx"))
    assert explain(ValueError("The image must be at most 10 MB")) == "The image must be at most 10 MB"
    assert explain(ZeroDivisionError("division by zero")) == errors.UNKNOWN
