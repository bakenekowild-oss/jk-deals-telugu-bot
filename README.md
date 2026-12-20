# JK Deals Telugu — Telegram Automatic Deals Bot

Guruvu garu, ee package mee Telegram shopping-deals channel kosam:
**Channel peru: JK Deals Telugu, username: @JKDealsTelugu**
(username availability inka confirm avvaledu — channel create chesinappudu
Telegram lo check cheyandi; aa username dorakakapothe daggarlo unna vere
username choose chesi `TELEGRAM_CHANNEL_LINK` update cheyandi.
**Channel inka create avvaledu.**)

Niche: **₹499 lopu useful gadgets / home items / mobile accessories +
nijamaina price drops**, rojuki **5 posts**, join requests **auto-approve**,
deals **automatic search + automatic post** — anni **FREE** route lone.
Paid hosting/API avasaram ledu.

Focus stores: **Flipkart + Amazon** manchi deals. Prathi deal post lo
**mee own affiliate/mediator link** undali, appude viewers aa link tho
konnapudu meeku commission vastundi. **Plain product link tho evaru konna
meeku okka paisa kuda radu** — andhuke bot plain Amazon/Flipkart links ni
queue cheyyakunda aapestundi (kindha safeguard chudandi).

> ⚠️ **Bot token / affiliate token eppudu chat lo, code lo, screenshot lo pettakandi.**
> Avi passwords lantivi. Bayataki velthe revoke chesi kotthavi teesukondi.
> Secrets anni env variables / GitHub Secrets lone pettandi.

---

## 1. Mundu meeru cheyyalsinavi (Telegram app lo)

### A. Channel create cheyandi
1. Telegram → **New Channel** → peru **JK Deals Telugu** pettandi.
2. Public channel chesi username **@JKDealsTelugu** try cheyandi
   (availability confirm avvaledu; dorakakapothe vere username choose cheyandi).
3. Description: *"Roju ₹499 lopu useful gadgets, home items, mobile
   accessories — nijamaina deals matrame. Link affiliate link undochu."*

### B. Bot create cheyandi (BotFather)
1. Telegram lo **@BotFather** open chesi `/newbot` pampandi.
2. Bot peru, tarvata `bot` tho ending username ivvandi (example: `JKDealsTeluguBot`).
3. BotFather oka **token** istundi. Safe ga pettukondi, **ekkada share cheyyakandi**.

### C. Bot ni channel admin cheyandi
Channel → **Administrators → Add Admin** → mee bot ni select cheyandi.
Bot ki ivvalsina permissions **matrame**:
- ✅ **Post Messages** (deals post cheyyadaniki)
- ✅ **Invite Users via Link / Add Members** (join requests approve cheyyadaniki)

Migatha permissions (delete, ban, edit channel info, add admins) **ivvakandi**.

### D. Auto-approve kosam invite link
Channel → **Invite Links → Create Link** → **Request Admin Approval ON** cheyandi.
Ee link dwara join adigina vallani bot automatic ga approve chestundi.

### E. IDs teesukondi
- **OWNER_ID** = mee Telegram numeric user ID (@userinfobot tho chusukondi).
- **CHANNEL_ID** = public channel ayithe `@JKDealsTelugu` (username fix
  ayina tarvata). Private ayithe `-100` tho start ayye numeric ID.

---

## 2. Dabbulu ela vastayi — mediator / affiliate route (FREE signup)

**Nijam clear ga:** Bot shopping sites ni magic ga search cheyyaledu.
Automatic search ki **mee own affiliate account / feed credentials** kavali.
Signup meeru swaayam cheyyali (free), credentials env/GitHub Secrets lo
pettandi, chat lo pampoddu.

### Mediator comparison (free ga join avvochu)
| Route | Evariki manchidi | Ela pani chestundi |
|---|---|---|
| **EarnKaro** | Beginner, Telegram/WhatsApp deals ki best start | Product link ni mee **profit link** ga marchi istundi; aa link tho konnapudu commission |
| **Cuelinks** | Konchem pedda network, ekkuva stores | Affiliate links + konni feeds/tools; wider store coverage |
| **INRDeals / Admitad** | Feed automation kavali ante | JSON/XML **feeds** + deep links ivvochu; ee bot feed adapter tho connect avuthundi |
| **Amazon Associates (direct)** | Amazon deals ki | Mee Associate **tag** link lo unte commission; signup free, kaani kindha gates unnayi |
| **Flipkart Affiliate (direct)** | Flipkart deals ki | Affiliate API tho automatic search; mee **affid** link lo unte commission |

