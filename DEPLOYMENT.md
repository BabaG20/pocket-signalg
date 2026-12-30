# PocketSignalG Deployment & Android APK Guide

## 1. Local Backend + Dashboard

### Requirements
- Python 3.11+ (tested on Python 3.12)
- `cryptography` (for encrypted server-side credential vault)
- `playwright` (only needed on the PC running the read-only Pocket Option browser bridge)

```bash
pip install -r requirements.txt
cp .env.example .env
python3 server.py
```

Open `http://127.0.0.1:8765` directly — **no login screen is required**.

### Connect Primary Pocket Option SSID WebSocket (Encrypted Server-Side)
1. Open the dashboard **⚙ Settings** modal (or call `POST /api/ws/ssid` directly).
2. Paste your authorized Pocket Option session (`SSID` or `42["auth",{...}]` frame) and click **Save & Connect**.
   - The SSID is encrypted immediately with Fernet inside the backend vault (`.vault.enc`) and **never** stored in the browser, Android APK, logs, or GitHub.
   - To supply it via environment variable on a server instead, set `POCKETSIGNALG_SSID` and `POCKETSIGNALG_WS_URL`.
3. Once live ticks/candles arrive, verify price accuracy against your actual Pocket Option chart using **Verify Incoming Price vs Pocket Option Chart** (or `POST /api/ws/verify-chart`).
   - Only after verification passes does the status promote to `STREAMING_VERIFIED`.
   - If the SSID expires, auto-trading stops immediately and the dashboard displays an `AUTH EXPIRED` alert requesting a fresh authorized session.

### Optional Read-Only Playwright Browser Bridge (Fallback)
```bash
python3 pocketoption_browser.py
```

> **Security notice:** Cookies, tokens, SSIDs, and raw frames are redacted and never logged. Do **not** enable `LIVE` trading until incoming feed accuracy is verified against the Pocket Option chart and 200+ live DEMO trades are completed.

## 2. Cloud / Docker Deployment

```bash
cp .env.example .env
# Generate strong random keys:
#   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
#   python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# Set POCKETSIGNALG_API_KEY and POCKETSIGNALG_VAULT_KEY inside .env
docker compose up --build -d
```

Health check:
```bash
curl http://localhost:8765/api/health
```

For managed PostgreSQL cloud databases, apply `schema_postgres.sql`.

### LIVE Mode Safety Lock
- `POCKETSIGNALG_ENABLE_LIVE=false` is enforced by default.
- LIVE execution additionally requires explicit user confirmation **and** a configured broker-authorized endpoint (`POCKETSIGNALG_AUTHORIZED_BROKER_ENDPOINT`).
- PocketSignalG never performs unauthorized DOM automation for live orders.

## 3. Android APK Installation

### Build from Source
```bash
cd android
echo "sdk.dir=/path/to/android-sdk" > local.properties
gradle assembleDebug
```
Output APK: `android/app/build/outputs/apk/debug/app-debug.apk`

### Install on Device / Emulator
```bash
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
```
Or copy `app-debug.apk` to your Android phone (Android 8.0+ / API 26+), enable **Install unknown apps** for your file manager, and install.

### Connect APK to Your Backend
1. Open **PocketSignalG** — it launches directly into the institutional trading dashboard (no login).
2. Tap the **⚙ Settings** gear icon in the top-right header.
3. Enter your backend URL:
   - Android emulator reaching host PC: `http://10.0.2.2:8765`
   - Physical phone on same Wi-Fi: `http://<YOUR_PC_LAN_IP>:8765`
   - Cloud backend: `https://your-pocketsignalg-domain`
4. Enter `POCKETSIGNALG_API_KEY` only if configured on your cloud server.
5. **Never** enter broker passwords or SSIDs into the APK.
