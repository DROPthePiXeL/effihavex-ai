# Manual compute app validation

The package checker validated the manifest policy and imports in the
generated app layout. The workspace's Docker daemon was unreachable.
The app still needs an isolated amd64 HA OS installation test.

1. Generate the archives, verify their checksums and create a backup of the
   isolated instance. Install the native integration from its own ZIP.
2. Extract the `effihavex_engine` directory under the test Supervisor's
   `local_apps` folder. Go to **Settings > Apps > Install app**, select
   **Check for updates** from the menu and install the app from **Local apps**.
3. Give this app a dedicated test `worker.token` in its app config directory.
   Start with loopback networking, one worker and INFO logs. Verify the app
   starts, reports the engine/API/schema and stops cleanly.
4. Confirm the app has only its dedicated app config and private data
   mounts, respects protection mode, and publishes zero ports. Verify the
   isolation properties on the actual Supervisor and host.
5. To test same-host TLS, use test credentials and configure the expected
   private Core peer. Verify authenticated health and an analytic job.
   Check rejection for an invalid credential and confirm a stopped app
   leaves Home Assistant and the native advisory panel available.
6. Record Core, OS, Supervisor, CPU, peak memory and app stage, and
   record the logs and results. Exercise backup and restore on the same
   isolated instance before qualifying the app on the reference N100.

For the app's configuration and migration from the earlier app identity,
see [the app documentation](../../deploy/home-assistant/effihavex_engine/DOCS.md).
[Home Assistant app testing](https://contributors.home-assistant.io/apps/guides/testing/) · [Local app installation](https://contributors.home-assistant.io/apps/first-app/)
