# EffiHavex AI Engine

This development app requires a dedicated 32–256 character token in
`/config/worker.token`. The app starts on its own loopback interface.
For explicitly configured same-host private access, set `enable_private_tls`
and the literal private IPv4 address of Core in `same_host_peer`. Also
provide a dedicated `worker-cert.pem` and `worker-key.pem` in the same app
configuration directory. Use a certificate trusted by the Tier A client with
the chosen private IP address in its subject alternative names. Keep these
credentials separate from Home Assistant's credentials.

Extract the archive's `effihavex_engine` directory into the `local_apps`
folder on an isolated HA OS instance. Open **Settings > Apps > Install app**,
choose **Check for updates** from the app store menu, and install
**EffiHavex AI Engine** from **Local apps**. Supply the
token in this app's public configuration folder, then start the app.
Check the app log for the engine, API and wire schema versions and the
ready message. Restart the app after editing options or rotating credentials.

The default `workers` value is one. The worker validates higher settings
against the CPU capacity available inside the app. `log_level` defaults to
`INFO`. Worker HTTP payloads and credential headers stay out of logs.

The app publishes zero host ports and requests no Core API access.
The integration's local advisory workflow runs independently of the app.
Pairing via the integration UI, administrative ingress and watchdog
qualification are pending. The app runs on the CPU. `amd64` is the
development target. Supervisor installation and execution require validation.

The previous `effihavex_worker` slug identifies a separate app. Stop the old
development app before starting `effihavex_engine`. The new app uses its own
configuration folder and dedicated credentials. Keep a backup of the old app
and its settings to return to the previous version.

[Home Assistant local app installation](https://contributors.home-assistant.io/apps/first-app/)
