# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Changed

- Verified with UniFi OS 6.1.13 and UniFi Network 11.1.69.

## [0.4.1]

### Fixed

- **A console that cannot be reached is reported in readable text.** With a
  pinned certificate the reason shown for a failed set-up or update contained
  the description of an internal Python object. It now names the host, the port
  and the cause.

### Changed

- Verified with UniFi OS 6.1.12 and UniFi Network 11.1.69.

## [0.4.0]

### Added

- **Speedtest for each WAN.** Every WAN uplink gets its own download, upload,
  ping and last-run sensors, so testing one WAN no longer hides the result of
  the other. They do not appear for a WAN that has no recorded test, or when the
  gateway does not provide a speedtest history. The gateway-wide speedtest
  sensors are unchanged. `status` in the command line and the MCP tool reports
  each WAN's last run too.
- **SFP optics.** Rx and Tx optical power, module temperature, and module
  voltage and current (the last two disabled by default) for each SFP+ port.
  A sensor appears only when the gateway reports that value; DAC and copper
  modules have no optics. `status` in the command line and the MCP tool reports
  the readings too.
- **WAN IPv6 addresses.** A global and a link-local address sensor for each WAN
  uplink, both disabled by default. A sensor appears only when the gateway
  reports that address. Diagnostics redact both, and the command line and MCP
  tool leave addresses out. The delegated IPv6 prefix is not shown.

## [0.3.3]

### Fixed

- The uptime sensors of the gateway and its WAN links no longer record a new
  time on most polls. The boot time now stays the same until the gateway
  restarts or the link reconnects. The gateway refreshes its uptime only in
  steps of about 30 s, so readings up to a minute apart count as the same boot.
- The console's backup sensors are removed when an entry is changed from a
  local account to an API key. The schedule is only offered to a local account,
  so they stayed on the device page as unavailable.

## [0.3.2]

### Fixed

- The gateway's device card now follows a console update. The firmware version
  was read once, when the device was created, so after an update it kept showing
  the old version until the integration was reloaded.

## [0.3.1]

### Fixed

- Home Assistant 2026.12 logs that the integration uses `DeviceInfo` as a
  dictionary, which stops working in Home Assistant 2027.12. Each device is now
  described once, when it is created. The devices and how they are linked to the
  gateway are unchanged.

## [0.3.0]

### Added

- **Console backup.** With a local account, a *Console auto-backup* binary sensor
  and a *Console backup frequency* sensor show the console's own automatic backup
  (Settings → Control Plane → Backups), read every ten minutes and shown as
  unavailable when it could not be read for 30 minutes. With an API key
  the console does not report it, and these entities are not created.
- **Gateway events.** Where the UniFi Network application serves its system log,
  a *Gateway event* entity fires once for every new entry: internet and WAN,
  security, admin activity, power, UniFi devices, software updates, Ethernet
  ports and VPN, with the event, severity, title and message. Client connections
  and roams are left out, and entries from before Home Assistant started are not
  replayed. The log is read with a search request that changes nothing on the
  gateway.
- **Packet loss per WAN.** Where the UniFi Network application serves its site
  dashboard, every WAN gets a *Packet loss* sensor and a *Peak latency* sensor
  (disabled by default) for the last complete five-minute interval the gateway
  measured. Firmware without the dashboard simply does not get them.
- **IPS rules missing and threats detected.** From the same dashboard: a problem
  sensor that turns on when threat detection is enabled, no rule-set update is
  in progress and no rule is loaded, and a sensor with the threats detected in
  the last hour.
- **Which WAN the last speedtest measured.** UniFi Network 10.6 and later can run
  a speedtest on any WAN, not only the active one. A new diagnostic sensor,
  *Speedtest WAN*, names the uplink the last result belongs to; it is unknown on
  firmware that does not report it.
- **Threat-detection rule set.** Two diagnostic sensors, *IPS rules* and *IPS
  signatures updated*, show how many IDS/IPS rules the gateway has loaded and
  when the rule set was last updated.
- **Integration categories for the Home Assistant Marketplace.** The manifest
  declares `computers_network.routers_network` and
  `computers_network.monitoring`, so the integration is listed with gateways and
  monitoring tools.

### Changed

- **Only the device read asks for credentials.** When the gateway refuses the
  credential on a supplementary read (health, controller info, dashboard) after
  the device read accepted it, those entities show unknown instead of Home
  Assistant asking to re-authenticate.
