#!/usr/bin/env python3
"""Upload a site map made by define_site_map.py to a video session on the Core API.

Usage (needs httpx, so run it from ml-workers):
  cd ml-workers && uv run python ../eval/tools/upload_site_map.py ../data/site-maps/hover \\
    --api http://localhost:8000 --event evt_demo1 --session drone1

Signs in with SUPERVISOR_EMAIL and SUPERVISOR_PASSWORD from the environment, or uses SPOTTER_TOKEN if set.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("directory", type=Path, help="Folder with site_map.jpg and site_map.json")
    parser.add_argument("--api", required=True, help="Core API base URL")
    parser.add_argument("--event", required=True)
    parser.add_argument("--session", required=True, help="Video session id")
    args = parser.parse_args()

    spec = json.loads((args.directory / "site_map.json").read_text())
    image = (args.directory / "site_map.jpg").read_bytes()

    with httpx.Client(base_url=args.api, timeout=30) as api:
        token = os.environ.get("SPOTTER_TOKEN")
        if not token:
            email, password = os.environ.get("SUPERVISOR_EMAIL"), os.environ.get("SUPERVISOR_PASSWORD")
            if not (email and password):
                sys.exit("Set SPOTTER_TOKEN, or SUPERVISOR_EMAIL and SUPERVISOR_PASSWORD")
            login = api.post("/v1/auth/login", json={"email": email, "password": password})
            login.raise_for_status()
            token = login.json()["access_token"]

        form = {"boundary": json.dumps(spec["boundary"]), "meta": json.dumps(spec["meta"])}
        if "alignment" in spec:
            form["alignment"] = json.dumps(spec["alignment"])
        r = api.put(
            f"/v1/events/{args.event}/video-sessions/{args.session}/site-map",
            headers={"Authorization": f"Bearer {token}"},
            data=form,
            files={"image": ("site_map.jpg", image, "image/jpeg")},
        )
        if r.is_error:
            sys.exit(f"Upload failed ({r.status_code}): {r.text}")
    print(f"Uploaded site map for {args.event}/{args.session} ({len(spec['boundary'])} vertices)")


if __name__ == "__main__":
    main()
