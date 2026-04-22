# Account & Session Setup Guide

One-time operations performed before deploying the ingestion pipeline.
**Never commit any session files, cookies, or passwords to version control.**

---

## 1. Instagram — Instaloader Session Setup

Instagram extraction requires 2–3 dedicated throwaway accounts.
These accounts are used exclusively for Instaloader and should not be
your personal Instagram accounts.

### Create throwaway accounts
1. Create 2–3 Gmail addresses for the throwaway accounts
2. Register 2–3 Instagram accounts using those emails
3. Let them age for 7+ days before using for scraping (reduces detection)

### Save Instaloader sessions

```bash
# Install instaloader locally (not in the Docker container)
pip install instaloader

# Save session for account 1
python -c "
import instaloader
L = instaloader.Instaloader()
L.login('throwaway_account_1', 'password_here')
L.save_session_to_file('/secrets/instaloader_session_1')
print('Session 1 saved.')
"

# Save session for account 2
python -c "
import instaloader
L = instaloader.Instaloader()
L.login('throwaway_account_2', 'password_here')
L.save_session_to_file('/secrets/instaloader_session_2')
print('Session 2 saved.')
"
```

### Verify sessions work

```bash
python -c "
import instaloader
L = instaloader.Instaloader()
L.load_session_from_file('throwaway_account_1', '/secrets/instaloader_session_1')
profile = instaloader.Profile.from_username(L.context, 'instagram')
print(f'Session valid. Fetched: @{profile.username}')
"
```

### Set environment variables

```bash
# In .env (never commit this file):
INSTAGRAM_ACCOUNT_1_USERNAME=throwaway_account_1
INSTAGRAM_ACCOUNT_1_SESSION_FILE=/secrets/instaloader_session_1

INSTAGRAM_ACCOUNT_2_USERNAME=throwaway_account_2
INSTAGRAM_ACCOUNT_2_SESSION_FILE=/secrets/instaloader_session_2
```

### Session expiry
- Instagram sessions typically last **14–30 days**
- Add a calendar reminder to refresh sessions monthly
- The health check endpoint `GET /internal/instagram-pool/status` shows session file existence
- If a session expires: re-run the login script above

---

## 2. Twitter/X — twscrape Account Setup

Twitter/X extraction uses twscrape with 2 throwaway accounts.