- **No update entities, by design.** The gateway firmware update is an `update`
  entity of the official `unifi` integration, which also installs it; for the
  Network application the console reports only that an update exists, not its
  version. The README says so under *Known limitations*.
- **Installation and removal describe the Home Assistant Marketplace.** From
  Home Assistant 2026.11 the integration is installed and uninstalled under
  Settings → Marketplace; the HACS steps remain for earlier releases.
- **Follows the Home Assistant 2026.11 contract for setting up and unloading.**
  On Home Assistant 2026.11 and later, setup and unload signal success the new
  way, and a failed unload is raised with its reason instead of returned as
  false. Home Assistant still accepts the old form from custom integrations, so
  nothing changes in use today; this follows the contract before that ends.
  Releases down to 2025.3 keep the form they require.
- **Verified on UniFi OS 6.0.17 and UniFi Network 11.0.102.** Network 11 moved
  to a new database and statistics engine and cleared the statistics history.
  Every field the integration reads is still reported, with the same meaning,
  so no change is needed when the gateway updates.
- **Verified on UniFi Network 11.0.104.**
- **README.** States that the integration is in the HACS default list, shows
  the device page (a picture and an animated walkthrough with example data) and
  links the companion UniFi UNAS integration.
- **Build and tests.** The development `uv.lock`, which nothing installed
  from, is removed; the CI tools are installed from hash-locked
  requirements and every workflow is held to the same rules; the library test
  suite refuses any network connection except loopback and pins the asyncio
  fixture loop scope; a refused login is tested against a port no test server
  can take; the integration is tested with Home Assistant's own test harness;
  pull requests get a product-focused template. None of this changes the
  installed integration.

### Fixed

- **Speedtest sensors after a gateway restart.** The gateway forgets its last
  speedtest when it restarts and reports zero throughput and ping with it. The
  download, upload and ping sensors showed those zeros as measurements of
  0 Mbit/s, which skewed long-term statistics; they now stay unknown until a
  speedtest has run, like the *Last speedtest* sensor.

## [0.2.5]

### Fixed

- **Sub-devices stay linked to the gateway on the next Home Assistant.** Whether
  the running Home Assistant takes `via_device_id` was read from an attribute of
  the typed dictionary that `DeviceInfo` is today. Home Assistant 2026.11 turns
  `DeviceInfo` into a dataclass and keeps that attribute only in a compatibility
  layer it plans to deprecate; once gone, the check would silently have said
  "no" and sent the removed `via_device` key instead. It now asks the field
  annotations, which both forms carry.

## [0.2.4]

### Fixed

- **A connection failure always says what went wrong.** A request that timed
  out was reported with an empty message — Home Assistant logged
  `Error fetching unifi_gateway_rest data:` with nothing after the colon — so a
  timeout could not be told apart from any other failure. A failure that
  carries no text of its own is now named by its type, and a failed request
  names the request: `GET /proxy/network/api/s/default/stat/device:
  TimeoutError`. The same applies to reading the certificate and to the
  session login.
- **A console that cannot be reached during sign-in no longer asks for the
  password again.** With a local-account login, a refused connection, a reset, a
  redirect to the console's web UI, a request timeout, a rate limit or a proxy
  error while the console boots was reported as an authentication failure, so
  Home Assistant started a re-authentication flow for credentials that were
  never wrong; a sign-in that hung was not bounded by the request timeout at
  all. The sign-in now runs under the same timeout as every other request, any
  network failure during it leaves the entities unavailable and is retried, and
  only the console rejecting the credentials asks for them again. A re-login
  after an expired session is bounded the same way. Setting up or reconfiguring
  the integration reports such a failure as "cannot connect" instead of "invalid
  authentication".

## [0.2.3]

### Fixed

- **Reconfiguring, re-authenticating or accepting a certificate sets the entry
  up once, not twice.** The integration reloads an entry from its update
  listener whenever the entry changes, and these three paths also asked Home
  Assistant for a reload of their own, so every such change ran setup twice —
  visible as each startup log line appearing twice. Home Assistant reports this
  combination as breaking in 2026.12, but the first reload removed the listener
  before that check ran, so the warning never appeared. The listener is now the
  only reload of a changed, loaded entry; a separate reload happens only where
  the listener cannot fire — a re-authentication that confirms the credentials
  already stored, or an entry that failed setup and is not loaded.

## [0.2.2]

