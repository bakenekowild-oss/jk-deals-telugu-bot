# JK Deals Telugu — YouTube-only deals Shorts patch (2026-12-20)

Prepared only. **Nothing pushed, posted, or uploaded.** Original
`~/workspace/telegram-shopping-channel` untouched. This folder is a copy
(excluding `build/`/`__pycache__/`; `state.json` copied unchanged) with the
patch applied, plus `PATCH.diff` (verified: applies cleanly to the original
copy and reproduces this folder exactly, excluding these notes).

Plan it implements (user, 2026-12-20): deals via GitHub automation;
YouTube = deals Shorts only; Instagram = normal 3D Reels (deals video must
NOT require IG secrets); after Dec 24 also 3D on YouTube (separate pipeline,
not this patch). Check-before-action: never post unchecked/out-of-stock;
real product pictures only (unchanged); `#ad` stays (unchanged); zero Muse
quota — GitHub Actions only.

## Files changed (5 files, +384 / −44)

| File | Change |
|---|---|
| `video/main.py` | `PLATFORM` env (default `youtube`; also `instagram`, `both`, comma list; bad value → exit 2, posts nothing). `real_posters(platform)` requires only the selected platform's secrets and imports only that poster. `process_deal`: `ig_fn`/`yt_fn=None` = platform not selected, skipped; selected platform(s) posted = deal done (`used` + daily count; completing an old record without a new upload doesn't burn today's cap). Both `None` in real mode = rejected. Backward compatible: calling with both fns still posts both. New fresh stock/price gate (below), injectable via `verify_fn`; dry-run skips gate and posting. `--platform` CLI flag added; `bot.py` unchanged (env flows through `video-deals`). |
| `.github/workflows/scheduled-post.yml` | Video step only: runs when `YT_REFRESH_TOKEN` present (IG no longer required), `PLATFORM: "youtube"` env, IG secrets removed from step env, step renamed "Per-product deals Short, YouTube only (if YT secrets set)". **Cron lines NOT changed** (see warning below). |
| `tests/test_video.py` | +9 tests: platform parsing/default/bad value, YouTube-only posters need no IG secrets (both still requires them), YouTube-only post counts done + IG never called, no-platform rejected, dry-run skips gate, gate pass (InStock, same price and within 10%), gate reject out-of-stock, gate reject price mismatch, gate reject unverifiable (no `destination_url`, fetch fail, no JSON-LD, no availability). Existing both-platform test updated to mock the gate. |
| `README.md` | Per-product section rewritten: YouTube-only default, IG = normal 3D Reels, gate behaviour + honest Amazon limit, YT-only secrets. |
| `.env.example` | `PLATFORM=youtube` added; IG vars marked instagram/both only. |

## Fresh stock/price gate (real mode, before video build/upload)

Fetches `destination_url` (urllib, 15s timeout, browser UA, 2 MB cap),
parses JSON-LD `Product` offers. Upload only if an offer is exactly
`InStock` **and** its price is within 10% of the deal price. Otherwise
reject/skip, never upload: missing/non-https `destination_url`, fetch
failure, no JSON-LD Product offers, availability missing or not `InStock`,
no price on the InStock offer, or price differing >10%. Gate crash also
rejects. There is deliberately **no off switch** for the gate.

## ⚠️ Applying to the live repo — read first

- **Workflow cron warning:** the local `scheduled-post.yml` this patch was
  built on is OLDER than the live repo. Live has the +25-min backup cron
  (commit `5282286`) and 32/57-min crons; this copy has only
  `30 3,6,9,12,15 * * *`. **Do NOT overwrite the live workflow file with
  this copy** — apply only the video-step change onto the live file,
  preserving live cron lines exactly. `PATCH.diff`'s workflow hunk touches
  only the video step, but check it against live before applying.
- **Do NOT copy `state.json`** from this folder (it is the old empty local
  state; live state has the real queue/posted deals).
- Do not commit `PATCH.diff` / `PATCH-NOTES.md` into the repo.
- Suggested apply: in a fresh clone of live repo, `git apply` the
  `video/main.py`, `tests/test_video.py`, `README.md`, `.env.example`
  hunks (or copy those 4 files after diffing against live), hand-apply the
  workflow video-step hunk, run `python3 -m unittest discover -s tests`,
  then commit/push only on the user's go-ahead.

## Remaining user step: YouTube token setup

Deals Shorts stay skipped (honestly, in the workflow log) until GitHub
Secrets `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` are set for
the JK Deals Telugu YouTube channel account — confirm the channel name on
screen during OAuth so the token is not for NJK Worldz / JkEditalz.
Secrets go in GitHub Secrets / secure card only, never chat. No IG secrets
needed for deals anymore.

## Honest limits

- **Amazon pages without JSON-LD Product offers will be skipped** — the
  gate cannot verify them, and unchecked posting is against the
  check-before-action rule. Same for bot-blocked pages (403/captcha),
  JS-only pages, and deals with no `destination_url`. Expect some deals
  to produce a Telegram post but no Short; the workflow log shows why.
- The gate trusts the page's own JSON-LD; stale/wrong structured data can
  pass or fail a deal incorrectly. It is a fresh check, not a guarantee.
- 10% price tolerance means a small price move still posts with the deal
  price in the video (caption already says prices change, check before
  buying). Tighten `PRICE_TOLERANCE` in `video/main.py` if unwanted.
- Not live-tested: no real upload, no real page fetch, workflow not run on
  GitHub. Tests mock posters and the gate/fetch. First live run should be
  watched and the Short checked before trusting the schedule.
- Rollback to old behaviour: `PLATFORM=both` + IG secrets restores
  Reel+Short posting — except the stock gate, which stays (by design).

## Test results

- Baseline (unmodified copy): 80 tests, OK.
- Patched copy: **89 tests, OK** (`python3 -m unittest discover -s tests`),
  0 failures. Video tests alone: 15, OK.
- CLI smoke: `python3 -m video.main --dry-run` → platform youtube, empty
  queue, exit 0; `PLATFORM=telegram` → error, exit 2, nothing posted.
- Workflow YAML parses; cron line byte-identical to the local original.