Suggestion: **EarnKaro tho start cheyandi** (easy profit links), pakkana
**Flipkart Affiliate** register avandi (automatic search kosam),
**Amazon Associates** kuda apply cheyandi.

### Commission rules — tappakunda telusukondi
- Commission **click ki, cart ki radu**. Viewer mee link tho **konni,
  product ship ayyi, return window ayipoyina tarvata** matrame qualifying
  purchase ki commission confirm avuthundi.
- **Payout threshold / timing prathi network ki veru.** Dashboard lo
  check cheyandi; dabbulu ventane raavu, weeks pattocchu.
- **Affiliate disclosure pakka:** prathi post/video lo "link affiliate
  link, naaku commission ravochu" ani cheppali (bot default ga peduthundi).
- **Self-buy / fake orders cheyyakandi.** Meere mee link tho konna,
  friends tho fake orders pettinchina account ban avuthundi, commission
  cancel avuthundi.
- Price post chese time ki unna price; tarvata marochu. Bot post lo
  **price check time** chupistundi.

### Amazon nijam (day-one automatic search ledu)
Amazon Creators API (PA-API 5 tarvata vachindi) ki **Associates enrollment +
last 30 days lo kammi 10 qualifying sales** kavali; 30 days sales lekpothe
API access pothundi. Kottha Associates review ki **180 days lo 3 qualifying
sales** kavali. Andhuke:
- **Day one nundi Amazon automatic search promise cheyyamu.** Amazon ni
  scrape cheyyamu (rules ki viruddham).
- Amazon deals ippatiki **meeru pampina link** dwara: product link +
  meeru verify chesina price `/add` tho pampandi. `AMAZON_ASSOCIATE_TAG`
  set chesi unte bot mee tag automatic ga add chestundi, price-as-of time
  post lo chupistundi.
- Sales gates reach ayina tarvata Amazon API route add cheyyochu.

### Flipkart automatic search
Flipkart Affiliate program lo register ayithe **tracking ID (affid) + API
token** vastayi. Avi env lo pettina tarvata bot keyword search chesi
(usb fan, kitchen gadget, mobile holder, charging cable, storage organizer
— `FLIPKART_KEYWORDS` tho marchachu), **₹499 lopu, in-stock** deals matrame
filter chesi, discount batti rank chesi, mee affid tho queue chestundi.
Account acceptance / feed freshness mee account tho test chesina tarvata ne
confirm avuthundi. Flipkart ni scrape cheyyamu (terms prohibit chestayi).

### Affiliate feed adapter (EarnKaro/Cuelinks/Admitad/INRDeals)
Network vallu **JSON leda RSS/XML feed URL** isthe `DEAL_FEED_URLS` lo
pettandi (comma tho enni ayina). Bot feed parse chesi, price filter,
expiry check, duplicate guard, discount rank chesi queue chestundi.
Feed ki auth kavali ante `DEAL_FEED_AUTH_HEADER` env lo pettandi.
Feed lo direct plain Amazon/Flipkart links unte, mee tag/affid set chesi
unte bot add chestundi; lekapothe aa deal queue avvadu (commission radu kabatti).

---

### Cuelinks + Groq automation (FREE, GitHub Actions, Muse quota zero)

Idhe main automatic route. **Cuelinks** live offers theesthundi, product
link ni mee commission link ga marchesthundi (`affiliated=true` ayina deals
matrame queue avuthayi). **Groq AI** trendy Telugu Roman LOOT DEAL ALERT
message rasthundi; Groq lekapothe/fail ayithe bot template format use
chestundi, post aagadu. Anni categories: instruments, gadgets, tools,
music, home, fashion, mobile accessories — genuine discount, ₹499 lopu
preference, expiry/duplicate check bot chestundi. **Stock gurinchi nijam:**
Cuelinks offer lo stock field unte matrame bot out-of-stock ni aapestundi;
field lekapothe stock verify ayinattu kaadhu — anduke prathi post lo
'price/stock change avuthayi, buy chese mundu check cheyandi' ani untundi,
'Stock takkuva' lanti verify cheyyani claim bot pettadhu (check-before-post rule).