### Removed

- **The "Speedtest in progress" binary sensor.** It could never report anything
  but *off*. The gateway's health data carries the outcome of the last speedtest
  — `Idle` before the first run, `Success` after one — and no in-flight value:
  on a UCG-Fiber (UniFi OS 5.1.33, Network 10.6.101) the health snapshot does not
  advance at all while a run is in flight, jumping straight from the previous
  result to the new one. A run also finishes in under twenty seconds, which is
  shorter than the fastest polling this integration offers, so even a gateway
  that did publish the state could not be observed publishing it. The sensor is
  removed from the entity registry on upgrade rather than left behind
  permanently unavailable; the last-run, download, upload and ping sensors are
  unaffected, and so is the **Run speedtest** control.

## [0.2.1]

### Fixed

- **A reconfigure that cannot reach the gateway stays in reconfigure.** The form
  it came back with was labelled as first-time setup, and the resubmission was
  routed through the other flow's step — harmless only while the two happen to
  be symmetric.

- **A control button pressed during a certificate mismatch now says so.** It
  reported "could not reach the gateway", which sends the user to check cables
  and credentials while the truth is that something answered and was refused —
  and while a repair is already waiting with both fingerprints. The mismatch has
  its own message pointing at that repair.

- **Turning controls off now removes their buttons instead of leaving them
  behind.** The button platform already declined to create them, which is enough
  for an entry that never had controls — but a registry entry outlives the
  platform that stopped providing it, so anyone who had switched controls on was
  left with a Run speedtest and a Restart button that stayed on the device page
  and in every dashboard naming them, permanently unavailable. Switching controls
  back on recreates them.

## [0.2.0]

### Added

- **The gateway's certificate is trusted on first use instead of ignored.** A
  UniFi OS console serves a self-signed certificate, so CA verification cannot
  succeed against one and the previous answer was to verify nothing — which also
  gave up any assurance that the host answering was the gateway. Setup now reads
  the certificate, shows its SHA-256 fingerprint for you to compare with the
  console's own screen, and accepts only that certificate afterwards. The check
  runs immediately after the TLS handshake and before the request is written, so
  credentials never reach an impostor. CA verification and "accept anything"
  remain available as explicit choices.

  Trust on first use assumes the first contact was not intercepted; it is **not**
  equivalent to a certificate signed by a public authority. That is why the
  fingerprint is displayed rather than adopted silently.

- **A changed certificate raises a repair, not a request for your password.** It
  shows both the pinned and the served fingerprint and lets you accept the new
  one; what gets pinned is only ever the value that was on screen, re-read and
  compared at the moment you confirm. The repair is withdrawn on its own once the
  gateway answers correctly again. A reissued certificate and an impersonated one
  are indistinguishable from here, so neither is assumed.

- **`unifi-gateway fingerprint`** prints the certificate's SHA-256, so the value
  you are told to compare can be obtained without a browser. For the CLI and MCP
  server, `UNIFI_GW_CERT_FINGERPRINT` pins one certificate and
  `UNIFI_GW_VERIFY_SSL` verifies against the CA store; with neither set these
  developer tools stay **unverified**, as before. `UNIFI_GW_PORT` overrides 443.

- **Command-line failures are reported on stderr, and named rather than traced.**
  The documented way to pin a fingerprint is
  `export UNIFI_GW_CERT_FINGERPRINT=$(unifi-gateway fingerprint)`, and that idiom
  captures stdout and always exits 0 — so an error printed to stdout would be
  exported and then pinned. Unreachable gateways and unusable `UNIFI_GW_*` values
  now print one line to stderr and exit 1, for every command.

### Changed

- **Existing configurations keep working, unchanged.** An entry created before
  this release still verifies nothing, deliberately: pinning whatever the gateway
  happened to serve during an upgrade would record a certificate nobody looked
  at. A repair notification offers the one-time step, with the fingerprint shown;
  it can be dismissed.

- **The type-check gate reads its own configuration.** CI ran `mypy --strict
  src/aiounifigw`, and an explicit path overrides the `files =` list in
  `pyproject.toml` — so widening the configured scope changed nothing about what
  was actually checked. The path argument is gone and `scripts/` is now in that
  list: measured on a deliberately broken script, the old command exits 0 and the
  new one exits 1.

