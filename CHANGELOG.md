# Changelog

## 0.18.0 — 2026-05-15

### Changed — refresh button uses `sync_project` (§ 17b)

- Migrated `do_refresh` from `request_sync` (now an alias for the
  commit-only `commit_project`) to `sync_project`. Per the client
  contract § 17b (client 0.43.0+) `commit_project` is commit-only
  and never pulls or pushes — the wrong call for a read-only
  viewer that wants remote updates. `sync_project` is the user-
  gestured RPC: synchronous, returns `Result` directly, does
  commit + push + pull under one project lock, and retries
  transient transport failures internally (peers don't see
  `JOB_INTERRUPTED` on this path per § 15). `sync_project` blocks
  on the network, so it runs on a worker thread and posts the
  result back via `Clock`, matching the pattern `select_project`
  already used.
- Removed the old async job-polling machinery: `_sync_job_id`
  StringProperty, `_sync_deadline` / `_sync_started` /
  `_sync_retried` instance vars, `_poll_refresh_job` (the
  `Clock.schedule_interval` callback that polled the job state and
  handled the `JOB_INTERRUPTED` retry). Replaced by
  `_finish_refresh`, a one-shot UI-thread tail that runs the same
  § 17 routing on the synchronous `Result`.
- Drop now-unused imports `poll_job`, `request_sync`; add
  `sync_project`.

### Added — `WORK_OFFLINE_ENABLED` routing (§ 17, § 17b)

- New branch in `_finish_refresh`: when `sync_project` returns
  `S.WORK_OFFLINE_ENABLED` (user explicitly turned the daemon's
  work-offline toggle on, then tapped Sync), surface the
  translated status and route to the daemon settings UI via
  `open_server_ui()` so the user can flip the toggle off.
  Auto-sync paths never see this code — `commit_project` ignores
  the toggle entirely; only `sync_project` emits it.

## 0.17.0 — 2026-05-15

### Added — `on_resume` project-switch reconciliation (§ 14a)

- `ViewerApp.on_resume` now reads `last_project()` and compares
  it to the peer's currently-loaded `self.project.langcode`. When
  they differ — the user switched projects from elsewhere
  (the daemon settings UI's "Switch project" button since 0.41.x,
  or any future path that calls `daemon.set_last_langcode`) — the
  viewer reloads through a new `_load_project_by_langcode` helper
  (which `_auto_load_last_project` also now delegates to, so the
  on-load and on-resume paths share one implementation). Cheap
  in-memory RPC daemon-side; wrapped in try/except so a transient
  transport failure leaves the current view alone. Skips when no
  project is loaded (CLI-only mode, initial state) so a resume
  event doesn't trigger a daemon load before the normal load
  flow completes.

### Added — § 17 sync-result handling for new status codes

- **`DATA_LOSS_RISK` / `COMMIT_REPEATEDLY_FAILED`** are now
  surfaced via the existing error popup on every sync result
  (before any routing branch consumes the result). Per the
  client contract these MUST never be silenced — they signal
  "files written by a peer on this device aren't reaching git
  history", which is data-loss-class severity. The viewer is
  read-only and never commits itself, but the daemon retries
  stuck commits across peers; a viewer-triggered sync may carry
  a status reflecting a recorder-side failure on the shared
  project, and the user needs to be told to investigate before
  more files accumulate.
- **`CONTRIBUTOR_UNSET`** now routes user-initiated sync to the
  daemon settings UI via `open_server_ui()`, matching the § 17
  table. The status surfaces as "committer name not set —
  opening sync settings"; the daemon refuses commits until the
  name is set, so this is a real config gate even though the
  read-only viewer isn't blocked by it itself.

## 0.16.0 — 2026-05-14

### Added — CAWL prefetch progress indicator (§ 10)

- New 1 Hz `cawl_cache_status(langcode)` poll started from
  `_set_collab_ready` and rendered into a new `cache_status_text`
  StringProperty / header label. The daemon auto-fires
  `cawl.auto_prefetch` from `_touch_project` on every langcode-
  bound RPC (since client 0.41.21), so simply opening a project
  warms the suite-shared CAWL image cache; per the client
  contract (`azt_collab_client/CLIENT_INTEGRATION.md` § 10
  "Daemon-driven prefetch + progress indicator (required when
  prefetching)") the peer's obligation is the user-visible
  "don't disconnect" message while that warm runs. Polling logic:
  - Logs only on state change (no 1 Hz log spam).
  - Cancels the schedule once `cached >= total`.
  - Keeps polling while `offline` / `circuit_open` so the banner
    flips back to live progress automatically when the daemon's
    scheduler edge re-fires `auto_prefetch` (worst-case latency
    one `connectivity_poll_s`, ~30 s).
  - Pre-0.41.21 daemons return `cached == total == 0` (no flags);
    the indicator stays hidden.
- The viewer doesn't render CAWL images itself, but the cache is
  shared device-wide with the recorder and any future image-
  rendering peer, and the bandwidth-transparency rationale
  ("users naturally disconnect Wi-Fi between gestures") applies
  regardless. The indicator lives on a dedicated header line
  below the existing collab-status line, height-collapsed when
  empty so it disappears between project loads.

### Fixed — drop `contributor=''` from `request_sync` (§ 12)

- As of client 0.40.0 `request_sync` / `sync_project` no longer
  accept a `contributor` parameter; the daemon resolves the
  committer from its store at commit time. The viewer's two
  call sites (`do_refresh`, the `JOB_INTERRUPTED` retry branch)
  were still passing `contributor=''`, which raises `TypeError`
  against the current wrapper and broke the refresh button on
  every click. Drop the kwarg. If the daemon-side contributor is
  unset, the job runs and surfaces `S.CONTRIBUTOR_UNSET` through
  the normal `poll_job` result shape — same routing the existing
  result handler already understands.

### Changed — gate `prewarm()` on `ram_tier()` (§ 18)

