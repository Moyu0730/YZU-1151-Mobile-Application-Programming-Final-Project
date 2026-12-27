"""Say in plain words why a run failed and what the user can do about it."""

import json

from openai import APIConnectionError, APIStatusError

ACCOUNTS = (
    "None of the AI accounts in the .env file could be used: a key, an endpoint or a deployment name is wrong. "
    "Correct them, restart app_web.py and generate the paper again."
)
BUSY = (
    "All AI accounts have reached their limit for now. "
    "Wait a few minutes and generate the paper again; if it still fails, the quota of the accounts is used up."
)
FILTERED = "The AI service refused the content of the topic or of an image. Try another topic or other images."
IMAGE = (
    "The AI service could not use one of the images, usually because it is too large or damaged. "
    "Remove it or save it in a smaller size, then generate the paper again."
)
REFUSED = "The AI service did not accept the request. Generate the paper again, or try another topic."
DOWN = "The AI service has a problem of its own at the moment. Wait a few minutes and generate the paper again."
OFFLINE = "The AI service could not be reached. Check the internet connection and generate the paper again."
UNREADABLE = (
    "The AI gave an answer in a form the program cannot read. This happens now and then: generate the paper again."
)
LOCKED = (
    "A file is in use or cannot be written: {file}. Close it in Word or the PDF viewer and generate the paper again."
)
UNKNOWN = (
    "An unexpected problem stopped the paper. Generate it again; "
    "if it keeps happening, the Log and the window of app_web.py show the details."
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
