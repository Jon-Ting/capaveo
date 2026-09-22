---
inclusion: manual
---

# Product Naming — Working Notes

Status: **selected**. `capaveo` is the product name, pending formal trademark and app-store
clearance. This file records the naming decision and remaining clearance work.

Last updated: 2026-09-21.

## Decision

- **Selected: `capaveo`** — coined from *capax* (Latin "able to hold, spacious" — the
  capacity root) + *-veo* (evoking *video*, "to see"). Reads as "see your capacity" /
  "capacity, seen ahead," which maps directly onto the product (forecast upcoming load
  before it arrives). Calm, intelligent, invented (low collision risk), resource-agnostic
  across time/energy/money.
- **Second choice: `foreveu`** — *fore* + *eve*, "the eve seen in advance." Soft,
  foresight-flavored.

`capaveo` remains pending formal trademark and app-store clearance (see "Still to do").

## Brief recap (target for the name)

Personal capacity-forecasting / load-budgeting SaaS. Calendar is the UI; the product is the
forecast of time / energy / money demands ahead. Tone: calm, intelligent, practical,
preventative, empowering — **not** productivity-guru-ish. Emotional target: "I can see
what's coming, and I have enough room to handle it." Name must work across all three
resources, avoid crowded capacity/productivity trademarks, and not depend on owning the
exact `.com` of a common dictionary word.

## How availability was checked (method + limitations)

- **Method:** registry-authoritative DNS. Query the TLD's own nameserver directly for the
  domain's `NS` record; `NXDOMAIN` = not in the zone = **available**, `NOERROR` =
  delegated = **registered**. Commands used:
  - `APP_NS=$(dig +short app. NS | head -1)` (same for `io.`, `co.`); `.com` uses
    `a.gtld-servers.net`.
  - `dig @<tld_ns> <domain> NS +noall +comment | grep 'status:'`
- **Reliable:** registration status (registered vs. available) and web-search collision
  findings.
- **NOT verified / still open:**
  - Whether a *registered* domain is a live product vs. a parked/for-sale page (needs a
    browser visit; `whois` not installed, `curl`/`wget` blocked, RDAP-over-HTTPS rejected
    by the fetch tool because of `application/rdap+json` content type).
  - **Trademark** rights (USPTO) and **app-store** name collisions — DNS says nothing here.

## Confirmed-available coinages (registry-authoritative, all four TLDs)

Checked `.com` / `.app` / `.io` / `.co` — all AVAILABLE for each name below:

- **capaveo** (1st choice), **foreveu** (2nd choice)
- capa- family: `capamira`, `capavelo`, `capaform`, `capazen`, `capavox`, `capaddo`
- ample-/amplus family: `amplenza`, `ampleor`, `amplenna`, `amplaro`
- earlier batch (still clean): `vistample`, `forenue`

`foreve` — only `.io` was available (`.com/.app/.co` registered).
`capax` — fully registered across `.com/.app/.io/.co` (real Latin word / existing brand root).

## User preferences expressed during the search

- **Likes:** invented/coined words over dictionary words; the *capa-* (capacity) root;
  soft *fore-/eve* foresight sounds; `capaveo`, `foreveu`.
- **Ruled out this session:** the `pois-` family (poisance/poisant), the `mete-` family
  (metevue), and any word containing "slack" (foreslack).

## Dictionary-word candidates already investigated (mostly blocked)

From prior sessions — collisions found via web search (reliable), domains mostly taken:

- **Out (direct product/app collisions):** Leeway, Amble (Amble Time is nearly this exact
  product), Ebb, Trim, Fathom.
- **Downgraded (occupied, not exact-lane):** Freeboard (IoT dashboard + whiteboard app; but
  `freeboard.co` is AVAILABLE), Fallow, Plumb.
- **Clean on collisions but domain-blocked on short TLDs:** Soundings/Sounding (no short
  exact-match domain free — only compounds like `trysoundings.com`), Loft, Bearing.
- **User previously ruled out from their own brief:** Headroom, Bandwidth, Runway, Ballast,
  Cadence, Reserve, Even Keel, Threshold, Leeway, Cushion, Breathing Room, Margin,
  Allowance.

## Still to do before committing to a name

1. **USPTO** TESS search for the chosen term in **Class 9** (software) and **Class 42**
   (SaaS). DNS availability does not imply trademark rights.
2. **App Store + Google Play** exact-name search.
3. **Social handles:** X / Instagram / GitHub org.
4. **Parked-domain sanity check:** browser-visit the chosen `.com` to confirm nothing live
   is sitting there.
5. Once cleared, set the real name in `product.md` and wire it through the app.