- **The oldest supported Home Assistant is tested, not just claimed.** The
  integration suite now runs against two cores: the floor declared in `hacs.json`
  and the newest release. The floor is read from that file in CI, so the version
  advertised and the version proved cannot drift apart, and the matching test
  harness is resolved from its own metadata rather than from a list kept by hand.

- **Integration coverage is a build gate**, set to the level measured on this code
  rather than a target, and compared against the real figure — coverage rounds
  before comparing by default, which lets a threshold pass on a project that has
  not reached it.

### Fixed

- **The version is read from the integration manifest.** It had been stated in
  three files that drifted apart — `0.1.7` in the manifest, `0.1.6` in the package
  metadata, `0.1.3` in the library — against a released `v0.1.7`. The manifest is
  what Home Assistant and HACS show and what a release tag is cut from, so the
  package version is derived from it and a release changes one line. The library's
  `__version__` is deleted rather than corrected: nothing read it, no documentation
  mentioned it, and the package is not published — a copy that could only drift.

### Changed

- **The optional MCP server targets mcp 2.x.** `FastMCP` was renamed to
  `MCPServer` and moved from `mcp.server.fastmcp` to `mcp.server.mcpserver`; the
  old import path now raises with a pointer to the migration guide. The `mcp`
  extra therefore requires `>=2`, replacing the `>=1.28,<2` pin and closing the
  work it deferred. No upper bound: a ceiling turns an incompatible major into
  silence, where an unpinned install turns it into a red build naming the break. The Home Assistant integration is unaffected: the MCP
  module is not part of the vendored client it ships.

## [0.1.7]

### Changed

- **Sub-devices are attached to the hub by device-registry id, not by identifiers.**
  Home Assistant 2026.8 replaced `DeviceInfo(via_device=…)` with `via_device_id` and
  removes the old key in **2027.8**; until then core logs a warning naming this
  integration every time a device is created that way — 18 of them in one run of the
  integration test-suite (core de-duplicates per call site, so a running Home
  Assistant shows the line rather than the count). `async_setup_entry`
  now registers the hub device before the platforms load, so a hub id exists to point
  at, and every WAN / SFP sub-device carries it.

  **No new minimum Home Assistant version.** Which spelling to send is asked of
  `DeviceInfo` itself rather than of a version number, so the 2025.3 floor is
  unchanged and nothing needs revisiting when the old key is finally removed. The
  hub device definition also lives in one place now, shared by the hub entities and
  by setup, instead of being written twice.

## [0.1.6]

### Fixed

- **The `ha` extra is resolvable again across the declared Python range.** It pulls
  a Home Assistant test harness that requires **Python 3.14.2**, while the library
  itself supports 3.12+, and the dependency carried no marker saying so. `pip` never
  noticed — it resolves for the one interpreter it runs on — but a universal resolver
  (`uv`) correctly reported the whole project as unsatisfiable, so `uv run` failed in
  a checkout. The requirement now carries
  `; python_full_version >= '3.14.2'`, which states that fact once.

### Documentation

- **README, *Data updates*:** "an authentication failure triggers re-authentication"
  no longer describes what the code does. It now says what actually counts as one —
  only a 401 that survives a re-login — and that a booting/updating console is
  treated as unavailable and retried.
- **README, *Troubleshooting*:** an entry for the symptom itself, "it keeps asking to
  re-authenticate but the credential still works", naming the version that fixes it
  and the entry reload that clears the stale repair.
- **docs/API.md:** a new *Responses that are not the API* section recording what the
  console answers while the application behind the proxy is down, and why redirects
  are not followed.
- The **quality-scale badge** now reads *self-reported*. `quality_scale` was dropped
  from the manifest in 0.1.5 precisely because it reads as an official rating; a
  badge claiming the same thing was the same claim in another place.

## [0.1.5]

### Fixed

- **The integration no longer loses authorization on its own.** The transport
  classified two non-authorization conditions as auth failures, and the coordinator
  turns any auth failure into `ConfigEntryAuthFailed` — which Home Assistant treats
  as terminal: polling stops and the entry waits for a manual re-authentication that
  never becomes necessary, because the credential was valid the whole time.
  - A **2xx carrying the console's web UI instead of JSON** was reported as
    "session may have expired". It means the console is not serving the API — it is
    booting, updating or restarting. It is now a retryable `GwApiError`. A
    session-based login still gets its one re-login attempt first, since the body
    may genuinely be a login shell.
  - **Redirects are no longer followed.** `aiohttp` follows them by default, and the
    UniFi OS proxy answers API paths with `302 → /manage` whenever the Network
    application is down; following that turned it into a `200 text/html` that was
    indistinguishable from an expired session. Redirects now surface as a
    `GwApiError` naming the target, so the cause is visible in the log.

  Measured on a live UCG-Fiber: the API key Home Assistant had marked as expired
  answered `200 application/json` on `stat/device` and `stat/health`, while a
  deliberately wrong key and no key both returned 401.