**Cuelinks offers gurinchi nijam:** chala offers coupon-type untayi
('Flat 40% OFF' lanti title, exact product price/image undavu). Andhuke
bot: (1) price unna deals ki ₹499 lopu preference, okkati kuda lekapothe
matrame ₹999 varaku fallback (log lo clear ga vastundi); (2) price leni
offer ni discount text tho 'offer chudandi' style lo post chestundi —
fake price eppudu invent cheyyadhu; (3) prathi filter stage counts
(seen/not-live/no-discount/no-price/over-price/not-affiliated/duplicate)
log lo vastayi, 0 deals vasthe reason ventane telustundi.

**Step 1 — Cuelinks account + API key (free):**
1. cuelinks.com lo free publisher account create cheyandi (channel:
   https://t.me/JKDealsTelugu ivvandi).
2. Login ayyaka **Resource Center → API Key → Create new key**.
3. Scopes select cheyandi: `read:offers`, `read:campaigns`, `write:links`.
4. Key copy chesukondi — **chat lo evariki pampoddu**.

**Step 2 — Groq fresh key (free):**
1. console.groq.com lo login avandi.
2. **API Keys → Create API Key** — fresh key create cheyandi
   (pata key screenshot lo kanipinchinte danni delete cheseyandi).
3. Key copy chesukondi — **chat lo pampoddu**.

**Step 3 — GitHub Secrets lo pettandi** (repo → Settings → Secrets and
variables → Actions → New repository secret):
- `CUELINKS_API_KEY` — Cuelinks key
- `GROQ_API_KEY` — Groq key

Anthe. Workflow roju 5 slots (09:00/12:00/15:00/18:00/21:00 IST) mundu
deals fetch chesi queue chesi, tarvatha post chestundi. Secrets lekapothe
fetch honest ga skip avuthundi, queue lo unna deals matrame post avuthayi.

**Shopping relevance filter:** channel niche anni shopping categories
(instruments, gadgets, tools, music, home, fashion, mobile accessories
etc.) matrame. Software/hosting/subscription/VPN/domain/course/loan/
credit-card/insurance/recharge lanti non-shopping offers (Picwish,
DreamHost lanti) blocklist tho aapestundi — log/report lo `not_shopping`
count vastundi. Telisina shopping merchant/category/title unna deals
ranking lo mundu vastayi. Queue lo already non-shopping deals unte clean
cheyyadaniki: `python3 bot.py purge-queue` (mundu chudalante
`--dry-run`). GitHub Actions lo state.json clean cheyyalante, post-due
mundu ee command run chesi state.json commit cheyandi.

**Slot reschedule + queue cap:** purge/fetch/post-due start lo queued
deals earliest IST slots (09/12/15/18/21) ki compact ga reschedule
avuthayi — purge chesina slot gap undadu. Ivvala slot miss ayyi aa
slot ki post avvakapothe okka deal catch-up ga immediate post
avuthundi (max 1, burst ledu). `FETCH_MAX_QUEUE` (default 5) queue
motham cap — queue full unte fetch kottha deals add cheyyadu.

Local test: `python3 bot.py fetch-cuelinks --dry-run` (queue cheyyadu,
candidates matrame chupistundi).

### Per-product deals Short — YouTube matrame (same repo, FREE)

Plan (2026-12-20): deals video **YouTube Shorts matrame** (`PLATFORM=youtube`
default). Instagram normal 3D Reels kosam separate — deals video ki IG
secrets avasaram ledhu. `PLATFORM=instagram` leda `PLATFORM=both` pedithe
aa platform(s) ki kuda post avuthundi, appudu matrame IG secrets kavali.

Telegram lo post ayina **prathi product ki separate Short (@Jkeditalz)**.
Video lo aa product image, exact title/price/MRP/seller matrame untayi —
invented benefit/stock claim ledhu, image lekapothe video aaguthundi
(vere/gradient image vadadhu). Cuelinks offer ki image lekapothe product
page `og:image` theesthundi. Roju cap 5, prathi workflow run lo 1 product.
Placeholder/sample deals reject avuthayi. Caption lo `#ad` untundi.

**Fresh stock/price gate (check-before-action):** real mode lo upload mundu
`destination_url` page fetch chesi JSON-LD Product offers check chestundi —
availability `InStock` undali, page price deal price ki 10% lopala undali.
Out-of-stock, price teda ekkuva, leda verify avvalekapothe (fetch fail,
`destination_url` ledhu, JSON-LD offers levu) video post avvadhu, skip
avuthundi. **Honest limit:** JSON-LD Product offers leni pages — chala
Amazon product pages laantivi — verify avvalevu kabatti skip avuthayi;
unchecked ga post cheyyamu. Dry-run lo gate run avvadhu.

GitHub Secrets (YouTube-only default ki): `YT_CLIENT_ID`,
`YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` matrame (chat lo pampoddu).
`IG_USER_ID`/`IG_ACCESS_TOKEN` kevalam `PLATFORM=instagram/both` ki.
Secrets lekapothe video step honest ga skip avuthundi. Local dry-run:
`python3 bot.py video-deals --dry-run --limit 1` (post cheyyadhu).

**Cuelinks 403 vasthe:** docs prakaram 403 = API key ki scope ledhu
(`read:offers`/`write:links`) leda Secret lo paatha/wrong key. Log lo server
reason kuda vastundi. Key scopes check chesi kotha key tho
`CUELINKS_API_KEY` secret update cheyandi; channel ID ni GitHub Variable
`CUELINKS_CHANNEL_ID` ga pettandi.

## 3. Affiliate safeguard (bot automatic ga chestundi)

- **Plain Amazon/Flipkart link + mee tag/affid set chesi unte** → bot mee
  tag/affid automatic ga add chestundi.
- **Plain link + tag set cheyyakapothe** → bot **queue cheyyakunda
  aapestundi**: "plain link tho commission radu" ani chepthundi.
  Telisi kuda post cheyyali ante `/add ... | PLAIN-OK` ani chivarlo
  add cheyandi (CLI lo `--allow-plain`).
- **Link lo vere valla affiliate tag unte** → bot danni **silent ga
  marchadu**. Aapesi warning istundi, endukante commission aa tag owner
  ki velthundi. Mee own link pampandi; telisi kuda post cheyyali ante
  `PLAIN-OK` override ivvandi, appudu kuda tag alane untundi.
- EarnKaro/Cuelinks lanti mediator profit links (vere host) alane pass avuthayi.

---

## 4. Run cheyyadaniki rendu FREE options

### Option 1 — GitHub Actions (FREE, scheduled fetch + post)
`.github/workflows/scheduled-post.yml` ready ga undi. Prathi run lo:
affiliate secrets unte **fetch-deals** (automatic search → queue),
tarvata **post-due** (time ayina deals post), tarvata `state.json` commit.
**Nijam:** GitHub Actions 24/7 online undadu — **auto-approve, owner
commands pani cheyyavu**, run konchem minutes late avvochu. Free minutes
limit lopu undandi (rojuki 5 chinna runs saripothayi).

Setup:
1. Ee folder ni GitHub repo ga push cheyandi (`.env`/secrets push cheyyakandi).
2. Repo → **Settings → Secrets and variables → Actions** → secrets add cheyandi:
   `BOT_TOKEN`, `CHANNEL_ID`, `FLIPKART_AFFILIATE_ID`,
   `FLIPKART_AFFILIATE_TOKEN`, `AMAZON_ASSOCIATE_TAG`, `DEAL_FEED_URLS`,
   `DEAL_FEED_AUTH_HEADER` (unnavi matrame).
3. Queue state `state.json` repo lone untundi; workflow post chesina
   tarvata commit chestundi, deal rendu sarlu post avvadu.

### Option 2 — Termux / 24/7 polling (FREE, full automatic)
`python3 bot.py poll` run chesthe anni jaruguthayi: owner commands,
instant auto-approve, scheduled posts, mariyu `FETCH_INTERVAL_HOURS`
(default 6 hours) ki okasari automatic deal fetch.
- **Termux (mee phone):** `pkg install python git`, folder phone ki
  teesukuni run cheyandi. Phone/internet off ayithe bot aaguthundi —
  `termux-wake-lock` use cheyandi, battery optimization lo Termux exclude cheyandi.
- Paid hosting avasaram ledu. Eppudaina free/cheap host dorikithe akkada
  kuda ide code run avuthundi.

```bash
export BOT_TOKEN='mee-token-ikkada'        # terminal/host lo matrame, chat lo kadu
export OWNER_ID='mee-numeric-id'
export CHANNEL_ID='@JKDealsTelugu'        # username fix ayina tarvata
export FLIPKART_AFFILIATE_ID='mee-affid'
export FLIPKART_AFFILIATE_TOKEN='mee-api-token'
export AMAZON_ASSOCIATE_TAG='mee-tag-21'
export TELEGRAM_CHANNEL_LINK='https://t.me/JKDealsTelugu'
python3 bot.py check-config                 # config check (secrets print avvavu)
python3 bot.py fetch-deals --dry-run        # deals chudandi, queue cheyyadu
python3 bot.py fetch-deals                  # deals queue cheyandi
python3 bot.py poll                         # full automatic mode
```

**Rendu options okesari use cheyyakandi** — queue state rendu chotla unte
confusion vastundi. Auto-approve kavali ante Option 2, simple scheduled
posts chalu ante Option 1.

---

## 5. Roju operation (polling mode lo, bot chat lo)

```
/add Mini USB Fan | 299 | 599 | https://www.amazon.in/dp/XXXX | - | Hostel ki useful
```
Format: `/add Title | price | MRP leda - | mee affiliate/mediator URL | image URL leda - | note`
- Amazon/Flipkart plain link ayithe mee tag/affid automatic ga add avuthundi
  (set chesi unte); lekapothe bot aapestundi — `| PLAIN-OK` override undi.
- Deal automatic ga next free slot ki schedule avuthundi
  (default IST: **09:00, 12:00, 15:00, 18:00, 21:00** — `POST_TIMES_IST` tho marchachu).
- `/fetch` — affiliate sources nundi automatic ga deals search chesi queue cheyandi
- `/queue` — queue list
- `/preview 3` — deal #3 ela kanipistundo chudandi
- `/postnow 3` — ippude post cheyandi
- `/remove 3` — queue nundi teeseyandi
- `/pause` / `/resume` — auto-posting aapandi / malli start cheyandi
- `/status` — queue, post times, auto-approve, auto-search status
- `/adbrief [ID]` — ad video script brief (kindha chudandi)

Ee commands **owner (OWNER_ID) matrame** use cheyyagalaru.

CLI (computer/Termux lo):
```bash
python3 bot.py fetch-deals --dry-run   # candidates + report, queue cheyyadu
python3 bot.py fetch-deals             # best deals queue cheyandi
python3 bot.py purge-queue --dry-run   # non-shopping queue deals chupistundi
python3 bot.py purge-queue             # non-shopping queue deals teesestundi
python3 bot.py add-deal --title "Mini USB Fan" --price 299 --mrp 599 \
  --url "https://www.amazon.in/dp/XXXX" --note "Hostel ki useful"
python3 bot.py ad-brief                # next deal ad-video brief
python3 bot.py ad-brief --id 3
```
Fetch report lo seen / filtered (expired, invalid, affiliate-blocked) /
duplicates / queued counts vastayi.

Bot automatic ga chesedi:
- **Price filter:** `MAX_PRICE_INR` (default 499) preference; 499 lopu
  okkati lekapothe matrame ₹999 varaku fallback. Price leni coupon offers
  discount text tho queue avuthayi (fake price ledhu).
- **Expiry guard:** expire ayina feed deals queue avvavu; queue lo unna
  deal expire ayithe post cheyyakunda teesestundi.
- **Duplicate guard:** okate URL malli add avvadu.
- **Fake discount guard:** MRP price kanna takkuva unte reject;
  MRP = price ayithe discount chupinchadu.
- **Affiliate safeguard:** paina section 3 chudandi.
- **Affiliate disclosure:** prathi post kindha note (`AFFILIATE_DISCLOSURE`).
- State `state.json` lo save avuthundi — restart ayina queue safe.

---

## 6. Promotion funnel — JkEditalz Instagram → Telegram

Plan: **JkEditalz Instagram (@jkeditalz_) bio lo Telegram channel link**
petti, deal products tho **advertisement-style videos** chesi viewers ni
Telegram ki teesukuravadam.

1. **Bio link:** Instagram app lo @jkeditalz_ → Edit profile → Links →
   `https://t.me/JKDealsTelugu` add cheyandi (username fix ayina tarvata).
   **Ee link edit mee mobile app lone cheyyalsi ravochu.**
2. **Ad video:** Queue lo unna deal ki script ready cheyyadaniki
   `python3 bot.py ad-brief` leda bot chat lo `/adbrief` use cheyandi.
   Brief lo hook, product use demo, price-as-of, Telegram CTA,
   `#ad` affiliate disclosure anni untayi.
3. **Schedule decision inka pending:** JkEditalz ippudu rojuki 2 videos
   (09:00 + 19:30 IST), NJK Worldz tho kalipi total 3/day quota-save plan.
   **Ad video ee 2 lo okati replace chestunda, leda extra ga vastunda anedi
   mee decision inka avvaledu** — decision ayye varaku schedule/quota
   marchakandi.
4. Video lo fake MRP/discount cheppakandi, expire ayina offer video
   cheyyakandi, price marithe video update/delete cheyandi.

### Ad-video brief template (bot generate chestundi)
```
🎬 AD VIDEO BRIEF — Telegram deals funnel
Product: <title>
Price: ₹<price> (MRP ₹<mrp>, <pct>% OFF)  (price check time: <time>)
Script (15-30 seconds, Telugu):
0-3s HOOK: "Guruvu garu, <product> intha takkuva price ki chusara?"
3-12s USE DEMO: Product em pani chestundo real ga chupinchandi.
12-20s PRICE: "Ippudu ₹<price> matrame. Offer marochu, price check cheyandi."
20-30s CTA: "Full deal link mana Telegram channel lo undi. Bio lo link undi,
             join ayyi roju best deals chudandi: https://t.me/JKDealsTelugu"
Caption: #ad — link affiliate link undochu, naaku commission ravochu,
         meeku extra cost undadu.
```

---

## 7. Subscribers peragadaniki rules (pakka follow avandi)

1. **Nijamaina deals matrame.** Price check chesi, offer unda confirm chesina tarvata ne post cheyandi.
2. **Fake MRP / fake discount pettakandi.** Nammakam pothe subscribers potaru.
3. **Expire ayina offers post cheyyakandi.**
4. **Rojuki 5 posts chalu.** Ekkuva spam cheste mute/leave chestaru.
5. **Useful items ye:** ₹499 lopu gadgets, home items, mobile accessories.
6. JkEditalz Shorts/Reels lo product demo chupinchi Telegram link ivvandi.
7. **Mee own affiliate/mediator link ye** prathi post lo undali — plain
   link post chesthe dabbulu raavu.
8. Vere Telegram deal channels nundi copy/forward cheyyakandi.

---

## 8. Tests

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile bot.py tests/test_bot.py tests/test_fetch.py, tests/test_cuelinks_groq.py
```
Tests network/token lekunda run avuthayi (mock HTTP/API).

## Files
- `bot.py` — full bot + automatic deal search (Python standard library matrame)
- `video/` — per-product deals Short job (PLATFORM=youtube default) (edge-tts + ffmpeg, `requirements.txt`)
- `tests/test_bot.py`, `tests/test_fetch.py, tests/test_cuelinks_groq.py` — automated tests
- `.env.example` — env var names (real values pettakandi)
- `.github/workflows/scheduled-post.yml` — free GitHub Actions fetch + post
- `state.json` — queue state (fake deals levu, empty ga start avuthundi)

## Per-product deals video pictures
Prathi scene ki adhe product vere picture: deal image + product page gallery
(JSON-LD/og/twitter/img srcset) nunchi max 5 same-product images, logos/icons/
chinna images filter, hash dedupe. Real product image lekapothe video aaguthundi.
Trendy design: blurred product bg, discount sticker, price badge, zoom/pan,
xfade transitions, Telegram CTA end card.
