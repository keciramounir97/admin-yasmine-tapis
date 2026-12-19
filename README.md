# Yasmin administration — independent project

The authenticated CMS, content API and SQLite database live here. The public project is a sibling directory and never serves this directory. There is no admin link or admin bundle in the public application. Knowing the API URL does not grant administrative access.

## Start locally

1. `python -m pip install -r requirements.txt`
2. `python setup_admin.py` to create or reset an administrator (minimum 12-character password).
3. `python -m uvicorn backend.app:app --host 127.0.0.1 --port 8001`
4. Open **http://localhost:8001**. Start `python serve.py` in the public project and open **http://localhost:8000**.

If an initial local account was created during setup, its credentials are in `private-data/INITIAL-LOGIN.txt`. Keep this directory private. Do not publish it or commit it. Passwords in SQLite are salted with the standard scrypt password KDF; login uses an HttpOnly session cookie, origin checks and a CSRF token for mutations.

## Pages

Each section has its own route: `#stats`, `#settings`, `#models`, `#gallery`, `#jobs`, `#categories`, `#contacts`, `#community`, `#sync`. Add/edit/delete resources, upload images or MP4 videos, translate titles/descriptions, set DZD prices and optional conversion rates, assign categories, choose contact icons and change links. Public content refreshes within 15 seconds or on reload. Community submissions are pending until an administrator publishes them.

Offline edits and file uploads are stored in IndexedDB, visibly queued and replayed after authentication on reconnection. Version checks stop conflicting edits rather than overwrite another admin. Review or discard conflicts on the synchronization page. Offline reads require an earlier authenticated online visit. These locally cached records are accessible to anyone with access to that browser profile; use a dedicated trusted device. Server authorization always applies when synchronizing. Online logout clears local caches and invalidates the server session.

## Real analytics

Counts come from persisted server events, not browser-only counters. Event IDs prevent duplicated retries; random browser IDs estimate distinct browsers, not individual people. No IP addresses are stored in the analytics table. Click and page-view events made offline arrive when the device reconnects. These statistics are not bot-proof or an audited audience measurement system.

## Production

This is a stateful Python API. Deploy on a Python/container host with persistent disk; do not upload it as a static Netlify folder. Run `uvicorn backend.app:app --host 0.0.0.0 --port $PORT` behind HTTPS with one worker (in-memory abuse throttling). Back up `private-data/yasmine.sqlite3` and `private-data/uploads` together. Set `YASMINE_DATA` to a persistent private directory, `ADMIN_ORIGIN` to the exact admin HTTPS origin and `PUBLIC_ORIGIN` to the exact public HTTPS origin. Prefer same-site subdomains, e.g. `admin.example.com` and `www.example.com`. Configure the public `config.js` API URL and the admin `web/config.js` public URL. HTTPS enables secure cookies and PWA installation. The public site can be deployed independently on Netlify. No deployment to a new host is performed by the local setup.

SQLite supports this initial single-instance CMS. For multiple API replicas, migrate to a managed SQL database and shared upload storage. Public community text is moderated; uploaded media is restricted to administrators. Anonymous submission rates and login attempts are limited. Public media URLs must use HTTPS or local media paths.

## Tests

`python tests/test_backend.py` exercises authorization, CSRF, CRUD, conflict handling, analytics and moderation with a temporary database. `python tests/test_browser.py` exercises separate browser contexts, offline queues, public updates and responsive navigation.
