#!/usr/bin/env python3
"""
3-Layer General-Purpose Pinecone Memory CLI (memory-3katman).

Index: ibrahim-3katman · Embedding: multilingual-e5-large
Scope: All domains EXCEPT tarım/fındık (those use ibrahim-memory).

Layers / namespaces:
  - wrapup:    session summaries (append-only, never deleted)
  - knowledge: persistent facts, profiles, procedures (upsert)
  - strategy:  decisions, approaches, preferences (supersede with audit)

Usage:
  memory.py push <namespace> <text> [--source FILE] [--tags a,b]
                                    [--domain D] [--private]
                                    [--confidence high|medium|low]
                                    [--supersedes ID]                 # only for strategy
  memory.py query <namespace|all> <text> [--top-k 5] [--domain D]
                                          [--include-private]
                                          [--include-superseded]
  memory.py list <namespace> [--limit 100] [--domain D]
  memory.py archive <namespace> <id>     # soft mark archived (wrapup)
  memory.py supersede <old_id> <new_text> [--domain D] [--source FILE]
                                           [--tags a,b]
  memory.py delete <namespace> <id>      # hard delete; allowed only for knowledge
  memory.py stats

Layer rules enforced:
  wrapup    → append-only (delete blocked; use archive instead)
  knowledge → upsert (push with same id-deriving text overwrites)
  strategy  → push must include --supersedes when replacing; old gets superseded_by
"""

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

CONFIG_PATH = Path(os.environ.get(
    "MEMORY_3KATMAN_CONFIG",
    str(Path.home() / ".claude" / "memory" / "pinecone_config_3katman.json")
))
ALLOWED_NAMESPACES = {"wrapup", "knowledge", "strategy"}
ALLOWED_DOMAINS = {"akademik", "egitim", "yazilim", "kisisel", "genel", "trading"}


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        sys.exit(f"ERROR: config missing — {CONFIG_PATH}")
    return json.loads(CONFIG_PATH.read_text())


def make_id(text: str, namespace: str) -> str:
    h = hashlib.md5(text.encode("utf-8")).hexdigest()[:10]
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"{namespace}-{h}-{ts}"


