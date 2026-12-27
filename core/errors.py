"""Say in plain words why a run failed and what the user can do about it."""

import json

from openai import APIConnectionError, APIStatusError

# The error window sets the first line as its title and the last one as "What to do"; lines between them say more.
ACCOUNTS = (
    "The AI accounts do not work\n"
    "None of the accounts in the .env file was accepted: a key, an endpoint or a deployment name is wrong.\n"
    "Correct the .env file, restart app_web.py, then generate the paper again."
)
BUSY = (
    "The AI accounts have reached their limit\n"
    "Every account in the .env file has made too many requests, or its quota is used up.\n"
    "Wait a few minutes, then generate the paper again. If it still fails, the quota is used up."
)
FILTERED = (
    "The AI service refused the content\n"
    "Its content filter stopped the topic or one of the images.\n"
    "Try another topic or other images."
)
IMAGE = (
    "An image could not be used\n"
    "The AI service refused it, usually because it is too large or damaged.\n"
    "Remove the image or save it in a smaller size, then generate the paper again."
)
REFUSED = "The AI service did not accept the request\nGenerate the paper again, or try another topic."
DOWN = (
    "The AI service is not working at the moment\n"
    "The problem is on its side, not on this computer.\n"
    "Wait a few minutes, then generate the paper again."
)
OFFLINE = "The AI service cannot be reached\nCheck the internet connection, then generate the paper again."
UNREADABLE = (
    "The AI gave an unusable answer\n"
    "It came in a form this program cannot read, which happens now and then.\n"
    "Generate the paper again."
)
LOCKED = (
    "A file cannot be written\n"
    "{file} is probably open in another program.\n"
    "Close it in Word or the PDF viewer, then generate the paper again."
)
UNKNOWN = (
    "The paper was stopped by an unexpected problem\n"
    "Generate the paper again. If it keeps happening, the details below say what to look into."
)


def _explain_status(error: APIStatusError) -> str:
    if error.code == "content_filter":
        return FILTERED
    if error.status_code in (401, 403, 404):
        return ACCOUNTS
    if error.status_code == 429:
        return BUSY
    if error.status_code >= 500:
        return DOWN
    return IMAGE if "image" in str(error).lower() else REFUSED


def explain(error: BaseException) -> str:
    """The problem and the way out, for the error window of the page."""
    cause: BaseException | None = error
    while cause is not None:  # the agent framework wraps the error of the AI service
        if isinstance(cause, APIStatusError):
            return _explain_status(cause)
        if isinstance(cause, APIConnectionError):  # a timeout is one too
            return OFFLINE
        cause = cause.__cause__
    if isinstance(error, json.JSONDecodeError | KeyError | TypeError):
        return UNREADABLE
    if isinstance(error, PermissionError):
        return LOCKED.format(file=error.filename)
    if type(error) in (ValueError, RuntimeError, FileNotFoundError) and str(error):
        return str(error)  # raised by this project, in plain words
    return UNKNOWN
