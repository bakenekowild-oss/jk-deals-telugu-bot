#!/usr/bin/env python3
"""Instagram Reels post - Graph API resumable upload.

Secrets env nunchi matrame: IG_USER_ID, IG_ACCESS_TOKEN
(GitHub Secrets lo pettali, code lo eppudu rayakudadhu).
"""
import os
import time

import requests

GRAPH = "https://graph.facebook.com/v21.0"


def post_reel(video_path, caption):
    ig_id = os.environ["IG_USER_ID"]
    token = os.environ["IG_ACCESS_TOKEN"]
    size = os.path.getsize(video_path)

    # 1) Resumable container create
    r = requests.post(f"{GRAPH}/{ig_id}/media", data={
        "media_type": "REELS",
        "upload_type": "resumable",
        "caption": caption,
        "access_token": token,
    }, timeout=60)
    r.raise_for_status()
    data = r.json()
    container_id, upload_uri = data["id"], data["uri"]

    # 2) Video binary upload
    with open(video_path, "rb") as f:
        r = requests.post(upload_uri, data=f, headers={
            "Authorization": f"OAuth {token}",
            "offset": "0",
            "file_size": str(size),
            "Content-Type": "application/octet-stream",
        }, timeout=600)
    r.raise_for_status()

    # 3) Processing ayye varaku wait (max 5 min)
    for _ in range(30):
        r = requests.get(f"{GRAPH}/{container_id}", params={
            "fields": "status_code,status", "access_token": token}, timeout=60)
        r.raise_for_status()
        status = r.json().get("status_code")
        if status == "FINISHED":
            break
        if status == "ERROR":
            raise RuntimeError(f"IG processing error: {r.json()}")
        time.sleep(10)
    else:
        raise TimeoutError("IG video processing 5 min lo avvaledhu")

    # 4) Publish
    r = requests.post(f"{GRAPH}/{ig_id}/media_publish", data={
        "creation_id": container_id, "access_token": token}, timeout=60)
    r.raise_for_status()
    return r.json()["id"]
