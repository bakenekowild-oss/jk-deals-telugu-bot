#!/usr/bin/env python3
"""YouTube Shorts upload - Data API v3 resumable upload.

Secrets env nunchi matrame: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
(GitHub Secrets lo pettali, code lo eppudu rayakudadhu).
"""
import os

import requests


def _access_token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }, timeout=60)
    r.raise_for_status()
    return r.json()["access_token"]


def post_short(video_path, title, description):
    token = _access_token()
    size = os.path.getsize(video_path)
    meta = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": ["JKDealsTelugu", "TeluguDeals", "Shorts", "LootDeal"],
            "categoryId": "22",
        },
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    # 1) Resumable session start
    r = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos"
        "?uploadType=resumable&part=snippet,status",
        json=meta,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(size),
        }, timeout=60)
    r.raise_for_status()
    session_uri = r.headers["Location"]

    # 2) Video upload
    with open(video_path, "rb") as f:
        r = requests.put(session_uri, data=f, headers={
            "Content-Type": "video/mp4", "Content-Length": str(size),
        }, timeout=900)
    r.raise_for_status()
    return r.json()["id"]
