# Instagram access — @tradingtalkss / DbN2nBrKd9H

**Decision: submitted links for reference and permitted local uploads only.** No unattended collection. The earlier manual retrieval of the sample establishes neither ongoing availability nor permission to collect future reels.

## Evidence

| Check | Date (UTC) | Environment | Observed evidence | Status | Next action |
|---|---|---|---|---|---|
| Public profile | 2026-12-20 07:24:07 | macOS, no login | HEAD `https://www.instagram.com/tradingtalkss/` → HTTP 200 HTML | Pass for reachability | Confirm target eligibility with authorized discovery |
| Reel page | 2026-12-20 07:24:08 | macOS, no login | HEAD `https://www.instagram.com/reel/DbN2nBrKd9H/` → HTTP 200 HTML | Pass for reachability | Require a permitted media source |
| Front-end preview | 2026-12-20 | macOS, tokenless | Official Instagram oEmbed GET for that URL → 200, API header v27.0, nonempty embed HTML | Pass for display only | Exclude embed responses from analysis and persistence |
| Business Discovery | 2026-12-20 | No authorized app/account token supplied | No API profile, account type or recent reel listing verified | Blocked | Test the app user's professional account against the target username |
| Authorized video | 2026-12-20 | No authorized listing | No API media ID, downloadable video or usage rights established | Blocked | Verify playable media separately, subject to permission |
| Cost | 2026-12-20 | Official documentation review | No subscription purchased; no confirmed quote for this use | Blocked | Confirm costs before considering unattended tests |

Public checks used `curl -sS -I --max-time 20 URL`. The preview check used the [official oEmbed endpoint](https://developers.facebook.com/docs/graph-api/reference/instagram-oembed/) with the public reel URL. [Meta's oEmbed rules](https://developers.facebook.com/documentation/instagram-platform/oembed) limit use to front-end display. Never feed embed HTML, thumbnails, captions or derived metadata into the analyzer.

## Authorized test still needed

1. For the [Facebook Login route](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login), use an authorized Meta app, a professional Instagram account linked to a Facebook Page, appropriate Page tasks and a server-side user token. Confirm `instagram_basic`, `instagram_manage_insights`, `pages_read_engagement` and any additional role-dependent permissions. Check Advanced Access, App Review and Business Verification requirements for the intended users. Keep tokens out of URLs and logs.
2. Query the **calling** account using the [Business Discovery reference](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery) and [guide](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/business-discovery). Request `business_discovery.username(tradingtalkss){id,username,media{id,permalink,media_type,timestamp,media_url}}`. Target professional account status and age restrictions remain unknown. Confirm which login routes the app supports; the guide and reference differ on Unified Login. Observe [platform rate limits](https://developers.facebook.com/docs/graph-api/overview/rate-limiting/) and usage headers. A fixed user-token quota was not verified.
3. Match a recent eligible reel by permalink. A listing, thumbnail or HTTP 200 alone cannot prove access to video. [IG Media](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media) and the [July 30 changelog](https://developers.facebook.com/documentation/instagram-platform/changelog) describe omitted `media_url` fields for restricted audio or owner-disabled downloads. Verify permission, retrieval and decoding separately without storing signed URLs.

Sources reviewed 2026-12-20. With a listing alone, notify for manual upload. With no verified discovery, keep submitted links and uploads only. Only verified discovery, usable permitted media and confirmed budget qualify for a future Phase 3 unattended test. No login automation, scraping or alternate downloader.
