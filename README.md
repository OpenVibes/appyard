<p align="center">
  <img src="brand/appyard-icon.svg" width="104" height="104" alt="AppYard icon">
</p>

<h1 align="center">AppYard</h1>

<p align="center">
  <b>Every app you build, one tap away.</b><br>
  A private app store for your own Android apps, on your own server.<br>
  No developer account, no review, no cables.
</p>

<p align="center">
  <a href="https://appyard.servewell.site/"><b>Website</b></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#the-phone-app">Phone app</a> ·
  <a href="#publish-from-an-agent">Publish from an agent</a> ·
  <a href="#security">Security</a>
</p>

<p align="center"><a href="https://github.com/OpenVibes/appyard/releases/latest/download/AppYard_demo.mp4">Watch the 62-second launch film (MP4)</a></p>

<p align="center">
  <img src="docs/images/phone-home.jpg" width="31%" alt="The store's home on a phone: a banner, trending apps and Install buttons">
  <img src="docs/images/phone-app.jpg" width="31%" alt="An app's page on a phone: banner, ratings, size, version and screenshots">
  <img src="docs/images/phone-dark.jpg" width="31%" alt="The store's home in dark mode">
</p>

You build an app, and then you have to get it onto your phone: find the APK, copy it over, tap it in a file manager, and do it all again for the next version. AppYard is a store for exactly those apps. Publish a build from the browser or let your coding agent do it, and your phone shows the update.

## Features

- **Keeps every version.** Install the newest, go back to an older one, or run a beta channel beside the stable one.
- **Installs and updates on the phone.** A native store app checks in the background and tells you when something is new.
- **Looks like a store.** Banners, screenshots, top charts, categories, search, ratings and reviews, in light and dark.
- **Reads the APK for you.** Name, version, icon, permissions and signing key all come out of the file, vector icons included.
- **Guards your updates.** A build signed with another key is refused, and a version code is never used twice.
- **Decides who sees what.** Share an app with everyone, only admins, or chosen people. To anyone else it doesn't exist.
- **Forgives.** Deleted apps and versions wait 30 days, and most changes can be undone from Activity.

| | |
|---|---|
| ![The store's home page in a browser](docs/images/web-home.jpg) | ![An app's page in a browser, in dark mode](docs/images/web-app.jpg) |
| The same store in a browser | An app's page |
| ![The upload page refusing an APK signed with another key](docs/images/web-upload.jpg) | |
| Checked before anything is published | |

<sub>Screenshots show demo accounts; downloads and ratings are made up.</sub>

## Quick start

You need a Linux machine with Docker and Compose v2.

1. Get the code.

   ```bash
   git clone https://github.com/OpenVibes/appyard && cd appyard/server
   ```

2. Build it and start it.

   ```bash
   docker compose up -d --build
   ```

3. Open `http://<server>:8860` and make an account. The first one owns the store, and sign-up then closes.
4. Upload an APK. That's your first app.

Apps and the database live in the Docker volume `appyard_data`.

## Settings

Every setting is optional. Copy `server/.env.example` to `server/.env` to change one.

| Variable | Default | What it does |
|---|---|---|
| `APPYARD_PORT` | `8860` | The port it listens on |
| `APPYARD_BIND` | `0.0.0.0` | The address it listens on |
| `APPYARD_REGISTRATION` | `closed` | `open` lets anyone who can reach the server make an account |
| `APPYARD_MAX_APK_MB` | `300` | Largest APK accepted |
| `APPYARD_PUBLIC_URL` | the request's | Address put into upload links for agents |
| `APPYARD_TZ` | `UTC` | Time zone for `today`, `yesterday` and `changes` offsets |
| `NOTIFY_URL` | empty | Optional Pingdesk base URL for change alerts |
| `NOTIFY_KEY` | empty | Optional Pingdesk API key (`post` scope); off when empty |

## The phone app

A native app for Android 10 and later. **[Download the APK](https://github.com/OpenVibes/appyard/releases/latest/download/AppYard-android.apk)**, install it, enter your server's address and sign in. Upload the same file to your own AppYard, and each later version you upload arrives as an update.

Or build it with your own key, on a Mac with JDK 21 and the Android SDK:

```bash
cd android && ./make-key.sh
```

```bash
./build.sh release
```

The first makes your signing key. Keep a copy of it, because every update needs the same one. The APK lands in `android/dist/`. Upload it to your own AppYard, open the store in your phone's browser and install it; from then on it updates itself like any other app. Stay with one or the other: Android won't update an app with a version signed by a different key.

Android asks you to confirm the first install of each app, and Play Protect may add a prompt of its own. Install several at once and they take turns.

## Publish from an agent

AppYard has an MCP server at `/mcp`. Make a key under **Account**, which also shows the ready-made command for Claude Code:

```bash
claude mcp add --scope user --transport http appyard http://<server>:8860/mcp --header "Authorization: Bearer ayk_…"
```

Then say "publish this build to AppYard". The agent asks for a one-time upload link, sends the APK with `curl`, writes the release notes and can fill in the listing, banner and screenshots. A public `https` link, such as a GitHub release, works too.

To see what happened in a time range, call `changes` (or `GET /api/v1/changes`) with words such as `yesterday` or `last 7 days`; `list_apps`, `list_versions` and `list_downloads` also accept `from` and `to` (and `by` on apps and versions), accounts see only apps they are allowed to see, phone installs are recorded as quiet lines, and removed apps or versions stay in `changes` for 30 days (see [docs/CHANGES.md](docs/CHANGES.md)). With `NOTIFY_URL` and `NOTIFY_KEY` set, AppYard posts `info` alerts to Pingdesk: `appyard.version.created`, `appyard.version.updated`, `appyard.version.hidden`, `appyard.version.restored`, `appyard.version.deleted`, `appyard.app.updated`, `appyard.app.deleted`, `appyard.app.restored`. None require an agent.

## Security

- It speaks plain HTTP, so keep it on a private network such as Tailscale or WireGuard, never open to the internet.
- Passwords are hashed with scrypt. Sessions (`ays_`) and API keys (`ayk_`) are stored only as hashes, and a key can be read-only.
- Download links are signed and last 12 hours; upload links work once and last 15 minutes.
- No telemetry. The server only fetches something when you publish from a link, and it refuses links to private addresses.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[test]" && .venv/bin/pytest
```

`scripts/demo-server.sh` runs a throwaway store with made-up apps on `127.0.0.1:8851`, and `scripts/shoot.py` takes screenshots of it. `server/deploy.sh <ssh-host>` copies the project to a server, runs the tests in the image and restarts only if they pass.

```
appyard/            the server (FastAPI, SQLite) and its MCP tools
appyard/web/        the web app: plain ES modules, no build step
android/            the store app (Kotlin, Jetpack Compose)
server/             Dockerfile, Compose file, deploy script
tests/              pytest, with test APKs signed by throwaway keys
```

## License

[MIT](LICENSE)
