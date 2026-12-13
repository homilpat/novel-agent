"""Vercel entry point: the same web API, served as one Python function. The screen is served from design/dist."""
from novel_mcp.web import create_app

app = create_app()
