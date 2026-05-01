#!/usr/bin/env python3
"""
One-time bootstrap: create a Pinecone integrated-embedding index
for the 3-layer memory system.

Reads PINECONE_API_KEY from env or prompts.
Creates index with multilingual-e5-large (1024 dim, cosine), serverless aws/us-east-1.

Usage:
  PINECONE_API_KEY=pcsk_... python3 setup_index.py --name my-3katman
  python3 setup_index.py --name my-3katman    # will prompt for key
"""

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True, help="Pinecone index name (e.g. my-3katman)")
    p.add_argument("--region", default="us-east-1")
    p.add_argument("--cloud", default="aws", choices=["aws", "gcp", "azure"])
    p.add_argument("--config-out", default=str(Path.home() / ".claude/memory/pinecone_config_3katman.json"))
    args = p.parse_args()

    api_key = os.environ.get("PINECONE_API_KEY") or getpass.getpass("Pinecone API key (pcsk_...): ").strip()
    if not api_key.startswith("pcsk_"):
        sys.exit("ERROR: API key must start with 'pcsk_'")

    payload = {
        "name": args.name,
        "cloud": args.cloud,
        "region": args.region,
        "deletion_protection": "disabled",
        "tags": {"purpose": "3-layer-memory"},
        "embed": {"model": "multilingual-e5-large", "field_map": {"text": "text"}},
    }
    req = urllib.request.Request(
        "https://api.pinecone.io/indexes/create-for-model",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Api-Key": api_key, "Content-Type": "application/json", "X-Pinecone-API-Version": "2025-04"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code}: {e.read().decode('utf-8', errors='replace')}")

    host = "https://" + result["host"] if not result["host"].startswith("http") else result["host"]
    cfg = {
        "api_key": api_key,
        "host": host,
        "index": args.name,
        "embedding_model": "multilingual-e5-large",
        "namespaces": ["wrapup", "knowledge", "strategy"],
    }
    out = Path(args.config_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cfg, indent=2) + "\n")
    out.chmod(0o600)

    print(f"✓ Index created: {args.name}")
    print(f"✓ Config saved:  {out} (chmod 600)")
    print(f"  Host: {host}")
    print(f"\nTry: python3 memory.py stats")


if __name__ == "__main__":
    main()
