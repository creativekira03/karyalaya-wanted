# KhojSpace AI — personal MVP
Free public GitHub Pages frontend + GitHub Actions collector. No paid API required. No live deployment included.

## Publish
1. Create a public GitHub repository named khojspace. Upload all files, preserving public/ and .github/workflows/search.yml (use git or GitHub Desktop to include hidden directories).
2. Settings > Pages > Build and deployment > Source: GitHub Actions.
3. Actions > Search rental leads > Run workflow. The job scans, commits data and deploys Pages. The deployment URL is shown in the job or Settings > Pages. Share that URL. Scheduled jobs run every 3 hours UTC, but GitHub may delay or disable inactive schedules.
4. Optional Telegram: create a bot with @BotFather, start it or add to a group, find chat ID using Telegram getUpdates privately. In repository Settings > Secrets and variables > Actions add TELEGRAM_TOKEN and TELEGRAM_CHAT_ID. Never commit tokens. New leads are sent to this single chat/group; no bot commands or individual subscriptions yet.
5. Install from browser Add to Home Screen if supported.

## Local preview
Run `python -m http.server 8000 --directory public` and open http://localhost:8000. Collector: `pip install requests beautifulsoup4` then `python collect.py`.

## Limitations
Initial three leads are public search results, not confirmed available. Generic HTML collector is experimental, not live-tested against sites, may miss JS-only pages or misread price/room details. Review each site's terms before enabling collection; robots checks are not a substitute for permission. Remove disallowed sources from sources.json and public/sources.json. No Facebook automated collection. Public repo exposes listing data; do not add private information. Contacts only from explicitly labeled public advertisements. Map is area-only; distances unknown until verified. Matching uses rules, not a generative model. Saved properties and manual links are local per browser; no shared accounts or synchronized saves. Price history records observed parsed changes only. No automatic availability confirmation, no cross-site deduplication beyond exact URL. No paid fallback. Search schedule is configured, not active until deployed. Telegram failures may require manual resend. GitHub free limits and terms apply.
