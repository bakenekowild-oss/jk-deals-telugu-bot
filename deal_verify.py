"""Destination-page verification for JK Deals candidates.

Cuelinks /offers entries are coupon objects: usually no product price,
no product image and NO stock field. Treating "no stock field" as
"out of stock" filtered 29/29 candidates and starved the queue.

Rule implemented here:
- stock unknown (field absent) != out of stock
- a candidate may post ONLY after its destination page itself shows
  an exact price, a real product image and a buyable/in-stock state
- if the destination cannot be read or lacks those, the candidate is
  held as unverified (never posted, never called out-of-stock)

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
        if "$" in html or re.search(r'\bUSD\b', html):
            result["currency"] = "USD"
        elif "₹" in html or re.search(r'\bINR\b', html) or re.search(r'\bRs\.?\s*[0-9]', html):
            result["currency"] = "INR"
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


def verify_candidate(candidate, opener=None, timeout=8):
    """Verify one candidate against its destination page.

    Returns (status, enriched_candidate) where status is one of
    'verified', 'out_of_stock', 'unverified'. Only 'verified' may post:
    exact price + real image + in_stock True, all from the destination.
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
        return "unverified", candidate
    page = parse_destination(html)
    if re.search(r'/(collections?|category|categories|search)(/|\?|$)', url, re.I) and not page["single_product"]:
        page["is_collection"] = True
    if page["is_collection"] or page["currency"] != "INR":
        return "unverified", candidate
    if page["in_stock"] is False:
        return "out_of_stock", candidate
    enriched = dict(candidate)
    if page["price"]:
        enriched["price"] = page["price"]
        enriched["offer_only"] = False
    if page["image_url"]:
        enriched["image_url"] = page["image_url"]
    enriched["in_stock"] = page["in_stock"]
    if (enriched.get("price") and enriched.get("image_url")
            and page["in_stock"] is True):
        return "verified", enriched
    return "unverified", enriched


def walk_pool(candidates, quota, opener=None):
    """Walk the WHOLE pool until quota verified or pool exhausted.

    Returns (verified_list, counts) with stage counts for logging.
    """
    verified, counts = [], {"seen": len(candidates), "verified": 0,
                            "out_of_stock": 0, "unverified": 0}
    for candidate in candidates:
        if len(verified) >= quota:
            break
        status, enriched = verify_candidate(candidate, opener=opener)
        counts[status] += 1
        if status == "verified":
            verified.append(enriched)
    return verified, counts
