"""Destination-page verification for JK Deals candidates.

Cuelinks /offers entries are coupon objects: usually no product price,
no product image and NO stock field. Treating "no stock field" as
"out of stock" filtered 29/29 candidates and starved the queue.

Relaxed rule (owner, 26 Dec 2026: deals must post daily and earn):
- stock unknown (field absent) != out of stock; unknown may post,
  labelled "check price/stock in link"
- exact INR price from the destination page is used when available
  ("verified": price + image + in-stock all proven)
- coupon/offer deals with an affiliate link may post as "offer"
  with discount text and #ad, but with NO invented/false price:
  a price is kept only when the destination proves INR; collection
  pages and unreadable destinations lose any candidate price
- proven non-INR currency or proven out-of-stock never posts

Extraction is stdlib-only: JSON-LD Product/Offer first, then
OpenGraph/meta price tags. No invented figures.
"""
import json
import re
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (compatible; JKDealsBot/4.0)"}
IN_STOCK_WORDS = ("instock", "in_stock", "in stock", "available",
                  "add to cart", "buy now")
OUT_WORDS = ("outofstock", "out_of_stock", "out of stock", "sold out",
             "currently unavailable", "notify me")


def _money(value):
    if value is None:
        return None
    try:
        amount = float(str(value).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        return None
    return amount if 0 < amount < 10_000_000 else None


def _walk_jsonld(node, found):
    if isinstance(node, dict):
        offers = node.get("offers")
        if isinstance(offers, dict):
            offers = [offers]
        if isinstance(offers, list):
            for offer in offers:
                if isinstance(offer, dict):
                    found.append((node, offer))
        for value in node.values():
            _walk_jsonld(value, found)
    elif isinstance(node, list):
        for item in node:
            _walk_jsonld(item, found)


def parse_destination(html):
    """Return dict(price, mrp, image_url, in_stock) from page HTML.

    in_stock is True / False / None(unknown). price None = no exact
    price proven on the page.
    """
    result = {"price": None, "mrp": None, "image_url": "", "in_stock": None, "currency": None, "is_collection": False, "single_product": False}
    for block in re.findall(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except (ValueError, TypeError):
            continue
        pairs = []
        _walk_jsonld(data, pairs)
        for product, offer in pairs:
            if str(product.get("@type", "")).lower() == "product":
                result["single_product"] = True
            cur = str(offer.get("priceCurrency") or "").upper()
            if cur:
                result["currency"] = cur
            price = _money(offer.get("price") or offer.get("lowPrice"))
            if price and result["price"] is None:
                result["price"] = price
            availability = str(offer.get("availability") or "").lower()
            if any(w in availability for w in OUT_WORDS):
                result["in_stock"] = False
            elif any(w in availability for w in IN_STOCK_WORDS):
                result["in_stock"] = True
            image = product.get("image")
            if isinstance(image, list):
                image = image[0] if image else ""
            if isinstance(image, dict):
                image = image.get("url") or ""
            if image and not result["image_url"]:
                result["image_url"] = str(image)
    cm = re.search(r'<meta[^>]+(?:property|name)=["\'](?:product:price:currency|og:price:currency)["\'][^>]+content=["\']([A-Za-z]{3})["\']', html, re.I)
    if cm:
        result["currency"] = cm.group(1).upper()
    if result["currency"] is None:
        # Bare "$" is JavaScript (jQuery) on almost every Indian page —
        # it is NOT a USD price. Havells fridge deal (27 Dec 2026) was
        # dropped as "USD" though the page showed ₹/INR + Add to Cart.
        # INR markers win; USD needs a real $ amount or the word USD.
        if "₹" in html or re.search(r'\bINR\b', html) or re.search(r'\bRs\.?\s*[0-9]', html):
            result["currency"] = "INR"
        elif re.search(r'\$\s*[0-9]', html) or re.search(r'\bUSD\b', html):
            result["currency"] = "USD"
    if re.search(r'og:type["\'][^>]+content=["\']product\.group', html, re.I):
        result["is_collection"] = True
    if result["price"] is None:
        m = re.search(
            r'<meta[^>]+(?:property|name)=["\'](?:product:price:amount|'
            r'og:price:amount)["\'][^>]+content=["\']([0-9.,]+)["\']',
            html, re.I)
        if m:
            result["price"] = _money(m.group(1))
    if not result["image_url"]:
        m = re.search(
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            html, re.I)
        if m:
            result["image_url"] = m.group(1)
    if result["in_stock"] is None:
        lowered = html.lower()
        if any(w in lowered for w in OUT_WORDS):
            result["in_stock"] = False
        elif "add to cart" in lowered or "buy now" in lowered:
            result["in_stock"] = True
    return result


def _has_offer(candidate):
    return bool(str(candidate.get("discount_text") or "").strip()
                or candidate.get("percent_off"))


def _offer_candidate(candidate, page=None):
    """Offer-only copy: never carry an unproven price/MRP."""
    enriched = dict(candidate)
    enriched["price"] = None
    enriched["mrp"] = None
    enriched["offer_only"] = True
    if page:
        if page.get("image_url"):
            enriched["image_url"] = page["image_url"]
        enriched["in_stock"] = page.get("in_stock")
    enriched["stock_unknown"] = enriched.get("in_stock") is not True
    return enriched


def verify_candidate(candidate, opener=None, timeout=8):
    """Verify one candidate against its destination page.

    Returns (status, enriched_candidate):
    - 'verified': destination proves INR exact price + image + in-stock
    - 'offer': postable relaxed deal. Either an INR price is proven but
      stock/image is unknown (price kept, stock_unknown labelled), or a
      coupon/offer with discount info and NO price claim.
    - 'out_of_stock': destination proves sold out; never posts
    - 'unverified': proven non-INR currency, or nothing postable
      (no proven price and no discount/offer info); never posts
    """
    url = candidate.get("destination_url") or candidate.get("url") or ""
    if not url.startswith("http"):
        return "unverified", candidate
    try:
        request = urllib.request.Request(url, headers=UA)
        open_fn = opener.open if opener else urllib.request.urlopen
        with open_fn(request, timeout=timeout) as response:
            html = response.read(2_000_000).decode("utf-8", "ignore")
    except Exception:
        # Unreadable destination: candidate price currency is unproven,
        # so strip it; a coupon/offer may still post with affiliate link.
        if _has_offer(candidate):
            return "offer", _offer_candidate(candidate)
        return "unverified", candidate
    page = parse_destination(html)
    if re.search(r'/(collections?|category|categories|search)(/|\?|$)', url, re.I) and not page["single_product"]:
        page["is_collection"] = True
    if page["currency"] not in (None, "INR"):
        return "unverified", candidate  # wrong currency: never post
    if page["in_stock"] is False:
        return "out_of_stock", candidate
    if page["is_collection"]:
        # Collection has no single buyable price: offer-only, no price.
        if _has_offer(candidate):
            return "offer", _offer_candidate(candidate, page)
        return "unverified", candidate
    enriched = dict(candidate)
    if page["image_url"]:
        enriched["image_url"] = page["image_url"]
    enriched["in_stock"] = page["in_stock"]
    enriched["stock_unknown"] = page["in_stock"] is not True
    if page["price"] and page["currency"] == "INR":
        enriched["price"] = page["price"]
        enriched["offer_only"] = False
        if enriched.get("image_url") and page["in_stock"] is True:
            enriched["stock_unknown"] = False
            return "verified", enriched
        return "offer", enriched  # exact price, stock/image unknown
    # No proven INR price: drop any candidate price (currency unproven).
    if _has_offer(candidate):
        return "offer", _offer_candidate(candidate, page)
    return "unverified", candidate


def walk_pool(candidates, quota, opener=None):
    """Walk the WHOLE pool until quota postable or pool exhausted.

    Returns (verified_list, counts) with stage counts for logging.
    """
    verified, counts = [], {"seen": len(candidates), "verified": 0,
                            "offer": 0, "out_of_stock": 0, "unverified": 0}
    for candidate in candidates:
        if len(verified) >= quota:
            break
        status, enriched = verify_candidate(candidate, opener=opener)
        counts[status] += 1
        if status in ("verified", "offer"):
            verified.append(enriched)
    return verified, counts