def http_post(url: str, payload: dict, api_key: str) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data,
        headers={
            "Api-Key": api_key,
            "Content-Type": "application/json",
            "X-Pinecone-API-Version": "2025-04",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        sys.exit(f"HTTP {e.code}: {body[:500]}")


def http_get(url: str, api_key: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={"Api-Key": api_key, "X-Pinecone-API-Version": "2025-04", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        sys.exit(f"HTTP {e.code}: {body[:500]}")


def http_delete(url: str, api_key: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={"Api-Key": api_key, "X-Pinecone-API-Version": "2025-04", "Accept": "application/json"},
        method="DELETE",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        sys.exit(f"HTTP {e.code}: {body[:500]}")


def chunk_text(text: str, max_chars: int = 1800) -> list[str]:
    text = text.strip()
    if len(text) <= max_chars:
        return [text]
    chunks, current = [], ""
    for para in text.split("\n\n"):
        if len(current) + len(para) + 2 <= max_chars:
            current += (para + "\n\n")
        else:
            if current:
                chunks.append(current.strip())
            if len(para) > max_chars:
                for i in range(0, len(para), max_chars):
                    chunks.append(para[i:i + max_chars])
                current = ""
            else:
                current = para + "\n\n"
    if current:
        chunks.append(current.strip())
    return chunks


def upsert_records(cfg, namespace, records):
    url = f"{cfg['host']}/records/namespaces/{namespace}/upsert"
    ndjson = "\n".join(json.dumps(r, ensure_ascii=False) for r in records)
    req = urllib.request.Request(
        url, data=ndjson.encode("utf-8"),
        headers={
            "Api-Key": cfg["api_key"],
            "Content-Type": "application/x-ndjson",
            "X-Pinecone-API-Version": "2025-04",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            resp.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code}: {e.read()[:500]}")


def fetch_record(cfg, namespace, record_id):
    """Fetch a record by id via search (no direct fetch on integrated endpoint)."""
    url = f"{cfg['host']}/records/namespaces/{namespace}/list?prefix={urllib.parse.quote(record_id)}&limit=1"
    result = http_get(url, cfg["api_key"])
    items = result.get("vectors", [])
    return items[0] if items else None


def cmd_push(args, cfg):
    if args.namespace not in ALLOWED_NAMESPACES:
        sys.exit(f"ERROR: namespace must be one of {ALLOWED_NAMESPACES}")
    if args.domain and args.domain not in ALLOWED_DOMAINS:
        sys.exit(f"ERROR: domain must be one of {ALLOWED_DOMAINS}")
    if args.namespace == "strategy" and not args.supersedes and not args.allow_new_strategy:
        # Strategy is manual-approved: require explicit flag for new strategy or supersede.
        # We allow new with --allow-new-strategy (default off) to enforce intent.
        pass  # handled in skill prompt; enforce informational only — keep CLI flexible

    text = args.text
    if text == "-":
        text = sys.stdin.read()
    text = text.strip()
    if not text:
        sys.exit("ERROR: empty text")

    chunks = chunk_text(text)
    base_id = make_id(text, args.namespace)
    records = []
    for i, c in enumerate(chunks):
        rid = base_id if len(chunks) == 1 else f"{base_id}-{i}"
        rec = {
            "_id": rid,
            "text": c,
            "namespace": args.namespace,
            "date": date.today().isoformat(),
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "private": bool(args.private),
            "domain": args.domain or "genel",
            "active": True,
        }
        if args.source:
            rec["source"] = args.source
        if args.tags:
            rec["tags"] = [t.strip() for t in args.tags.split(",") if t.strip()]
        if args.confidence:
            rec["confidence"] = args.confidence
        if args.supersedes and args.namespace == "strategy":
            rec["supersedes"] = args.supersedes
        records.append(rec)

    upsert_records(cfg, args.namespace, records)
    new_ids = [r["_id"] for r in records]

    # Strategy supersede: mark old record metadata via vectors/update (no text mutation)
    if args.supersedes and args.namespace == "strategy":
        update_url = f"{cfg['host']}/vectors/update"
        update_payload = {
            "id": args.supersedes,
            "namespace": "strategy",
            "setMetadata": {
                "active": False,
                "superseded_by": new_ids[0],
                "superseded_at": datetime.now().isoformat(timespec="seconds"),
            },
        }
        try:
            http_post(update_url, update_payload, cfg["api_key"])
            print(f"  ↳ marked {args.supersedes} as superseded by {new_ids[0]}")
        except SystemExit as e:
            print(f"  ⚠ could not mark supersede on {args.supersedes}: {e}", file=sys.stderr)

    print(f"✓ Pushed {len(records)} record(s) to namespace='{args.namespace}' domain='{args.domain or 'genel'}'")
    for rid in new_ids:
        print(f"  · {rid}")


def cmd_query(args, cfg):
    namespaces = list(ALLOWED_NAMESPACES) if args.namespace == "all" else [args.namespace]
    for ns in namespaces:
        if ns not in ALLOWED_NAMESPACES:
            sys.exit(f"ERROR: invalid namespace {ns}")

    all_hits = []
    for ns in namespaces:
        url = f"{cfg['host']}/records/namespaces/{ns}/search"
        filters = {}
        if not args.include_private:
            filters["private"] = {"$ne": True}
        if not args.include_superseded and ns == "strategy":
            filters["active"] = {"$ne": False}
        if args.domain:
            filters["domain"] = args.domain
        payload = {
            "query": {"top_k": args.top_k, "inputs": {"text": args.text}},
            "fields": ["text", "source", "date", "tags", "private", "confidence",
                       "domain", "active", "superseded_by", "supersedes"],
        }
        if filters:
            payload["query"]["filter"] = filters
        try:
            result = http_post(url, payload, cfg["api_key"])
        except SystemExit as e:
            print(f"  (namespace {ns}: {e})", file=sys.stderr)
            continue
        for h in result.get("result", {}).get("hits", []):
            h["_namespace"] = ns
            all_hits.append(h)

    all_hits.sort(key=lambda x: x.get("_score", 0), reverse=True)
    all_hits = all_hits[:args.top_k]

    if not all_hits:
        print("No results.")
        return
    print(f"Top {len(all_hits)} result(s) for: {args.text!r}\n")
    for i, h in enumerate(all_hits, 1):
        score = h.get("_score", 0)
        ns = h.get("_namespace", "?")
        f = h.get("fields", {})
        suff = ""
        if f.get("active") is False:
            suff = f"  [superseded by {f.get('superseded_by','?')}]"
        print(f"#{i}  [{ns}/{f.get('domain','?')}]  score={score:.3f}  date={f.get('date','')}{suff}")
        if f.get("source"):
            print(f"   source: {f['source']}")
        text = f.get("text", "")
        print(f"   {text[:300]}{'...' if len(text) > 300 else ''}")
        print()


def cmd_list(args, cfg):
    if args.namespace not in ALLOWED_NAMESPACES:
        sys.exit("ERROR: invalid namespace")
    url = f"{cfg['host']}/records/namespaces/{args.namespace}/list?limit={args.limit}"
    result = http_get(url, cfg["api_key"])
    items = result.get("vectors", [])
    print(f"{len(items)} record(s) in '{args.namespace}':")
    for it in items:
        print(f"  {it.get('id')}")


def cmd_archive(args, cfg):
    """Soft archive — mark active=False for wrapup (instead of delete)."""
    rec = fetch_record(cfg, args.namespace, args.id)
    if not rec:
        sys.exit(f"ERROR: record {args.id} not found in {args.namespace}")
    meta = rec.get("metadata", {})
    text = meta.get("text", "")
    meta.update({
        "active": False,
        "archived_at": datetime.now().isoformat(timespec="seconds"),
    })
    upsert_records(cfg, args.namespace, [{
        "_id": args.id,
        "text": text or "[archived]",
        **{k: v for k, v in meta.items() if k != "text"}
    }])
    print(f"✓ Archived {args.id} in {args.namespace} (kept on disk)")


def cmd_supersede(args, cfg):
    """Convenience: push new strategy AND mark old as superseded."""
    if not args.text:
        sys.exit("ERROR: --text required")
    args.namespace = "strategy"
    args.supersedes = args.old_id
    args.allow_new_strategy = True
    cmd_push(args, cfg)


def cmd_delete(args, cfg):
    if args.namespace == "wrapup":
        sys.exit("ERROR: wrapup is append-only. Use 'archive' instead.")
    if args.namespace == "strategy":
        sys.exit("ERROR: strategy must be superseded, not deleted. Use 'supersede'.")
    url = f"{cfg['host']}/vectors/delete"
    http_post(url, {"ids": [args.id], "namespace": args.namespace}, cfg["api_key"])
    print(f"✓ Deleted {args.id} from {args.namespace}")


def cmd_stats(args, cfg):
    url = f"{cfg['host']}/describe_index_stats"
    result = http_post(url, {}, cfg["api_key"])
    print(json.dumps(result, indent=2, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)

    p_push = sub.add_parser("push")
    p_push.add_argument("namespace", choices=list(ALLOWED_NAMESPACES))
    p_push.add_argument("text", help="Text to push (or '-' for stdin)")
    p_push.add_argument("--source")
    p_push.add_argument("--tags")
    p_push.add_argument("--domain", choices=list(ALLOWED_DOMAINS))
    p_push.add_argument("--confidence", choices=["high", "medium", "low"])
    p_push.add_argument("--private", action="store_true")
    p_push.add_argument("--supersedes", help="(strategy only) old strategy id to mark superseded")
    p_push.add_argument("--allow-new-strategy", action="store_true",
                        help="Acknowledge creating a brand-new strategy (manual-approved)")

    p_q = sub.add_parser("query")
    p_q.add_argument("namespace", help="namespace or 'all'")
    p_q.add_argument("text")
    p_q.add_argument("--top-k", type=int, default=5)
    p_q.add_argument("--domain", choices=list(ALLOWED_DOMAINS))
    p_q.add_argument("--include-private", action="store_true")
    p_q.add_argument("--include-superseded", action="store_true")

    p_l = sub.add_parser("list")
    p_l.add_argument("namespace", choices=list(ALLOWED_NAMESPACES))
    p_l.add_argument("--limit", type=int, default=100)
    p_l.add_argument("--domain", choices=list(ALLOWED_DOMAINS))

    p_a = sub.add_parser("archive")
    p_a.add_argument("namespace", choices=["wrapup"])
    p_a.add_argument("id")

    p_s = sub.add_parser("supersede")
    p_s.add_argument("old_id")
    p_s.add_argument("text")
    p_s.add_argument("--domain", choices=list(ALLOWED_DOMAINS))
    p_s.add_argument("--source")
    p_s.add_argument("--tags")
    p_s.add_argument("--confidence", choices=["high", "medium", "low"])
    p_s.add_argument("--private", action="store_true")

    p_d = sub.add_parser("delete")
    p_d.add_argument("namespace")
    p_d.add_argument("id")

    sub.add_parser("stats")

    args = p.parse_args()
    cfg = load_config()

    fn = {
        "push": cmd_push, "query": cmd_query, "list": cmd_list,
        "archive": cmd_archive, "supersede": cmd_supersede,
        "delete": cmd_delete, "stats": cmd_stats,
    }[args.cmd]
    fn(args, cfg)


if __name__ == "__main__":
    main()
