# besshawk-refresh

Triggers a full scan on demand. `POST /refresh` dispatches `screener.yml` with `mode=full`; `GET /status` reports the last request and whether a run is in flight.

## Secrets and limits (what to revoke, and when)
- Worker secret **GITHUB_PAT**: a fine-grained token for `screenerlabs/screener` with **Actions: read and write** only. **Expires 2027-01-20** — renew it before that date or the refresh button stops dispatching (the page keeps working on the published board and the schedules keep running; only the on-demand trigger fails, and it says so).
- KV binding **BH_REFRESH**: holds `besshawk:refresh` (global last dispatch / in-flight) and one `besshawk:ip:<ip>` key per address (last request time + daily count, 25 h TTL).
- No credential is ever sent to the page. The page only calls `/refresh` and `/status`.

## What limits abuse
- Origin allow-list: a POST without `Origin: https://screenerlabs.github.io` is refused (403). This stops other websites from triggering it from a visitor's browser; it does not stop a script that sets the header itself.
- Global: one dispatch at a time (in flight for up to 25 min) and a 4-minute minimum between dispatches.
- Per address: one request per 10 minutes, at most 12 a day.

## Residual risk
Someone who finds the URL and sets the Origin header can still spend dispatches, bounded by the limits above (at most one run every 4 minutes globally, 12 a day per address). GitHub Actions minutes are free on a public repository, so the cost is not money: it is runs in the Actions list, and each dispatch re-runs the scan against the same free data sources. If that ever matters, the fix is to require a shared token the page sends (which makes it only slightly harder) or to move the trigger behind the user's own login.