- `ViewerApp.build()` now consults
  `azt_collab_client.lowpower.ram_tier()` and skips `prewarm()`
  on `'low'` tier (≤ 3 GB total RAM) per the client contract's
  low-power inventory ("Boot-time prewarm — yes — `totalMem` ≤
  3 GB → skip"). The prewarm-cost-vs-overlap-saving math
  inverts on budget devices; the bind happens lazily at first
  RPC instead. Skipped runs log `[boot] prewarm skipped —
  ram_tier=low` for harness diagnosis.

## 0.15.3 — 2026-05-14

### Fixed — exclude dev / build-time scripts from the APK

- `buildozer.spec.tmpl`: added `examples` to `source.exclude_dirs`
  and a new `source.exclude_patterns = generate_presplash.py,
  lift_test.py`. The build log was compiling these into
  `app/`:
  - `generate_presplash.py` — build-time only (its output, the
    presplash PNGs, is what the APK actually needs).
  - `lift_test.py` — one-line scratch import smoke.
  - `examples/{kill_recovery,non_kivy_pick,sister_app}.py` — the
    `examples/` symlink to `../azt-collab/examples/` carries
    sister-app smoke scripts that have no runtime role in the
    viewer APK.

## 0.15.0 — 2026-05-14

### Added — multi-density presplash + diagnostic logging (§ 18)

- `generate_presplash.py` now renders one variant per Android
  density bucket (ldpi 0.75× through xxxhdpi 4×) into
  `presplash_variants/drawable-<bucket>/presplash.png`, from a
  suite-wide mdpi baseline of 320×533 per the client contract
  (`azt_collab_client/CLIENT_INTEGRATION.md` § 18 — Multi-density
  assets). All layout dimensions (icon, fonts, paddings) are
  expressed in mdpi logical pixels and scaled per bucket so each
  variant is rendered natively at build time — Android picks the
  right one at install time, no on-device PIL-rescale during cold
  start.
- `buildozer.spec.tmpl` wires the six variants through
  `android.add_resources = ...`. The unqualified `presplash.png`
  (which the script also writes from the mdpi render) stays as
  the rare-fallback Android consults when no qualifier matches.
- `ViewerApp.build()` calls
  `azt_collab_client.lowpower.log_presplash_variant(tag='presplash')`
  after `prewarm()` so logcat carries a grep-able line like
  `[presplash] device densityDpi=420 (xxhdpi); native 960x1599
  source=480dpi (xxhdpi variant)` for verifying which bucket the
  resource resolver picked on a given device.

After regenerating the variants, expect `unzip -l <peer>.apk |
grep drawable-` to list exactly one `presplash.png` per declared
bucket, and a single `[presplash]` line at startup naming the
device's bucket.

## 0.14.2 — 2026-05-14

### Fixed — `android.add_src` points at canonical path, not symlink

- `buildozer.spec.tmpl` was setting
  `android.add_src = android/src/main/java`, which traverses the
  in-tree `android/ → ../azt-collab/android/` symlink. Per the
  client contract (`azt_collab_client/CLIENT_INTEGRATION.md` § 2),
  buildozer's `android.add_src` doesn't reliably follow symlinks
  across versions; the canonical filesystem path
  `../azt-collab/android/src/main/java` is required since client
  0.33.0 so the peer-side `AZTServiceConnector` actually compiles
  into the APK. Failure mode is silent: logcat shows
  `[android_cp] AZTServiceConnector.ensureBound failed:
  ClassNotFoundException` on every cold start, the bindService
  never lands, and the Android-15 freezer mitigation is dark.
  Block comments already documented the rule; only the value was
  off. Requires `buildozer android clean` before next build —
  cached dist trees don't repopulate `src/` on their own.

## 0.14.1 — 2026-05-12

### Removed — `_langcode_from_uri` peer-side fallback

- Drop the URI-parsing fallback that recovered a project langcode
  out of a picker-emitted `content://org.atoznback.aztcollab/…`
  path when the daemon didn't stamp `langcode` on the pick result.
  The fallback only fired against pre-0.14.2 daemons and violates
  the standing notice in `azt_collab_client/NOTES_TO_DAEMON.md`
  ("Daemon is now the *sole* authoritative source — no peer-side
  fallbacks"): project langcode is a daemon-owned field, and the
  peer must not guess at it. `_handle_pick` now reads
  `result.get('langcode')` only; if the daemon ever returns empty,
  `_collab_attach`'s URI branch surfaces the clear
  "opened LIFT via URI but no matching project" status, which is
  the prescribed "no silent empty" shape.

## 0.14.0 — 2026-05-12

### Added — prewarm in `App.build()` (client contract § 3, since 0.33.0)

- `ViewerApp.build()` now calls
  `azt_collab_client.ui.bootstrap.prewarm()` before laying out
  the root widget. Overlaps the daemon's lazy-spawn with the
  viewer's own Kivy init; idempotent and no-op on non-Android.
  Without it, peer cold-start serializes Kivy boot → daemon boot
  → first compat probe, which the contract's harness measures at
  ~600–1000 ms wait on a slow tablet; with prewarm the wait
  drops to ~50–60 ms.

### Added — refresh-in-place preserves the user's anchor (§ 11)

- New `_refresh_in_place` method. Snapshots the user's scroll
  position and active search query, re-parses the LIFT via
  `LiftAPI` (which re-opens through `LiftHandle` so the daemon's
  freshly-pulled bytes land), re-renders the entry list with the
  search re-applied, then restores scroll_y via a one-frame
  `Clock.schedule_once` so the RecycleView's new layout settles
  first. Both refresh entry points now use it:
  - `_poll_refresh_job` (after a successful `request_sync` →
    `S.PULLED` / `S.PUSHED` / `S.NOTHING_TO_COMMIT` etc.) — was
    calling `load_file`, which reset scroll to top and re-issued
    `list_projects()` via `_collab_attach`.
  - `do_refresh` no-project branch (when the viewer was opened
    with a CLI path and never attached a project) — was also
    calling `load_file`.
- Skips `_collab_attach` since the attached project hasn't
  changed; the contract calls re-issuing the picker / re-setting
  status text a navigation event, which sync isn't.

## 0.13.0 — 2026-05-11

### Predistribution rollup

- Minor bump tagging the 0.12.x line for a fresh build + release.
  No code changes vs. 0.12.2; the version stamps the rolled-up
  state so `release_apk.sh` can publish `aztviewer.apk` under
  tag `v0.13.0` for the bootstrap self-update path to find.
- Rolled-up scope since 0.12.0:
  - 0.12.0: Android `package.name` aligned to the suite "no
    separator" convention (`azt_viewer` → `aztviewer`);
    `peer_asset_filename` dropped from the bootstrap call so
    it auto-derives.
  - 0.12.1: User-initiated sync routes config-class failures
    per the client contract — `NOT_A_REPO`/`NO_REMOTE`/
    `AUTH_REQUIRED` open the daemon settings UI via
    `open_server_ui()`, `APP_NOT_INSTALLED`/`APP_SUSPENDED`/
    `REPO_NOT_AUTHORIZED` open the result's `url` param
    (Android `Intent.ACTION_VIEW` / desktop `webbrowser.open`).
  - 0.12.2: `AUTH_REFRESH_STALE` extracted before routing
    consumes the result and appended to every routing-branch
    status line, per the contract's hard rule on piggybacked
    deadline warnings.

## 0.12.2 — 2026-05-11

### Fixed — surface AUTH_REFRESH_STALE before routing consumes the result

The client contract was clarified (§ "Peer contract: routing on
sync results") to spell out that `AUTH_REFRESH_STALE` piggybacks
on the primary status code (`PUSHED + STALE`, `NOT_A_REPO +
STALE`, etc.) and MUST be surfaced **before** the routing
branches consume the result — otherwise the deadline warning
is silently dropped on the way to the sync-settings page. The
0.12.1 routing left exactly that bug: a sync that returned
`NOT_A_REPO + AUTH_REFRESH_STALE` would call `open_server_ui()`
and never tell the user their refresh token was broken.

`_poll_refresh_job` now extracts the `AUTH_REFRESH_STALE` status
up front via `translate_status(stale)` and appends it to every
routing-branch status line through a `_status_with_stale(primary)`
helper. Success-path / transient-error fall-through still uses
`translate_result(result)`, which already concatenates
`AUTH_REFRESH_STALE` into the rendered text — no double-render
on that path. `translate_status` added to the
`azt_collab_client` import block.

## 0.12.1 — 2026-05-11

### Added — route sync results per the client contract

The client contract § "Peer contract: routing on sync results"
codifies how user-initiated sync MUST respond to configuration-
class failures: route the user to the surface where the
problem can be fixed, rather than dropping a translated error
string into the status line and leaving them to figure out
what to tap. The viewer's `_poll_refresh_job` (the refresh-icon
path) now does this:

- **`S.NOT_A_REPO` / `S.NO_REMOTE`** → status line + `open_server_ui()`.
  The viewer has no internal publish-settings screen; the server
  APK's settings UI owns project remotes, so route there.
- **`S.AUTH_REQUIRED`** → status line + `open_server_ui()` (same
  surface; GitHub Connect lives there).
- **`S.APP_NOT_INSTALLED` / `S.APP_SUSPENDED` / `S.REPO_NOT_AUTHORIZED`**
  → if the result carries a `url` param (it does for these codes
  per the contract), open it directly via `_open_url` (Android
  `Intent.ACTION_VIEW` / desktop `webbrowser.open`). Fall back
  to `open_server_ui()` when the param is absent.
- **`S.SERVER_UNAVAILABLE` / `S.SERVER_ERROR` / `S.AUTH_REFRESH_STALE`**
  fall through to the existing translated-status-line path —
  the contract explicitly says NOT to route on these
  (transient daemon-down vs. a deadline-aware reauth nag whose
  text already names the next step).
- `S.JOB_INTERRUPTED` retry-once-silently behaviour from
  earlier releases is unchanged.

New helpers: `_result_param(result, key)` walks
`result.statuses[*].params` for the named key (the contract's
example uses `result.first_param('url')`; the Result class
itself doesn't expose that accessor, so we walk the list
ourselves), and `_open_url(url)` handles the platform branch
for `Intent.ACTION_VIEW` (Android) vs. `webbrowser.open`
(desktop). `open_server_ui` added to the `azt_collab_client`
import block.

The viewer has no auto-sync path (it's read-only), so only the
user-initiated half of the contract's two-context table applies
here. If a future viewer release adds a post-load auto-sync,
the auto-sync silent-on-config-class branch in the contract
becomes load-bearing too.

## 0.12.0 — 2026-05-11

### Fixed — align Android package name with suite convention

- `buildozer.spec.tmpl`: `package.name = azt_viewer` →
  `package.name = aztviewer`. Suite naming convention (from the
  AZT umbrella CLAUDE.md) is **Android package no separator**;
  the viewer had been carrying the Python-pkg underscore form
  through the Android-segment field. Until now self-update would
  have worked because release_apk.sh derives the asset name from
  `package.name` too, so both sides happened to match — but
  every other suite peer carries the no-separator form
  (`aztrecorder`, `aztcollab`) and the contract derives the
  filename from the Android segment, so the viewer was the
  outlier waiting to drift.
- **Consequence:** the Android package ID changes from
  `org.atoznback.azt_viewer` to `org.atoznback.aztviewer`. The
  viewer has not yet published a GitHub release feed, so there
  are no orphaned installs to migrate. The release feed at
  `kent-rasmussen/azt-viewer` will publish `aztviewer.apk` (not
  `azt_viewer.apk`) once the first build ships.

### Changed — drop hardcoded `peer_asset_filename`

- `main.py: _run_bootstrap` no longer passes
  `peer_asset_filename='azt_viewer.apk'`. The contract
  (`azt_collab_client/CLAUDE.md`,
  `azt_collab_client/ui/update.py:554-571`) recommends omitting
  the arg so it derives at runtime from the Android package's
  last segment — which is now `aztviewer`, producing
  `aztviewer.apk` automatically. This is the documented
  anti-drift pattern: hardcoding the Python-pkg form (with
  underscore) is exactly what 404'd recorder self-update for
  several releases before that peer migrated.

## 0.11.0 — 2026-05-11

### Predistribution rollup

- Minor bump tagging the 0.10.x line for a fresh build + release.
  No code changes vs. 0.10.1; the version stamps the rolled-up
  state so `release_apk.sh` can publish `azt_viewer.apk` under
  tag `v0.11.0` for the bootstrap self-update path to find.
- Rolled-up scope since 0.10.0:
  - 0.10.0: Grant-collaborator-access button (client contract
    § 10); `App.title` set (§ 7); first-launch picker cancel
    closes the app (§ 5).
  - 0.10.1: `configure(app_id=...)` runs synchronously in
    `on_start` before bootstrap (hard rule 7); `on_done`
    wired straight to `_auto_load_last_project` matching the
    canonical bootstrap pattern; `_init_collab` /
    `_on_bootstrap_done` deleted as redundant.

## 0.10.1 — 2026-05-09

### Changed — bring bootstrap wiring in line with the client contract

- **Hard rule 7 (`configure(app_id=...)` before any RPC).**
  `azt_collab_client.configure(app_id=APP_ID)` moved out of
  `_init_collab` and into `on_start` synchronously, before
  `_run_bootstrap` is scheduled. Previously configure ran inside
  the on_done callback — which is too late, since `bootstrap()`
  has already issued `check_server_compat()` by then. Currently
  a no-op upstream, but the contract is explicit and no-op-now
  doesn't mean no-op-forever.
- **Match the canonical bootstrap pattern.** `on_done` now points
  straight at `_auto_load_last_project` (matching the recorder
  and `azt_collab_client/CLAUDE.md` § "Bootstrap"). Deleted the
  intermediate `_on_bootstrap_done` shim that was redundantly
  re-running `check_server_compat` — bootstrap already does that
  probe; running it again wastes one RPC per launch and produces
  a stale "collab: server X.Y.Z reachable" status line that
  shadows bootstrap's own on_status messaging.
- **Deleted `_init_collab` entirely.** Bootstrap's `on_status`
  sink (already wired through `_log_bootstrap_status`) covers
  all the compat-state messaging that `_init_collab` was
  duplicating ("Checking installation…", "AZT Collaboration
  installed but unreachable. Continuing offline.", etc.).
- **CLI-arg early-return moved into `_auto_load_last_project`.**
  Previously the on_done shim guarded against clobbering a
  CLI-loaded file; now `_auto_load_last_project` checks
  `sys.argv` itself and returns early. The on_done wiring stays
  the canonical one-liner.
- Dropped the `check_server_compat` import (only `_init_collab`
  used it).

## 0.10.0 — 2026-05-08

### Added — Grant collaborator access button (client contract § 10)

- New `IconButton` (id `invite_btn`, source `icon_share_path`) added
  to the header row alongside the refresh icon. Same gating as
  refresh: `disabled: not root.collab_ready` so it's only active
  when a project is attached. Tapping calls
  `ViewerApp.grant_collaborator`, which delegates to
  `azt_collab_client.ui.grant_collaborator_popup(langcode=…)`.
  Per the contract the popup itself looks the project up via
  `project_status(langcode)` and surfaces NO_REMOTE /
  NOT_GITHUB_REMOTE / AUTH_REQUIRED states — the viewer just hands
  it the current langcode. New constant `ICON_SHARE` +
  `icon_share_path` StringProperty mirror the existing
  `ICON_SYNC` / `icon_sync_path` plumbing.

### Catch-up — close remaining client-contract gaps

- **§ 7 `App.title`.** `ViewerApp.title = APP_NAME` ('A-Z+T Viewer'
  via `appinfo`). Previously unset, so bootstrap's modal Quit
  button rendered "Quit" instead of "Quit A-Z+T Viewer".
- **§ 5 first-launch picker cancel closes the app.** `_handle_pick`
  now branches on `last_project()`: empty → `App.stop()` (clean
  retry on next launch — user explicitly backed out of a
  brand-new install with no project to fall back to); truthy →
  surface the anomaly in status and continue (the picker
  shouldn't have emitted `cancelled` for a returning user, but
  we tolerate it).
- **§ 8 `LiftHandle`** is already in use (`lift_api.py:155`) —
  re-verified during the catch-up.

## 0.9.0 — 2026-05-08

### Predistribution check

- Minor bump to mark the bootstrap-contract work (0.8.0 → 0.8.2)
  as a tagged candidate for build + smoke test before publishing
  the first viewer release feed at `kent-rasmussen/azt-viewer`.
  No code changes vs. 0.8.2; this version stamps the rolled-up
  state so `release_apk.sh` can publish `azt_viewer.apk` under
  tag `v0.9.0` for the bootstrap self-update path to find.
- Rolled-up scope:
  - 0.8.0: adopted `azt_collab_client.ui.bootstrap` as the
    one-call peer entry point; added `REQUEST_INSTALL_PACKAGES`
    to `buildozer.spec.tmpl`.
  - 0.8.1: removed the legacy `install_server_apk_popup`
    callsites — bootstrap is the sole owner of the install flow.
  - 0.8.2: gated `_init_collab` and `_auto_load_last_project` on
    `bootstrap.on_done`; dropped over-defensive try/except per the
    0.28.5 contract.

## 0.8.2 — 2026-05-07

### Changed — gate startup RPCs on `bootstrap.on_done`

- `_init_collab` and `_auto_load_last_project` no longer fire from
  `on_start` at t=0. They run from `_on_bootstrap_done`, the
  callback now passed as `bootstrap(on_done=…)`. Per
  `azt_collab_client/CLAUDE.md` and the 0.28.5 fix
  (`azt-collab/CHANGELOG.md` line 39+), `on_done` is now a
  hard guarantee that the daemon is reachable: pre-0.28.5 fired
  it before the install popup opened, which forced peers into
  defensive try/except wrapping; 0.28.5+ holds `on_done` until
  compat passes (server reachable + version OK), and 0.28.6
  re-fires bootstrap after the system installer completes so the
  callback fires automatically post-install. Net effect for the
  viewer: no more "collab: server unreachable" status flicker
  before the bootstrap install popup; the suite-wide
  last-opened-project auto-load only fires on the healthy path.
- The CLI-arg launch path (`python main.py /path/to/foo.lift`)
  still loads the file at t=0 — it doesn't need the daemon to
  read a LIFT file. `_on_bootstrap_done` skips
  `_auto_load_last_project` in that case so the explicit CLI arg
  isn't clobbered by the suite-wide last-project resolution.

### Removed — over-defensive try/except in `_auto_load_last_project`

- Dropped the two `try/except Exception` blocks around
  `last_project()` and `open_project()`. Both client functions
  swallow `ServerUnavailable` internally and return empty / None
  (per `azt_collab_client/__init__.py`); the on_done gate now
  also guarantees the daemon is reachable on Android. The
  remaining `lift_exists` and `_peer_handle_for_project` branches
  handle the legitimate "stale recorded langcode" cases.

## 0.8.1 — 2026-05-07

### Changed — bootstrap() owns the install flow exclusively

- Removed both legacy `install_server_apk_popup` callsites that
  predated the 0.8.0 bootstrap adoption: one at `_handle_pick`'s
  `'server_apk_not_installed'` branch, one inside
  `_handle_server_unavailable` (which was unreachable anyway —
  `check_server_compat` swallows `ServerUnavailable` internally and
  returns `{'error': 'server_unreachable'}`). The viewer was racing
  bootstrap's "Install AZT Collaboration?" Yes/No popup against its
  own `install_server_apk_popup` (different copy, different button
  set), and the second popup intercepted bootstrap's `on_status`
  progress lines so the user saw no "Downloading…" / "Installing…"
  feedback.
- Resulting flow is now the single one documented in
  `azt_collab_client/CLAUDE.md`: one popup
  ("Install AZT Collaboration?") → user taps Install → progress
  visible via `_log_bootstrap_status` → Android system installer
  dialog → install-completion polling fires "Installed." or
  "Install pending." through the same on_status sink.
- Knock-on cleanups: deleted `_handle_server_unavailable` and
  `_set_collab_status` (no remaining callers), and dropped the
  `install_server_apk_popup` and `ServerUnavailable` imports. The
  `_handle_pick` branch for `'server_apk_not_installed'` is now the
  generic error fall-through ("collab: pick failed —
  server_apk_not_installed"), which surfaces the state without
  drawing a popup. `_init_collab`'s `'server_unreachable'` status
  line dropped its "use Select project to start" hint — bootstrap
  is about to ask the user to install, no need to redirect them.

## 0.8.0 — 2026-05-06

### Added — adopt `azt_collab_client.ui.bootstrap` (one-call peer entry point)

- New `_run_bootstrap` / `_log_bootstrap_status` on `ViewerApp`,
  scheduled from `on_start` (deferred 0.5 s so first paint isn't
  blocked). Delegates to `azt_collab_client.ui.bootstrap` with
  `peer_repo='kent-rasmussen/azt-viewer'`,
  `peer_asset_filename='azt_viewer.apk'`, and `peer_display_name`
  from `appinfo.APP_NAME`. Status / error callbacks route into the
  existing `root_ui.collab_status_text` line so progress
  ("Checking installation…", "Downloading 45 %…", etc.) is visible
  in the same status surface as the rest of the collab wiring.
- This is the canonical 0.28.x integration recipe documented in
  `azt_collab_client/CLAUDE.md`. Behaviour change vs. 0.7.x: on
  Android, a fresh launch with the server APK absent now pops a
  "Install AZT Collaboration?" Yes/No (decline memory persisted in
  `$AZT_HOME/config.json :: bootstrap.declined.<repo>`); the
  helper also handles `server_too_old` ("Update AZT Collaboration?")
  and `client_too_old` (probes the viewer's own latest release →
  "Update A‑Z+T Viewer?"). Desktop hosts no-op. Replaces the
  pre-0.8.0 behaviour where the install popup was reachable only
  via Select project → `pick_project()` →
  `'server_apk_not_installed'`.
- The hand-rolled boot path (`_init_collab` setting a
  "use Select project to start" status string when
  `check_server_compat` returns `'server_unreachable'`, plus its
  dead `except ServerUnavailable` branch) stays in place — bootstrap
  runs alongside it, both write to the same status line, and the
  picker-driven install fallback is still useful when a user
  declined the boot prompt and later actually wants to install.

### Build

- `buildozer.spec.tmpl`: added `REQUEST_INSTALL_PACKAGES` to
  `android.permissions`. Without it Android silently no-ops the
  install intent that `bootstrap` dispatches and the user is stuck
  on the prompt with no installer launch. Matches the recorder's
  spec. Android 8+ also requires the user to flip the per-source
  "Install unknown apps" toggle the first time; the client's
  `check_for_update` helper detects that and routes to
  `Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES`.

### Notes

- No buildozer-side requirement bump. The `bootstrap` module and
  its `check_for_update` dependency are pure-Python (jnius +
  urllib + Kivy popups) and ride into the APK through the existing
  `azt_collab_client` symlink.
- The README's pre-0.8.0 caveat ("the install popup is reached on
  demand via the picker — no boot-time auto-prompt") was rewritten
  to reflect the new flow.

## 0.7.2 — 2026-05-06

### Docs

- `README.md` was three release tags behind (still claimed 0.6.0 and
  described the pre-0.7.0 surface). Brought it forward to 0.7.2:
  bumped the version line, added the per-entry audio-play row to the
  "What it is" section, and rewrote the sister-app wiring bullets so
  the install-prompt path is described accurately. Specifically:
  the viewer **does not** auto-prompt the install popup at startup
  — `check_server_compat()` swallows `ServerUnavailable` internally
  and returns `'server_unreachable'`, so the boot path only shows a
  status hint. The install popup is reached via **Select project**
  (`pick_project()` → `'server_apk_not_installed'` →
  `install_server_apk_popup`). Updated the wiring section to say
  exactly that so future readers don't expect a behaviour that
  isn't there.

## 0.7.1 — 2026-05-05

### Fixed

- Play button rendered the U+25B6 glyph as a tofu/missing-character
  box on platforms whose default Kivy font (Roboto) lacks that
  codepoint. Replaced the text glyph with a canvas-drawn `Triangle`
  on `canvas.after`, so the icon is font-independent and crisp at
  any DPI. Triangle is gated on `root.audio_filename` (alpha 0
  when no audio) so the placeholder cell stays invisible.

## 0.7.0 — 2026-05-05

### Added — audio playback per entry

- `lift_api.Entry.audio_filename` — populated from
  `<citation><form lang="*-x-audio"><text>` (recorder's storage
  convention), with a fallback look-up under `<lexical-unit>` for
  legacy entries.
- `EntryRow` viewclass now renders a small green play button for
  any row whose entry carries an `audio_filename`. Rows without
  audio render an invisible / disabled placeholder so column
  alignment stays uniform across the list.
- `ViewerApp.play_audio_for(basename)` resolves the sibling audio
  file via `azt_collab_client.audio_uri_for(self.api.filename, …)`
  — same call shape on desktop (returns
  `<lift_dir>/audio/<basename>`) and Android (returns
  `content://org.atoznback.aztcollab/<lang>/audio/<basename>`).
  Playback dispatch mirrors the recorder's:
  - **Android:** `MediaPlayer.setDataSource(ctx, Uri.parse(uri))` for
    URI projects, path overload otherwise. The MediaPlayer is held
    on `self._media_players` while playing and released by a
    Clock-driven poll once `isPlaying()` clears.
  - **Desktop:** `SoundLoader.load(path)`; the loaded `Sound` is
    pinned on `self._sound` because SDL2 stops if the loader is
    GC'd mid-playback.

### Changed — close two `azt_collab_client/CLAUDE.md` compliance gaps

- `_auto_load_last_project` now checks `Project.lift_exists` before
  handing the path to `LiftHandle`. A False value (out-of-band wipe
  / external `rm`) falls through to a status message rather than
  crashing on a not-found.
- `_poll_refresh_job` now treats `Result.has(S.JOB_INTERRUPTED)`
  (daemon killed mid-job, respawned) as transient: re-issues
  `request_sync` once with the same langcode and resets the
  poll-deadline. A second `JOB_INTERRUPTED` surfaces as a refresh
  failure rather than spinning forever.

## 0.6.1 — 2026-05-04

### Changed

- Refresh icon now uses `sync_dark` to match the dark header background
  (was `sync_light`, which rendered as a dark-on-dark glyph).

## 0.6.0 — 2026-05-04

### Changed — adopt azt_collab_client 0.19.x contract updates

- **Suite-wide last-opened project (`recent.last_project`).** New in
  client 0.19.0: peers persist the most recently attached project's
  langcode to `$AZT_HOME/config.json :: recent.last_langcode`, and the
  next peer launch reads it back to land on the same project. The
  viewer now writes `set_last_project(p.langcode)` from
  `_set_collab_ready` and, on startup with no CLI arg, calls
  `_auto_load_last_project()` from `on_start` — `last_project()` →
  `open_project(langcode)` → `load_file(handle, analang=langcode)`.
  Cross-peer convergence: opening a project in the recorder makes the
  next viewer launch land on it (and vice versa).
- **Path-vs-URI resolution for `Project.lift_path`.** The daemon's
  stored `lift_path` is the canonical filesystem path it owns; on
  desktop the peer's UID can `open()` it directly, on Android it
  lives inside the server APK's private filesDir which the viewer
  can't read. New `_peer_handle_for_project(p)` helper composes the
  canonical `content://org.atoznback.aztcollab/<lang>/<file>.lift`
  URI on Android (matching the picker's emission shape, so
  `LiftHandle` and `_collab_attach`'s URI branch handle it the same
  way) and returns `p.lift_path` directly on desktop.
- **Drop the `contributor=APP_ID` leak in `request_sync`.** The viewer
  was passing `'azt-viewer'` as the commit author, which the daemon's
  `resolve_contributor()` (server-owned contributor since
  `azt_collabd` 0.13.15) treats as an explicit override and stamps
  verbatim into the commit. Empty string falls back to the user's
  stored display name in `$AZT_HOME/config.json :: collab.contributor`
  — the suite's single source of truth. Now `request_sync(langcode,
  contributor='')`.
- New imports added at the top of `main.py`: `last_project`,
  `open_project`, `set_last_project`. `__all__` already exposed all
  three from the package root.

### Notes

- The viewer's `_langcode_from_uri()` belt-and-braces fallback
  introduced in 0.5.1 stays put; no change needed there.
- No buildozer.spec change: the new client modules (`recent.py`,
  `projects.py`'s `open_project` route) are pure-Python and ride into
  the APK through the existing `azt_collab_client` symlink.

## 0.5.3 — 2026-05-04

### Changed — peer→daemon notes go in `azt_collab_client/NOTES_TO_DAEMON.md`

- New convention: peer-filed TODOs for the daemon land inside the
  shared client package (`azt_collab_client/NOTES_TO_DAEMON.md`)
  instead of being scattered across each peer's CHANGELOG or the
  daemon CHANGELOG. Reasons: the symlink already propagates the
  file into every sister app's tree, the daemon team has one
  canonical place to look, and the note travels with the package
  if the canonical home moves later. The file's own header
  documents the rule (delete the entry when you ship the fix; the
  daemon CHANGELOG is the historical record).
- The 0.5.1 / 0.5.2 langcode-from-URI TODO has been resolved
  daemon-side in `azt_collabd` 0.14.2 + `azt_collab_client` 0.18.1
  (the picker now stamps the canonical langcode as its own Bundle
  extra on the result Intent), so the `NOTES_TO_DAEMON.md` queue
  is currently empty per the "delete when acted on" rule.
- The viewer's `_langcode_from_uri()` stays as belt-and-braces for
  old-daemon compatibility — the daemon CHANGELOG itself calls out
  that new clients hitting old daemons rely on it. Docstring
  rewritten to note that and to point at `NOTES_TO_DAEMON.md` as
  the place to file new peer→daemon issues.

## 0.5.2 — 2026-05-04

### Changed — flag URI-parsed langcode as defence-in-depth, not the fix

- 0.5.1 added `_langcode_from_uri()` as a fallback when the picker's
  result Intent carries an empty `langcode` extra. The fallback
  works for the project that triggered it
  (`xx-YY-x-demo.lift` whose dir happens to be the langcode), **but
  isn't reliable in general** — punycoded clone URLs, project
  renames, and any future daemon split between filesystem dir and
  stored langcode all break URI-segment parsing. The canonical fix
  is daemon-side: the picker has to emit the canonical langcode as
  its own Intent extra, the same way `path` got migrated to a typed
  `Bundle().putString` in `azt_collabd` 0.13.21. Default value:
  derive from the LIFT filename stem; but the daemon must be ready
  to store a different langcode in `projects.json` per project and
  emit *that*.
- Filed as a TODO in `azt-collab/CHANGELOG.md` [Unreleased] so the
  daemon team picks it up next; updated `_langcode_from_uri`'s
  docstring to call out the limitation and point at the TODO. The
  fallback stays as belt-and-braces — once the picker's extra
  arrives populated it'll take precedence (`_handle_pick` already
  prefers `result.get('langcode')` over the URI parse).

## 0.5.1 — 2026-05-04

### Fixed — clone flow: empty langcode in result Intent broke collab attach

- Logcat from a clone of
  `https://github.com/<user>/<lang>.git`:
  ```
  [pick_project] _on_result: path='content://org.atoznback.aztcollab/xx-YY-x-demo/xx-YY-x-demo.lift' langcode=''
  ```
  The picker emitted the URI fine but the `langcode` extra came
  through empty. Daemon-side bug (`azt_collabd` 0.13.21 fixed the
  `path` overload-resolution in jnius via `Bundle().putString`, but
  the langcode extra appears not to have been migrated to the same
  pattern), but it strands the viewer: 0.5.0's `_collab_attach`
  matches by `langcode_hint`, and with no hint and a URI input it
  hits the "no matching project — try Select project again" bail
  branch even though the daemon auto-registered the cloned project.
  Refresh stays disabled and the user can't sync without picking
  the project a second time.
- `main.py` now derives the langcode from the URI itself when the
  picker's `langcode` extra is empty. New
  `_langcode_from_uri(uri)` parses
  `content://org.atoznback.aztcollab/<langcode>/<file>.lift` →
  `<langcode>`. `_handle_pick` falls back to it before passing the
  langcode through to `load_file(analang=…)` →
  `_collab_attach(langcode_hint=…)`. Once the daemon-side bug is
  fixed and the extra round-trips correctly, the picker's value
  takes precedence; the URI parse is just defense in depth.
- The "server unreachable" line on a fresh viewer launch after
  clone is unrelated and out of scope here — that's the server-APK
  process having been killed; tap **Select project** to wake it.
  If it persists, that's a daemon-side investigation.

## 0.5.0 — 2026-05-04

### Changed — track azt_collab_client 0.17.x

- **`lift_api.py` opens via `LiftHandle`.** The picker
  (`azt_collabd` 0.14+) now emits a
  `content://org.atoznback.aztcollab/<lang>/<file>.lift` URI on
  Android instead of an absolute path inside the server APK's
  private filesDir (which the viewer's UID can't `open()`). The
  read path is now `LiftHandle(path_or_uri).open_read()` →
  `ElementTree.parse(f)`. Desktop / CLI-arg flow keeps working —
  `LiftHandle` falls through to plain `open(path, 'rb')` when the
  string isn't a URI.
- **Project matching keys on langcode, not path.** On Android the
  daemon's `Project.lift_path` is the fs path inside its filesDir,
  but the picker hands the peer a URI — they have no string
  relation. `_collab_attach` now takes a `langcode_hint` (the
  picker's emitted langcode, forwarded from `_handle_pick` via
  `load_file(analang=…)`) and tries that first; falls back to the
  old path-based match for the desktop CLI-arg flow. If no match
  and the input is a URI, surfaces a status line instead of
  `register_project`-ing with bogus paths.
- **Refresh icon resolved via `icon_path('sync_light')`.** Replaces
  the hand-rolled `os.path.dirname(azt_collab_client.__file__) +
  '/ui/assets/icons/sync_light.png'`. The new helper
  (`azt_collab_client.ui.icon_path`, added in client 0.17.1)
  searches the canonical `assets/icons/` location first and falls
  back to `assets/` for legacy flat assets — keeps working if
  shared icons get reorganized later.
- **MIN_CLIENT_VERSION compat.** The daemon (server 0.14.0)
  requires client ≥ 0.17.0. The viewer's `_init_collab`
  `client_too_old` branch added in 0.3.4 surfaces this with a
  "please update azt-viewer" message; bumping the bundled client
  via the symlink resolves it.

### Notes

- No buildozer.spec change needed: `source.include_exts` already
  lists `png`, so the new `sync_light.png` (and the rest of the
  client-bundled icons) lands in the APK automatically through the
  `azt_collab_client` symlink.
- `LiftHandle` requires nothing extra on desktop. On Android the
  URI branch uses jnius to call `ContentResolver.openFileDescriptor`
  on the host Activity; the existing
  `org.atoznback.AZT_COLLAB_ACCESS` permission + the picker's
  `FLAG_GRANT_READ_URI_PERMISSION` cover the access grant.

## 0.4.3 — 2026-05-04

### Changed — refresh button uses the canonical sync icon

- `azt_collab_client` now ships sync icons at
  `azt_collab_client/ui/assets/icons/sync_dark.png` and `sync_light.png`,
  so the 0.4.2 stopgap text label `Refresh` is replaced with the real
  icon. The header background is dark (rgba 0.10, 0.12, 0.16), so we
  use `sync_light.png`.
- New `IconButton(ButtonBehavior, Image)` class in `main.py` —
  Kivy's standard "image that behaves like a button" mix-in. The
  refresh button binds `source: app.icon_sync_path` and keeps the
  `disabled: not root.collab_ready` gate, with
  `opacity: 0.35 if self.disabled else 1.0` for the disabled-look
  (an `Image` doesn't dim itself when `disabled`).
- `ViewerApp.icon_sync_path` (StringProperty) is set at import time
  to `os.path.dirname(azt_collab_client.__file__) +
  '/ui/assets/icons/sync_light.png'`. This resolves correctly on
  desktop (symlinked package) and on Android (p4a bundles
  `azt_collab_client` into the APK and `__file__` points inside the
  bundle). `buildozer.spec` already lists `png` in
  `source.include_exts`, so the icon files are packaged.

## 0.4.2 — 2026-05-04

### Fixed — refresh button rendered as missing-glyph tofu

- The `↻` (U+21BB CLOCKWISE OPEN CIRCLE ARROW) added in 0.4.0 isn't
  in Kivy's default Roboto font, so the top-right refresh button drew
  as a `□` tofu box. Replaced the glyph with the word `Refresh`
  (width dp(90), default font size). A real icon would need a
  shipped icon font (Material Icons / Font Awesome); not worth the
  weight for one button. Adjacent docs (`README.md` "↻ refresh
  button" mention, `CHANGELOG.md` 0.4.0 entry) intentionally left
  with the original glyph because they describe history, not the
  current button label.

## 0.4.1 — 2026-05-04

### Fixed — `EntryRow.pos` shadowed Kivy's built-in `pos` property

- KV `<EntryRow@BoxLayout>:` declared a string property named `pos`
  to hold each row's part-of-speech text. Every Kivy `Widget` already
  exposes `pos` as a 2-element `ReferenceListProperty` (`(x, y)`),
  so KV's `pos: ''` raised
  ``ValueError: EntryRow.pos value length is immutable`` at rule-load
  time and the app never reached its first frame. Renamed the row
  property to `ps` (matching the existing `Sense.psvalue()` /
  `sensesbyps` / `pss` convention in `lift_api.py`) in all four
  sites: the KV class declaration, the POS `Label`'s
  `text: root.ps` binding, the local in `set_entries`, and the
  RecycleView data dict key. The unrelated `canvas.before`
  Rectangle `pos: self.pos` lines are untouched (those refer to the
  widget's actual position).

## 0.4.0 — 2026-05-04

### Changed — major UI overhaul: simple is the key

The three-pane layout (filter rail | entry list | detail) is gone.
The viewer is now a single full-width data list, optimized for
scanning forms and glosses across many entries.

- **Header collapsed to two rows + status:**
  - Row 1: `Select project` / filename + counts / a small `↻` refresh
    button (replaces the old `Sync` and `Sync settings` pair). Refresh
    issues `request_sync` and, on completion, reloads the LIFT from
    disk so the read-only client picks up remote changes.
  - Row 2: a single search field + `Search` button. Drops the field
    spinner (`headword`/`gloss`) and the language spinner — search
    now matches both headword *and* gloss across all languages and
    dedupes by GUID.
  - Tiny collab-status line under the rows.
- **Body is one wide RecycleView** with rows of `form · POS · glosses`
  (no GUIDs, no sense-id numbers, no column headers). Each row is
  ~36 dp; multiple senses' glosses are joined with `  ·  ` per the
  user spec ("just forms and glosses, output POS field is OK").
- **A‑Z jump rail** (28 dp wide) on the left of the body: one button
  per first-letter present in the current result set. Tapping a letter
  computes the row offset (rows are fixed-height) and sets
  `RecycleView.scroll_y` to land on the first matching entry.
- **Removed:** left filter rail (POS / SemDom / Vern / Gloss tabs and
  their per-tab buttons), right detail pane (lexical-unit + citation +
  per-sense definition/example/semdom + raw `<entry>` XML), the
  `Sync` button, the `Sync settings` button, the `Clear` button, and
  the headword/gloss + language spinners. The corresponding methods
  (`show_filter`, `_filter_btn`, `show_entry`, `clear_search`,
  `do_sync`, `_poll_sync_job`, `open_sync_settings`) and the
  `current_filter`, `list_header_text`, `detail_text` properties are
  gone with them.
- Switched the entry list from a hand-rolled `BoxLayout` of `Button`
  widgets capped at 500 visible to a `RecycleView` so a typical
  multi-thousand-entry lexicon scrolls smoothly without truncation.
- `RootUI` shrank to `stats_text`, `collab_status_text`,
  `collab_ready`. `EntryRow` is a new KV class
  (`form`/`pos`/`glosses` props) consumed by the RecycleView.
- `LetterButton` is a new KV class for the A‑Z rail (28 dp wide,
  20 dp tall, dim background, small font).
- Imports trimmed: `open_server_ui` is no longer used (no Sync
  settings button); `Button` import in `main.py` is gone (rows are
  now data, not widgets); `kivy.factory.Factory` and
  `kivy.metrics.dp` added (LetterButton instantiation + scroll math).

### Notes

- Filters are gone entirely, not hidden — bring them back as a
  single dropdown above the list if you miss them.
- The detail panel is gone entirely — there's no tap-to-expand and
  no popup. The row text *is* the detail.
- This is a breaking UI change; the underlying `LiftAPI` /
  `azt_collab_client` surface is unchanged.

## 0.3.4 — 2026-05-04

### Changed — track azt_collab_client 0.15.0

- `_init_collab` handles the third `check_server_compat()` branch
  introduced in `azt_collab_client` 0.14.0:
  `{'ok': False, 'error': 'client_too_old', 'client_version',
  'server_version', 'min_required'}` — the daemon advertises a
  ``min_client_version`` higher than the version this APK ships, and
  the user needs to update the viewer (not the server APK). The
  generic "server unreachable" else used to swallow this case; now
  ``server_unreachable`` is its own branch, ``client_too_old``
  surfaces "please update azt-viewer", and any future error key is
  echoed verbatim instead of being silently mislabelled.
- No i18n wiring needed: per `azt_collab_client/CLAUDE.md` the viewer
  is a "peer with no own catalog", so the client's import-time
  auto-apply of `$AZT_HOME/config.json → ui.language` (added in
  client 0.15.0) Just Works. Picker / popup strings translate
  automatically when the user picks a language from the daemon's
  Settings UI.

## 0.3.3 — 2026-05-04

### Changed — install-prompt + project-picker now go through the client

- The Android install-prompt popup (server APK missing) moved out of
  `main.py` and into the canonical client at
  `azt_collab_client/ui/popups.py::install_server_apk_popup` so every
  sister app gets the same prompt.
  `azt_collab_client.open_server_ui()` now does the right thing on
  Android: launch the installed server APK via
  `getLaunchIntentForPackage('org.atoznback.aztcollab')`, or open the
  install popup if it isn't installed (returning
  `{'ok': False, 'error': 'server_apk_not_installed', 'prompted': True}`
  so the host knows the popup is on screen). Bumps
  `azt_collab_client` to **0.13.5**.
- Dropped the viewer's local `_prompt_install_server_apk` and
  `_launch_server_apk_android`; `open_sync_settings` is now a thin
  call into `open_server_ui(on_status=…)`.
- The toolbar's **Open LIFT…** button is now **Select project**.
  Instead of presenting a Kivy file chooser, it spawns
  `azt_collab_client.pick_project()` on a worker thread and routes the
  result back to the main thread via `Clock.schedule_once` (the same
  pattern the recorder uses). On desktop the picker spawns
  `python -m azt_collabd projects`; on Android it dispatches an Intent
  to the server APK's PickerActivity. Either way the result is a
  registered project, and the returned `langcode` is forwarded to
  `LiftAPI(..., analang=…)`.
- `load_file(path, analang=None)`: new optional `analang` param,
  passed straight through to `LiftAPI`.

## 0.3.2 — 2026-05-02

### Fixed — "Sync settings" launches the server APK on Android

- After 0.3.1 routed `open_sync_settings` through
  `azt_collab_client.open_server_ui()`, Android tap returned
  `desktop_only` (the upstream's docstring acknowledges this and
  notes a future Intent dispatch — not done yet). The viewer now
  branches in `open_sync_settings`: desktop still defers to
  `open_server_ui()`, Android calls a new `_launch_server_apk_android`
  helper that uses `PackageManager.getLaunchIntentForPackage(
  'org.atoznback.aztcollab')` to start the installed server APK's
  launcher activity. If the APK isn't installed, it falls back to the
  existing install-prompt popup (`_prompt_install_server_apk`).

## 0.3.1 — 2026-05-02

### Fixed — "Sync settings" delegated to the canonical client helper

- `open_sync_settings` was rolling its own `subprocess.Popen` of
  `python -m azt_collabd ui` (introduced in 0.2.1 because the
  upstream `open_server_ui` swallowed stderr at the time). The
  upstream now captures stderr to `PIPE` and returns the failure
  detail in a structured dict, so the workaround is obsolete — and
  the local spawn was also throwing `PermissionError` in some
  environments (writing the captured-stderr tempfile under the
  Kivy app's cwd, etc.). Replaced the body with a call to
  `azt_collab_client.open_server_ui()` and translated its
  `{ok, pid | error, returncode, detail}` return into the
  collab-status bar (success / desktop_only / spawn_exited /
  spawn_failed). The `_check_collabd_started` Clock callback and
  the tempfile bookkeeping are gone — the upstream's 0.25 s
  in-process probe replaces them.

## 0.3.0 — 2026-05-02

### Changed — LIFT reader is now self-contained

- `lift_api.py` no longer imports `LiftXML` from the desktop app's
  `lift.py` (`../azt/io_put/lift.py`). That file was never designed to
  be consumed externally: it pulls in `utilities`, `backend`, `io_put`,
  `langtags`, `i18n`, `xmletfns`, `xmlfns`, etc. — most of which the
  viewer never uses, and all of which break in subtle ways when the
  desktop app is refactored. Replaced with a pure-stdlib reader
  (`xml.etree.ElementTree`) defined in `lift_api.py`, exposing the
  surface the viewer actually uses: `LiftXML.entries / entrydict /
  analangs / glosslangs / senses / sensesbyps / pss`, plus
  `entry.lx/lc.textvaluebylang`, `sense.psvalue / glossbylang /
  getentry`, and `entry.node` for raw-XML rendering.
- `lift_test.py`: dropped the `sys.path` hack and the
  `from lift import LiftXML` line; it now does
  `from lift_api import LiftXML`.
- The `lift.py` symlink (`-> ../azt/io_put/lift.py`) is now dead
  weight; safe to delete.

## 0.2.5 — 2026-05-01

### Fixed — sister-app wiring brought in line with `README_NewClient.txt`

- `buildozer.spec`: replaced `android.manifest_extra_xml = ...` with
  `android.extra_manifest_xml = %(source.dir)s/manifest_extras.xml`.
  Buildozer silently ignores the former (wrong key order), so the
  viewer's `<queries>` block was not landing in the manifest. On
  Android 11+ that meant `PackageManager.queryContentProviders()`
  could not see the server APK and `azt_collab_client` reported
  `ServerUnavailable` even with the server APK installed and
  correctly signed.
- `buildozer.spec`: dropped `android.add_src = android/src/main/java`.
  The `android/` symlink resolves into `../azt-collab/android/`,
  whose `src/main/java/.../AZTCollabProvider.java` belongs to the
  server APK. Peers must not bundle that class
  (`README_NewClient.txt` §3: "DO NOT declare a `<provider>` of your
  own").
- `buildozer.spec`: dropped the inline `<permission ...>` declaration
  (the server APK is the only declarer of
  `org.atoznback.AZT_COLLAB_ACCESS` per
  `azt-collab/server_apk/manifest_extras.xml`); peers
  `<uses-permission>` it via the existing `android.permissions` line.
- `buildozer.spec`: fixed typo `p4a.local_recipes = .../recipes.`
  (trailing dot) → `.../recipes`. The trailing dot made p4a skip the
  shared NDK r29 recipe overrides documented in `.buildozer/CLAUDE.md`
  (sdl2, sdl2_ttf, kivy patches), so a clean build would either fail
  on the documented NDK r29 issues or rely on stale cached artifacts.
- `buildozer.spec`: removed `dulwich` from `requirements`. The viewer
  is a pure peer; it never imports `azt_collabd`. On Android the
  daemon lives in the server APK (which carries its own dulwich); on
  desktop the daemon auto-spawns into the recorder's venv, which is
  where dulwich must live. The peer APK should not bundle it.
- New peer-side symlink: `manifest_extras.xml` →
  `../azt-collab/android/manifest_extras_peer.xml` so manifest extras
  stay synchronized with the canonical peer XML. Edits to the
  upstream file now propagate without a viewer-side change.
- New peer-side symlink: `examples` → `../azt-collab/examples`
  (per `README_NewClient.txt` §1; the recorder pattern). Lets us run
  `python examples/sister_app.py` from the viewer's tree.

## 0.2.4 — 2026-04-29

### Added
- First-run install prompt for the server APK (per
  `README_NewClient.txt` §7). `_init_collab` now catches
  `azt_collab_client.rpc.ServerUnavailable` separately from generic
  errors. On Android, when the cause is `server_apk_not_installed`,
  the user is shown a popup linking to the server APK install page
  (opens via `Intent.ACTION_VIEW`); on desktop the error is surfaced
  in the status bar (where "Open Sync settings" is the recovery path
  per §8).
- Added `__version__ = "0.2.4"` to `main.py` so `buildozer.spec`'s
  `version.regex` resolves a real version.

## 0.2.3 — 2026-04-29

### Fixed
- (in `../azt-collab/azt_collabd/ui/app.py`, outside this repo)
  `<RootSM>: transition: SlideTransition()` failed to load on Kivy
  ≥ 2.3 with ``NameError: name 'SlideTransition' is not defined``
  because KV evaluates expressions against Kivy's Factory dict, not the
  module locals, and `SlideTransition` is not auto-registered. Removed
  the KV line and instantiate it in Python:
  ``RootSM(transition=SlideTransition())``.

## 0.2.2 — 2026-04-29

### Fixed
- Stderr from the spawned daemon UI is now also echoed to the viewer's
  controlling terminal (in addition to the temp file), and the temp
  file path is shown in the collab-status bar so the full traceback
  is recoverable when the UI exits early.
- (in `../azt-collab/azt_collabd/ui/app.py`, outside this repo)
  `SettingsScreen.on_enter` and `ProjectsScreen.on_enter` deferred
  their first `refresh()` to the next Kivy frame and switched to
  `self.ids.get(...)` for the host / status / list ids — Kivy ≥ 2.3
  fires `on_enter` before `ObservableDict` is fully populated for
  nested-BoxLayout ids, which raised the confusing
  ``'super' object has no attribute '__getattr__'``.

## 0.2.1 — 2026-04-29

### Fixed
- **Sync settings button now actually opens the daemon UI.**
  `azt_collab_client.open_server_ui()` spawns `python -m azt_collabd ui`
  with stderr redirected to `DEVNULL`, but per `README_NewClient.txt`
  peers do not symlink `azt_collabd`, so the child silently exits with
  `No module named azt_collabd` and the user sees nothing happen.
  Replaced the call with an in-app spawn that (a) augments
  `PYTHONPATH` with the sibling `../azt-collab` directory so the daemon
  is importable via the sister-app layout, and (b) captures
  stdout/stderr to a temp file and surfaces the failure (or a
  "running pid=N" confirmation) in the collab-status bar after a 1 s
  poll. The upstream `open_server_ui` is no longer imported.

## 0.2.0 — 2026-04-29

### Added — sister-app wiring (now actually pulls data from azt-collab)

- `main.py` imports `azt_collab_client` and calls
  `configure(app_id='azt-viewer')` + `check_server_compat()` on startup,
  surfacing the result in a new collab-status label below the toolbar.
- `_collab_attach()` runs after every successful `load_file`: it scans
  `list_projects()` for a project whose `lift_path` / `working_dir`
  matches the opened file; if none is found it registers one via
  `register_project(langcode, working_dir, lift_path)` (langcode taken
  from the first analang, falling back to the parent dir name).
- New toolbar buttons:
  - **Sync** — calls `request_sync()` and polls `poll_job` on a Kivy
    Clock interval, surfacing the translated `Result` (or a timeout
    message after 30 s).
  - **Sync settings** — calls `open_server_ui()` to launch the daemon
    UI; falls back to a status-line error on `desktop_only` /
    `spawn_failed`.
- `RootUI` gained `collab_status_text` (StringProperty) and
  `collab_ready` (BooleanProperty); the Sync button is disabled until
  a project is attached.

### Notes

- Step 1 of `README_NewClient.txt` (the symlink loop for
  `azt_collab_client`, `examples`, `android`, `azt_collabd_cleanup_drafts.xml`)
  is assumed to already be in place — no code change is needed for it.
- `azt_collabd` is *not* imported; this stays a pure peer client.

## 0.1.0 — 2026-04-28

Initial release. Implements `agenda.xml`.

### Added
- `lift_api.LiftAPI`: thin facade over `lift.LiftXML` exposing every method
  listed in `agenda.xml` (`getEntries`, `getEntryByGuid`, `getLanguages`,
  `getGlossLanguages`, `getHeadwords`, `getAllPOS`, `getEntriesByPOS`,
  `getAllSemanticDomains`, `getEntriesBySemanticDomain`, `searchByHeadword`,
  `searchByGloss`, `getGlosses`, `getRelationTypes`, `getRelations`,
  `getStats`).
- `main.py`: Kivy viewer with the layout described in `agenda.xml`:
  - Header (~18 % of screen) with file picker, stats line, and a
    full-text search bar (headword / gloss × language).
  - Left rail: tabbed filter panels for POS, Semantic Domains, Vernacular
    language, and Analysis/gloss language.
  - Middle: clickable entry list (capped at 500 visible items).
  - Right: detail view with lexical unit, citation, every sense
    (POS, glosses, definitions, examples, semantic domains), and the
    raw `<entry>` XML.
- `README.md` documenting the project and the API surface.
