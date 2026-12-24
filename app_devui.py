"""Open DevUI at http://localhost:8080 with the main agent and every built workflow."""

from agent_framework import devui

from core.main_agent import agent, load_tools, start_buzzword_server

if __name__ == "__main__":
    start_buzzword_server()
    # Bound to 127.0.0.1 only, so no token is needed; DevUI's auto-generated one is never shown.
    devui.serve(
        entities=[agent, *load_tools("workflows", "WORKFLOWS")],
        host="127.0.0.1",
        port=8080,
        auto_open=True,
        auth_enabled=False,
    )
