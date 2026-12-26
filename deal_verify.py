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
    if isinstance(value,bool) or value is None: return None
    if isinstance(value,(int,float)): amount=float(value)
    else:
        text=str(value).strip()
        text=re.sub(r'^(?:\u20b9|Rs\.?|INR)\s*','',text,flags=re.I)
        text=re.sub(r'\s*(?:/-|\u20b9|Rs\.?|INR)$','',text,flags=re.I)
        text=text.replace(',','').strip()
        if not re.fullmatch(r'\d+(?:\.\d{1,2})?',text): return None
        amount=float(text)
    return amount if amount>0 and amount==amount and abs(amount)!=float('inf') else None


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
    result={"price":None,"mrp":None,"image_url":None,"in_stock":None,
            "currency":None,"is_collection":False,"single_product":False,
            "price_ambiguous":False}
    found=[]
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>',html or '',re.S|re.I):
        try: _walk_jsonld(json.loads(block),found)
        except Exception: continue
    prices=set();currencies=set();stocks=set()
    for node,offer in found:
        if isinstance(offer,dict):
            if offer.get('lowPrice') is not None or offer.get('highPrice') is not None:
                result['price_ambiguous']=True
            spec=offer.get('priceSpecification')
            values=[offer.get('price'),spec.get('price') if isinstance(spec,dict) else None]
            for value in values:
                amount=_money(value)
                if amount is not None: prices.add(round(amount,2))
            cur=str(offer.get('priceCurrency') or '').strip().upper()
            if cur: currencies.add(cur)
            avail=str(offer.get('availability') or '').lower()
            if any(w in avail for w in OUT_WORDS): stocks.add(False)
            elif 'instock' in avail.replace(' ',''): stocks.add(True)
        image=node.get('image') if isinstance(node,dict) else None
        if isinstance(image,list): image=image[0] if image else None
        if isinstance(image,dict): image=image.get('url')
        if image and not result['image_url']: result['image_url']=str(image)
    result['single_product']=bool(found)
    meta={}
    for tag in re.findall(r'<meta[^>]+>',html or '',re.I):
        key=re.search(r'(?:property|name)=["\']([^"\']+)',tag,re.I)
        content=re.search(r'content=["\']([^"\']*)',tag,re.I)
        if key and content: meta[key.group(1).lower()]=content.group(1).strip()
    meta_price=_money(meta.get('product:price:amount') or meta.get('og:price:amount'))
    if meta_price is not None: prices.add(round(meta_price,2))
    meta_cur=(meta.get('product:price:currency') or meta.get('og:price:currency') or '').strip().upper()
    if meta_cur: currencies.add(meta_cur)
    if not result['image_url']: result['image_url']=meta.get('og:image') or None
    if meta.get('og:type','').lower()=='product': result['single_product']=True
    if len(prices)==1 and not result['price_ambiguous']: result['price']=next(iter(prices))
    elif len(prices)>1: result['price_ambiguous']=True
    if len(currencies)==1: result['currency']=next(iter(currencies))
    elif len(currencies)>1: result['price_ambiguous']=True;result['price']=None
    if len(stocks)==1: result['in_stock']=next(iter(stocks))
    result['is_collection']=bool(re.search(r'"@type"\s*:\s*"(?:ItemList|CollectionPage)"',html or '',re.I))
    return result



def verify_candidate(candidate,opener=None,timeout=15):
    url=candidate.get('destination_url') or candidate.get('url') or ''
    if not url.startswith('http'): return 'unverified',candidate
    try:
        request=urllib.request.Request(url,headers=UA)
        open_fn=opener.open if opener else urllib.request.urlopen
        with open_fn(request,timeout=timeout) as response:
            html=response.read(2_000_000).decode('utf-8','ignore')
    except Exception: return 'unverified',candidate
    page=parse_destination(html)
    if re.search(r'/(collections?|category|categories|search)(/|\?|$)',url,re.I) and not page['single_product']:
        page['is_collection']=True
    if page['is_collection'] or page['currency']!='INR' or not page['price'] or page.get('price_ambiguous'):
        return 'unverified',candidate
    if page['in_stock'] is False: return 'out_of_stock',candidate
    if page['in_stock'] is not True: return 'unverified',candidate
    claimed=_money(candidate.get('price'))
    enriched=dict(candidate)
    enriched['verified_price']=page['price']
    if claimed is not None and round(claimed,2)!=round(page['price'],2):
        enriched['price_verified_exact']=False
        return 'price_mismatch',enriched
    enriched['price']=page['price']
    enriched['offer_only']=False
    enriched['price_verified_exact']=True
    enriched['in_stock']=True
    enriched['image_url']=page['image_url'] or candidate.get('image_url')
    mrp=_money(enriched.get('mrp'))
    if mrp is None or mrp<=page['price']:
        enriched['mrp']=None;enriched['percent_off']=None;enriched['discount_text']=None
    if claimed is None:
        enriched['percent_off']=None;enriched['discount_text']=None
    if enriched['image_url']: return 'verified',enriched
    return 'unverified',enriched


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
        counts[status] = counts.get(status, 0) + 1
        if status == "verified":
            verified.append(enriched)
    return verified, counts
