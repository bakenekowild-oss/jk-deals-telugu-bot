# JK Deals v10 — fix all at once (27 Dec 2026)

Upload these full files (paths preserved):
- `bot.py` -> repo root (base = current main, identical md5 before edit)
- `deal_verify.py` -> repo root (same)
- `tests/test_v10_drop_and_currency.py` -> tests/
- `.github/workflows/scheduled-post.yml` -> .github/workflows/ (full replacement below in package)

Edit `video/main.py` in GitHub web editor with the two exact replacements
below (do NOT upload an old local copy — repo copy has newer exact-price gate).

## Root causes found
1. Dropped Havells fridge (#25, 06:00 slot, run #90 06:28 IST): destination
   havells.com page has `$` 468x (jQuery JS), ₹ 15x, INR 11x, Add to Cart.
   `parse_destination` treated bare `$` as USD before checking ₹, so recheck
   returned `unverified`, post-due silently removed the deal, no record,
   no reserve swap, queue empty.
2. YouTube Short not coming: recent posted deals 22/23/24 are offer-only
   (no exact price) so video gate correctly rejects; worse, `run()` only
   tried `queue[:limit]` (1 deal) and never walked past a rejected head
   deal, and workflow video step is `continue-on-error: true`, so the
   failure (incl. future YT token `invalid_grant`) stays green/silent.
   YT refresh token is Testing-mode, ~7-day expiry from 20 Dec = ~27 Dec:
   rotation by owner is required (see below), code cannot fix expiry.
3. Instagram Reel not coming: workflow hardcodes `PLATFORM=youtube` and
   `IG_USER_ID`/`IG_ACCESS_TOKEN` secrets do not exist. IG Graph API needs
   a Facebook Page linked to @jkeditalz_ (professional account) + long-lived
   Page token with instagram_content_publish. Page creation failed
   19 Dec ("Can't Create Page at this time"). Owner secure step required.
4. Telegram link opens generic website: Cuelinks coupon destinations are
   campaign pages — Uniqlo homepage, Nykaa brand page, Traveloka region.
   No product page exists in that feed for those offers.

## bot.py / deal_verify.py changes (in package)
- Currency: INR markers win; USD only on real `$<digit>` or word USD.
- post-due: dropped deals recorded in `state.dropped_deals` with reason;
  earliest future queued deal promoted into the dropped slot (reserve swap).
- Destination quality: homepage destinations never queue; product-page
  offers rank before generic collection/brand offers.

## video/main.py exact replacement 1 — process_deal signature + used logic
Replace:
```python
def process_deal(deal, state, state_path, dry_run=False, video_fn=make_video,
                 ig_fn=None, yt_fn=None, verify_fn=None):
```
with:
```python
def process_deal(deal, state, state_path, dry_run=False, video_fn=make_video,
                 ig_fn=None, yt_fn=None, verify_fn=None, platforms=()):
```
Replace:
```python
    if errors:
        return {"id": key, "status": "partial", "errors": errors,
                "posted": dict(record)}
    if key not in v["used"]:
        v["used"].append(key)
```
with:
```python
    missing_platforms = [p for p in platforms if p not in record]
    if errors or missing_platforms:
        # Token/upload error leda oka platform secrets levu: deal used ga
        # mark cheyyamu, next run retry avuthundi; error paina surface
        # avuthundi (silent green vaddu).
        return {"id": key, "status": "partial",
                "errors": errors + [f"{p}: secrets levu, post avvaledu"
                                    for p in missing_platforms],
                "posted": dict(record)}
    if key not in v["used"]:
        v["used"].append(key)
```

## video/main.py exact replacement 2 — run() walk the whole queue
Replace the block from `    delay = int(os.environ.get("POST_DELAY_SECONDS", "120"))`
through `    return 1 if bad else 0` with:
```python
    delay = int(os.environ.get("POST_DELAY_SECONDS", "120"))
    results = []
    posted_count = 0
    for deal in queue:
        if posted_count >= limit:
            break
        # Permanent ga video-eligible kaani deals (offer-only / exact
        # price ledu) head lo block cheyyakudadhu: skipped ga mark chesi
        # next deal ki vellali. Gate/token errors matram surface avvali.
        permanent = validate_deal(deal, real_mode=not dry_run)
        if permanent and not dry_run:
            key = deal_key(deal)
            v.setdefault("skipped", {})[key] = permanent
            if key not in v["used"]:
                v["used"].append(key)
            save_state(state_path, state)
            print(f"[{key}] video skip (permanent): {'; '.join(permanent)}")
            continue
        print(f"\n=== Product: {deal.get('title')} Rs.{deal.get('price')} ===")
        r = process_deal(deal, state, state_path, dry_run=dry_run,
                         ig_fn=ig_fn, yt_fn=yt_fn, verify_fn=verify_fn,
                         platforms=selected if not dry_run else ())
        results.append(r)
        print(f"[{r['id']}] status: {r['status']}",
              "; ".join(r.get("problems", []) + r.get("errors", [])))
        if r["status"] in ("posted", "dry-run"):
            posted_count += 1
            if not dry_run and posted_count < limit and delay > 0:
                time.sleep(delay)
    bad = [r for r in results if r["status"] == "partial"]
    print(f"\nSummary: {len(results)} product(s) tried, "
          f"{posted_count} posted, {len(bad)} upload/token problem.")
    if posted_count == 0 and not bad:
        print("Video-eligible exact-price deal ledu ee run lo — "
              "offer-only deals ki video cheyyamu (false price vadhu).")
    return 1 if bad else 0
```
Note: `missing` secrets list from real_posters must also surface: in run(),
after `ig_fn, yt_fn, missing = real_posters(selected)`, the existing
all-missing return 2 stays; partial-missing now surfaces via platforms=
partial above. Good.

## Workflow changes (full yml in package)
- PLATFORM=both, IG_USER_ID/IG_ACCESS_TOKEN env passed.
- Fetch + video steps keep continue-on-error (Telegram post must not be
  blocked) but get `id:`; after state commit, an alert step creates ONE
  GitHub issue (deduped by open-issue search) and fails the job if fetch
  or video outcome was failure. No more silent green.
- Video step runs when YT or IG secrets exist.

## Owner secure steps (cannot be done by code/agent)
1. YouTube token rotation TODAY: Google Cloud project jk-deals-bot-518206
   (enamalajk@gmail.com) OAuth consent is Testing -> refresh token expires
   ~7 days (set 20 Dec, expiry ~27 Dec) and was screenshot-exposed 20 Dec.
   Re-authorise with client "JK Deals Bot Web 2", update GitHub secrets
   YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN only in GitHub
   Settings > Secrets. Never paste values in chat. Long-term: publish
   consent screen to Production to stop 7-day expiry.
2. Instagram: create Facebook Page (retry; blocked 19 Dec), link
   @jkeditalz_ professional account to Page in Accounts Centre, generate
   long-lived Page access token with instagram_basic +
   instagram_content_publish + pages_show_list, add GitHub secrets
   IG_USER_ID (IG professional account id) + IG_ACCESS_TOKEN. Until then
   IG Reel cannot post by automation; manual post is not automation.
3. Better product links: Cuelinks coupon feed has no product pages.
   Product-level source options: (a) Flipkart Affiliate API approval
   (registration was closed when checked) -> product deals with exact
   price; (b) owner sends Amazon/Flipkart product URLs, EK Affiliaters
   converter makes profit links, bot add-deal queues exact product page.
   Until then homepage links are blocked and product-page offers rank first.