> **Version pinning:** twscrape must be pinned to a specific minor version
> in `pyproject.toml`. X/Twitter changes its GraphQL endpoints every 2–4 weeks.
> Monitor [github.com/vladkens/twscrape](https://github.com/vladkens/twscrape)
> for breaking change notices before upgrading.

### Create throwaway accounts
1. Create 2 Gmail addresses
2. Register 2 Twitter/X accounts
3. Verify phone numbers (required for API access)
4. Let accounts age for 3+ days

### Set up twscrape

```bash
# Install twscrape (pinned version — check pyproject.toml)
pip install twscrape==0.15.0

# Add accounts and authenticate
python -c "
import asyncio
from twscrape import API

async def setup():
    # TWITTER_ACCOUNTS_DB path must match env var
    api = API('/secrets/twscrape_accounts.db')

    await api.pool.add_account(
        username='throwaway_tw_1',
        password='password_here',
        email='throwaway1@gmail.com',
        email_password='gmail_app_password_here',
    )
    await api.pool.add_account(
        username='throwaway_tw_2',
        password='password_here',
        email='throwaway2@gmail.com',
        email_password='gmail_app_password_here',
    )

    # This logs in both accounts and saves cookies to the DB
    await api.pool.login_all()
    print('Twitter accounts setup complete.')

asyncio.run(setup())
"
```

### Verify accounts work

```bash
python -c "
import asyncio
from twscrape import API

async def verify():
    api = API('/secrets/twscrape_accounts.db')
    # Fetch Twitter's first ever tweet as a test
    tweet = await api.tweet_details(20)
    print(f'Working. First tweet: {tweet.rawContent[:60]}')

asyncio.run(verify())
"
```

### Set environment variables

```bash
# In .env:
TWITTER_ACCOUNT_1_USERNAME=throwaway_tw_1
TWITTER_ACCOUNT_1_EMAIL=throwaway1@gmail.com
TWITTER_ACCOUNT_1_PASSWORD=password_here

TWITTER_ACCOUNT_2_USERNAME=throwaway_tw_2
TWITTER_ACCOUNT_2_EMAIL=throwaway2@gmail.com
TWITTER_ACCOUNT_2_PASSWORD=password_here

TWITTER_ACCOUNTS_DB=/secrets/twscrape_accounts.db
```

> **Security:** `twscrape_accounts.db` contains session cookies.
> Treat it as a secret credential. Back it up separately from application code.

### When twscrape breaks
If you see `TwitterLibraryError` in Sentry:
1. Check [github.com/vladkens/twscrape/releases](https://github.com/vladkens/twscrape/releases)
2. Update the pinned version in `pyproject.toml`
3. Re-run `pip install twscrape==<new_version>` and test with the verify script above
4. Deploy

---

## 3. LinkedIn — Playwright Session Cookie

LinkedIn extraction uses a single saved session cookie (no account pool needed
at startup scale). The session is captured once via a headed browser.

> **Legal note:** LinkedIn's Terms of Service restrict automated access.
> Use only for personal productivity purposes. Do not scale this to thousands
> of users without reviewing LinkedIn's API options.

### Capture LinkedIn session

Run this script **locally** (not in a Docker container) — you need a browser window:

```bash
# Install playwright
pip install playwright
playwright install chromium

# Run the session capture script
python -c "
import asyncio
from playwright.async_api import async_playwright

async def save_session():
    async with async_playwright() as p:
        # Launch in HEADED mode — you log in manually
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()

        await page.goto('https://www.linkedin.com/login')
        print('>>> Log in to LinkedIn in the browser window.')
        print('>>> Once logged in and you see the feed, press Enter here.')
        input()

        # Verify login was successful
        current_url = page.url
        if 'feed' in current_url or 'mynetwork' in current_url:
            await context.storage_state(path='/secrets/linkedin_session.json')
            print('LinkedIn session saved to /secrets/linkedin_session.json')
        else:
            print(f'Login not detected. Current URL: {current_url}')
            print('Try again — make sure you are on the LinkedIn feed page.')

        await browser.close()

asyncio.run(save_session())
"
```

### Verify the session

```bash
python -c "
import asyncio
from playwright.async_api import async_playwright

async def verify():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            storage_state='/secrets/linkedin_session.json'
        )
        page = await context.new_page()
        await page.goto('https://www.linkedin.com/feed/')

        if 'login' not in page.url:
            print('LinkedIn session is VALID.')
        else:
            print('LinkedIn session has EXPIRED. Re-run the setup script.')

        await browser.close()

asyncio.run(verify())
"
```

### Set environment variable

```bash
# In .env:
LINKEDIN_SESSION_FILE=/secrets/linkedin_session.json
```

### Session expiry
- LinkedIn sessions typically last **30–90 days**
- Add a **60-day calendar reminder** to refresh the session
- The health check endpoint `GET /internal/linkedin-session/status` checks session validity
- Sentry fires a `LinkedInSessionExpiredError` alert when the session expires in production
- To refresh: re-run the session capture script above and copy the new JSON to `/secrets/`

---

## 4. Secrets storage in production

Never store session files in version control. In production:

| Secret | Recommended storage |
|--------|---------------------|
| `instaloader_session_*` | Docker secrets / Kubernetes secret / Railway secret volume |
| `twscrape_accounts.db`  | Docker secrets / persistent encrypted volume |
| `linkedin_session.json` | Docker secrets / Kubernetes secret |
| `.env` credentials      | Railway env vars / Doppler / AWS Secrets Manager |

Mount all `/secrets/` files at the path specified by the environment variables.

---

## 5. Health check endpoints

After deployment, verify everything is working:

```bash
# Instagram account pool status
curl -H "Authorization: Bearer $INTERNAL_TOKEN" \
     https://api.cognivault.app/internal/instagram-pool/status

# LinkedIn session status
curl -H "Authorization: Bearer $INTERNAL_TOKEN" \
     https://api.cognivault.app/internal/linkedin-session/status
```

Expected healthy response:
```json
{
  "data": [
    {"username": "throwaway_1", "status": "active", "is_available": true, ...}
  ]
}
```