## [0.1.4]

Addresses the HACS review of
[hacs/default#9244](https://github.com/hacs/default/pull/9244).

### Fixed

- **A transient API error during setup no longer breaks the entry permanently.**
  `async_setup_entry` caught only `GwAuthError` and `GwConnectionError`; a
  `GwApiError` — raised on any non-2xx status, and when `/stat/device` carries no
  gateway — propagated and left the config entry in a failed state Home Assistant
  never retries. A console that is still booting, or a reverse proxy answering
  502/503, needed a manual reload. It now raises `ConfigEntryNotReady`, matching
  what the coordinator already did at runtime.

### Added

- **Speedtest in progress** binary sensor (diagnostic). The `Speedtest.in_progress`
  fact existed in the client model and was documented in the README, but no entity
  ever read it.

### Changed

- **Minimum Home Assistant lowered from 2026.6.0 to 2025.3.0.** The floor was far
  above what the code needs and hid the integration from everyone on an older
  release. 2025.3.0 is the release that introduced `AddConfigEntryEntitiesCallback`,
  the newest core API in use — measured against the Home Assistant sources, not
  assumed.
- **`quality_scale` removed from the manifest.** It is a Home Assistant core field,
  is not evaluated for custom integrations, and read as an official rating.
- **`mcp` extra pinned to `<2`.** The optional MCP server targets the v1 API;
  mcp 2.x renamed `FastMCP` to `MCPServer`, which broke the unpinned install.
  Migrating to the 2.x API is separate work.
- `DeviceInfo(via_device=…)` on the WAN / SFP sub-devices carries a typing
  suppression: the key left the TypedDict in 2026.8 in favour of `via_device_id`
  (a device-registry id this code does not hold at construction time). It stays
  functional until 2027.8 and is the only form that also works on the 2025.3 floor.

## [0.1.3]

### Added

- **Configurable polling interval** in the integration Options (15–3600 s,
  default 30) — previously fixed at 30 s.
- **Guest** and **IoT** client-count sensors (from the WLAN health subsystem).
  Diagnostic and disabled by default.

## [0.1.2]

### Added

- **Per-WAN data counters:** *Total downloaded* / *Total uploaded* sensors on
  each WAN uplink (cumulative bytes, `total_increasing`) — a building block for
  data-usage tracking / metered connections. Diagnostic and disabled by default.

## [0.1.1]

### Changed

- **SFP+ ports:** every physical SFP/SFP+ port is now surfaced as a sub-device
  (previously only ports with a module inserted were shown). An empty cage
  reports *module present = off*; vendor/part populate only when a module is
  present. The UCG-Fiber now shows both of its SFP+ ports.

## [0.1.0]

Initial release. Non-invasive, read-only-by-default Home Assistant integration
for UniFi OS gateways, verified on the UCG-Fiber.

### Added

- **Console (hub) entities:** CPU / memory utilization, load averages, per-sensor
  temperatures, uptime, storage usage, client counts, ISP name / ASN, internet
  latency, Network application version; binary sensors for internet, online,
  overheating, WAN failover, firmware-update-available and site-to-site VPN.
- **ISP speedtest:** download / upload / ping / last-run sensors, an in-progress
  binary sensor, and an opt-in **Run speedtest** button.
- **Per-WAN sub-devices:** link up, active uplink, IP, latency, availability,
  uptime, link speed, download/upload throughput, media.
- **Per-SFP+ sub-devices** (capability-gated): module present and module-problem
  (Rx-LOS / Tx-fault). Optical DDM is not reported by UCG-Fiber firmware.
- **Opt-in controls:** Run speedtest and Restart buttons (require write-capable
  auth; off by default).
- Config flow with API-key or local-account auth, site selection, TLS toggle,
  reauth and reconfigure flows; diagnostics with credential/MAC/WAN-IP redaction.
- Standalone `aiounifigw` async client (vendored into the integration; zero
  runtime PyPI dependency), targeting the platinum quality scale.
