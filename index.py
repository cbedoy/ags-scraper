import os

from ags_scraper.mcp_server import build_app

app = build_app(os.environ["MCP_SECRET"])
