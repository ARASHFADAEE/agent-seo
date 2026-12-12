# VPS Deploy — Google SERP (Playwright)

جستجو فقط از **گوگل وب** است (نه Bing). روی VPS با Chromium headless صفحهٔ نتایج گوگل خوانده می‌شود.

## پیش‌نیاز

- Docker + Docker Compose
- دامنه یا IP عمومی
- حداقل ~1–2 GB RAM برای Chromium
- برای captcha: یک‌بار حل دستی (headed) + پروفایل پایدار

## ۱) کلون و env

```bash
git clone <YOUR_REPO_URL> agent-seo
cd agent-seo
cp .env.example .env
```

```env
SEARCH_PROVIDER=playwright
PLAYWRIGHT_ENABLED=true
PLAYWRIGHT_ENGINE=google
PLAYWRIGHT_USER_DATA_DIR=./data/pw-profile
CRAWL_PROVIDER=http
CORS_ORIGINS=https://YOUR-UI-DOMAIN,http://127.0.0.1:5173
```

## ۲) بالا آوردن

```bash
docker compose up -d --build
curl -s http://127.0.0.1:8000/health
```

باید `playwright_import_ok: true` و `playwright_engine: google` باشد.

## ۳) تست

```bash
docker compose exec api python -m scripts.test_playwright_search "آوسبیلدونگ پرستاری آلمان"
```

`source` نتایج باید `playwright_google` باشد.

## ۴) اگر captcha آمد / روی مک پنجره باز نمی‌شود

روی مک با `PLAYWRIGHT_CHANNEL=chrome` و `PLAYWRIGHT_HEADLESS=true` آیکون Dock می‌پرد ولی پنجره نیست
(Chrome با `--headless --no-startup-window` لانچ می‌شود). این باگ نصب نیست.

برای دیدن پنجره و حل captcha:

```env
PLAYWRIGHT_HEADLESS=false
PLAYWRIGHT_CHANNEL=chrome
PLAYWRIGHT_USER_DATA_DIR=./data/pw-profile
```

۱. یک سرچ بزن — پنجرهٔ Chrome باز می‌شود؛ تا ۱۲۰ ثانیه برای حل captcha صبر می‌کند.  
۲. کوکی در `pw-profile` می‌ماند.  
۳. بعداً روی VPS می‌توانی `PLAYWRIGHT_HEADLESS=true` بگذاری با همان پروفایل.

## پروکسی فقط برای سرچ انگلیسی

اگر سرور ایران است، برای SERP انگلیسی یک SOCKS/HTTP خارج ست کن:

```env
PLAYWRIGHT_PROXY_EN=socks5://user:pass@host:443
PLAYWRIGHT_USER_DATA_DIR_EN=./data/pw-profile-en
```

- `search_fa` → مستقیم (بدون پروکسی)
- `search_en` → فقط از `PLAYWRIGHT_PROXY_EN`

## Cascade (`SEARCH_PROVIDER=auto`)

1. Google CSE (اگر کلید معتبر باشد)
2. **Playwright → Google web**
3. SearXNG / DuckDuckGo HTTP / RSS / Wiki (فقط fallback)

روی VPS معمولاً `SEARCH_PROVIDER=playwright` کافی است.
