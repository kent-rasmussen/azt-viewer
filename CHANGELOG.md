# Changelog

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
