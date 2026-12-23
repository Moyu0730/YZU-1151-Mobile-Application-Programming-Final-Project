import os

# core.client builds the shared client at import time; give it a dummy account so tests never need a real .env.
os.environ.setdefault("AZURE_OPENAI_ENDPOINT_1", "https://test-account.openai.azure.com")
os.environ.setdefault("AZURE_OPENAI_API_KEY_1", "test-key")
os.environ.setdefault("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME_1", "test-deployment")
