# Deal Hunter

A personal watchlist that checks resale sites twice a day for things you're hunting (old books, vinyl,
games, Japanese editions) and pings your phone when a matching listing appears.

## Start it

```powershell
.\run.ps1
```

Opens http://127.0.0.1:8765/. To have it start silently at login (so scheduled checks happen),
run `.\install-startup.ps1` once.

### Or run it on the Proxmox container (always on)

From this folder on your PC (close the local copy first):

```powershell
.\deploy-to-lxc.ps1
```

It asks for the container's root password, then installs Python, copies the app to `/opt/deal-hunter`,
sets the timezone and starts a `dealhunter` systemd service. Then open http://192.168.1.90:8765/.
Re-run it to push code updates; the server's database is kept. On the container:
`systemctl status dealhunter`, `journalctl -u dealhunter -f`.

## Set up (all free)

1. **eBay**: create an app at https://developer.ebay.com/my/keys, then paste the *Production*
   App ID and Cert ID into **Settings → Sites & accounts**. Click "Test eBay".
2. **Best Buy** (optional): get a free key at https://developer.bestbuy.com and paste it in the same place.
   Listings are labeled **New**, **Open-Box: Excellent/Certified** (sold by Best Buy stores), or
   **Marketplace: seller** (third-party, when the API marks it). Off by default for new items.
3. **Phone alerts**: install the **ntfy** app, subscribe to a random topic name, and put the same
   name in **Settings**. Click "Send test notification".
4. ShopGoodwill needs no setup.

## How matching works

- **Condition wanted** (per item): *Any*, *New / sealed only*, or *New or open-box*. eBay filters on its
  condition codes; ShopGoodwill titles must say sealed / NIB / brand new to count as new.

- Each **search term** (one per line) is searched separately on each site. Put the Japanese title here too.
- **Must include**: every line must match; `vinyl|LP|record` means any of those.
- **Ignore listings with**: any of these words throws the listing out.
- **ISBN / UPC**: if that number appears in a title, it's a 100% match.
- Everything else gets a 0–100 score for how much of your search term is in the title. Listings at or
  above the **minimum match score** (Settings, default 70) are "Matches". Lower ones go under "Weak
  matches", and far-off search noise is dropped.
- You only get a notification for a listing the **first time** it's seen, if it's a match, and if it's under
  your max price.

## Sites not checked automatically

Facebook Marketplace (no API; automating it risks your account), Amazon (use CamelCamelCamel alerts),
Mercari JP, Yahoo Auctions JP via Buyee, Suruga-ya, Discogs, PriceCharting and Mercari US appear as one-click
**Search elsewhere** links on each item page.

## Layout

```
app/main.py          web routes + scheduler
app/checker.py       one check run
app/matcher.py       title scoring rules
app/sources/         one file per site: declare `fields` for keys and they appear in Settings
app/conditions.py    new / open-box / refurbished / used rules
app/notify.py        ntfy push
app/templates/       pages
data/dealhunter.db   SQLite database (all your items and finds)
data/uploads/        item photos
```

## Ideas for later

- Mercari JP / Suruga-ya adapters
- Local Ollama vision model (qwen3-vl) to compare listing photos with your reference photo
- Run in Docker on the NAS so it's always on
