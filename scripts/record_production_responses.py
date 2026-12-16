#!/usr/bin/env python3
"""
Record production server responses for validation testing.

Reads request bodies from a newline-delimited JSON file (requests.jsonl),
makes the same requests to the production server, and saves the paired
request-response data to a new file for later validation.

Usage:
    python scripts/record_production_responses.py \
        [--input FILE] \
        [--output FILE] \
        [--delay SECONDS]

The output file contains one JSON object per line with:
{
    "request": {...},
    "response": {...},
    "timestamp": "ISO8601"
}
"""

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

PRODUCTION_BASE_URL = "https://ampel-ztf.zeuthen.desy.de/api/catalogmatch/"
DEFAULT_DELAY = 0.2  # seconds between requests
K8S_PREFIX = "http://catalog-server.astro-catalogs.svc.cluster.local/api/catalogmatch/v1/"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("requests.jsonl"),
        help="Input file with recorded requests (newline-delimited JSON)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("production_responses.jsonl"),
        help="Output file for request-response pairs",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help="Delay between requests in seconds",
    )
    parser.add_argument(
        "--filter-catshtm",
        action="store_true",
        help="Only record responses for requests with catsHTM catalogs",
    )
    
    args = parser.parse_args()
    
    # Validate input
    if not args.input.exists():
        print(f"Error: Input file {args.input} not found", file=sys.stderr)
        sys.exit(1)
    
    # Load entries
    entries = []
    with args.input.open() as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    
    # Filter to catsHTM if requested
    if args.filter_catshtm:
        filtered = []
        for entry in entries:
            req = entry.get("request", entry)
            body = req.get("body", {})
            catalogs = body.get("catalogs", [])
            if any(c.get("use") == "catsHTM" for c in catalogs):
                filtered.append(entry)
        entries = filtered
        print(f"Filtered to {len(entries)} CATSHTM requests")
    
    # Process requests
    results = []
    with httpx.Client(timeout=30) as client:
        for i, entry in enumerate(entries):
            time.sleep(args.delay)
            
            req = entry.get("request", entry)
            method = req.get("method", "POST")
            url = req.get("url", "")
            body = req.get("body", {})
            
            # Map URL to production
            if url.startswith(K8S_PREFIX):
                path = url[len(K8S_PREFIX):]
            else:
                # Try to extract path
                if "api/catalogmatch/v1/" in url:
                    path = url.split("api/catalogmatch/v1/")[1]
                else:
                    from urllib.parse import urlparse
                    path = urlparse(url).path.lstrip("/")
            
            full_url = f"{PRODUCTION_BASE_URL}{path}"
            
            try:
                resp = client.request(method, full_url, json=body)
                try:
                    resp_body = resp.json()
                except Exception:
                    resp_body = resp.text
                
                results.append({
                    "request": req,
                    "response": {
                        "status": resp.status_code,
                        "headers": dict(resp.headers),
                        "body": resp_body,
                    },
                    "timestamp": entry.get("timestamp", ""),
                })
            except Exception as e:
                results.append({
                    "request": req,
                    "response": {"error": str(e)},
                    "timestamp": entry.get("timestamp", ""),
                })
            
            print(f"  Processed {i+1}/{len(entries)}", end="\r")
    
    # Write results
    with args.output.open("w") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    
    print(f"Saved {len(results)} responses to {args.output}")


if __name__ == "__main__":
    main()
