import json,unittest
import bot,deal_verify
def page(price=2999,currency='INR',extra=None):
    offer={'@type':'Offer','price':price,'priceCurrency':currency,
           'availability':'https://schema.org/InStock'}
    if extra: offer.update(extra)
    data={'@context':'https://schema.org','@type':'Product','name':'Widget',
          'image':'https://example.com/i.jpg','offers':offer}
    return '<script type="application/ld+json">'+json.dumps(data)+'</script>'
class Resp:
    def __init__(self,html): self.html=html.encode()
    def __enter__(self): return self
    def __exit__(self,*a): pass
    def read(self,n=-1): return self.html
class Opener:
    def __init__(self,html): self.html=html
    def open(self,req,timeout=None): return Resp(self.html)
def cand(price=2799):
    return {'title':'Widget','url':'https://example.com/p','price':price,
            'mrp':4999,'percent_off':44,'image_url':'https://example.com/i.jpg',
            'in_stock':True,'merchant':'Example'}
class ExactPriceTests(unittest.TestCase):
    def test_wrong_2799_is_price_mismatch_not_silently_updated(self):
        status,enriched=deal_verify.verify_candidate(cand(),opener=Opener(page()))
        self.assertEqual(status,'price_mismatch')
        self.assertEqual(enriched['price'],2799)
        self.assertEqual(enriched['verified_price'],2999)
    def test_exact_price_verified(self):
        status,enriched=deal_verify.verify_candidate(cand(2999),opener=Opener(page()))
        self.assertEqual(status,'verified');self.assertTrue(enriched['price_verified_exact'])
    def test_page_without_price_does_not_verify_candidate_price(self):
        html=page();html=html.replace('"price": 2999,','')
        status,_=deal_verify.verify_candidate(cand(),opener=Opener(html))
        self.assertEqual(status,'unverified')
    def test_lowprice_range_and_non_inr_rejected(self):
        for html in (page(extra={'lowPrice':2799,'highPrice':3999}),
                     page(currency='USD'),page(currency='')):
            status,_=deal_verify.verify_candidate(cand(2999),opener=Opener(html))
            self.assertEqual(status,'unverified')
    def test_money_parser_rejects_ranges_emi_bool(self):
        for bad in ('999-1,499','2,799/month',True,float('nan'),float('inf'),'Rs 200 off 999'):
            self.assertIsNone(bot.parse_money_value(bad))
        self.assertEqual(bot.parse_money_value('2,799'),2799)
    def test_discount_text_requires_off_context(self):
        self.assertEqual(bot._parse_discount_text('100% cotton shirt'),(0,''))
        self.assertEqual(bot._parse_discount_text('Up to 70% OFF')[0],0)
        self.assertEqual(bot._parse_discount_text('Flat 40% OFF')[0],40)
    def test_format_ignores_stale_percent_without_mrp(self):
        deal=dict(cand(2999),mrp=None,percent_off=90,discount_text='90% OFF')
        self.assertNotIn('90%',bot.format_deal(deal))
    def test_groq_rejects_wrong_percent_and_rs_amount(self):
        deal=dict(cand(2999),mrp=4999)
        self.assertFalse(bot._groq_output_ok('Widget 90% OFF',deal))
        self.assertFalse(bot._groq_output_ok('Widget Rs 2,799',deal))
        self.assertTrue(bot._groq_output_ok('LOOT DEAL ALERT Widget Rs 2,999 40% OFF #ad '+bot.BUY_LINK_PLACEHOLDER,deal))
