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

To ingest verified live candles from your logged-in Pocket Option chart (on a desktop with Edge/Chromium):

```bash
python3 pocketoption_browser.py
```

> **Security notice:** `pocketoption_browser.py` only reads market frames in memory and sends validated OHLC candles to loopback `/api/bridge/ingest` authenticated with `.bridge-key`. Cookies, tokens, SSIDs, and raw frames are never logged.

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
