from __future__ import annotations

import os
from pathlib import Path

from atlas_copilot.ingest.loaders import load_markdown
from atlas_copilot.mcp_tools import AtlasMCPServer


def main() -> None:
    data_dir = Path(os.environ.get("ATLAS_DATA_DIR", "/data")).resolve()
    records = {}
    if data_dir.exists():
        markdown_paths = sorted(data_dir.glob("**/*.md"))
        if markdown_paths:
            for record in load_markdown(markdown_paths):
                records[record.record_id] = record

    token = os.environ.get("ATLAS_MCP_TOKEN") or None
    server = AtlasMCPServer(records, token=token)
    server.run("stdio")


if __name__ == "__main__":
    main()
