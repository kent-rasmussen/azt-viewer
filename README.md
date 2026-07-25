# azt-viewer

Version: **0.14.0**

A simple LIFT-file viewer that doubles as a sister-app smoke test for
[`azt-collab`](../azt-collab/). It opens any LIFT lexicon and lets you
scroll through forms and glosses, jump by first letter, full-text
search across forms and glosses, and play any per-entry audio that
the lexicon carries.

## What it is

Two things in one small Kivy app:

1. **A LIFT reader.** Drop in any `.lift` file and get a single
   full-width list: each row is `▶ · form · POS · glosses` (one
   gloss per sense, joined). The leading green play cell is rendered
   as a canvas-drawn `Triangle` (font-independent, crisp at any DPI)
   and only appears for entries that carry a recorder-style
   `<form lang="*-x-audio">` filename — silent rows render an
   invisible placeholder so the column alignment stays uniform. A
   thin A‑Z rail on the left jumps the scroll to the first entry
   starting with a given letter. The header is one search field +
   a `Search` button (matches both headword and gloss across every
   language), a `Select project` button, and a `↻` refresh button
   that pulls from remote and re-renders.
2. **A peer-client demo for `azt-collab`.** The repo is laid out as a
   sister app per `README_NewClient.txt`: it symlinks `azt_collab_client`,
   `examples`, and `android/` from `../azt-collab/`. There is no bundled
   daemon — the viewer is a pure client. As of 0.3.0 the LIFT reader
   (`lift_api.py`) is self-contained and no longer depends on the
   desktop app's `lift.py`. As of 0.10.0 the header also exposes a
   "grant collaborator access" share-icon button (active when a
   project is loaded) that opens the canonical
   `azt_collab_client.ui.grant_collaborator_popup` — per-project
   GitHub invite per the client contract § 10.

## Layout

```
azt-viewer/
├── README.md                 ← this file
├── README_NewClient.txt      ← canonical sister-app setup notes
├── CHANGELOG.md
├── agenda.xml                ← UI/API spec we built to
├── buildozer.spec            ← Android build config (peer pattern)
├── main.py                   ← Kivy app
├── lift_api.py               ← self-contained LIFT reader + LiftAPI facade
├── azt_collab_client     -> ../azt-collab/azt_collab_client
├── examples              -> ../azt-collab/examples
├── android               -> ../azt-collab/android
└── manifest_extras.xml   -> ../azt-collab/android/manifest_extras_peer.xml
```

## Run it

```sh
python main.py /path/to/some.lift
```

Run with no argument and the viewer auto-loads the suite-wide
last-opened project (the langcode written to `$AZT_HOME/config.json`
by whichever peer most recently attached). If there is no recorded
project — or the recorded project's LIFT no longer exists — tap
**Select project** and the daemon (desktop) or installed server APK
(Android) presents its own project picker and hands back a
registered LIFT path.

## API exposed by `lift_api.LiftAPI`

This is the surface listed in `agenda.xml`. It wraps a local `LiftXML`
defined in the same file — pure stdlib, no dependency on the desktop
`azt/` tree. `Entry.audio_filename` (added in 0.7.0) is the recorder's
per-entry audio filename (the `<form lang="*-x-audio">` text inside
`<citation>` or, as a fallback, `<lexical-unit>`).

| Method | What it returns |
|--------|-----------------|
| `getEntries(offset=0, limit=None)` | Paginated list of all entries |
| `getEntryById(id)` | Single entry by ID, or `None` |
| `getEntryByGuid(guid)` | Single entry by GUID, or `None` |
| `getLanguages()` | Vernacular language codes |
| `getGlossLanguages()` | Analysis/gloss language codes |
| `getHeadwords(lang=None)` | List of `(lang, form, guid)` |
| `getAllPOS()` | `[(pos, count), …]` |
| `getEntriesByPOS(pos)` | Entries filtered by POS |
| `getAllSemanticDomains()` | `[(domain, count), …]` |
| `getEntriesBySemanticDomain(domain)` | Entries in a semantic domain |
| `searchByHeadword(query, lang=None)` | Substring match on lex-unit / citation |
| `searchByGloss(query, lang=None)` | Substring match on glosses |
| `getGlosses(lang)` | All glosses for a language |
| `getRelationTypes()` | `[(type, count), …]` |
| `getRelations(type=None)` | List of `{from, type, ref}` |
| `getStats()` | Aggregate counts dict |

## Sister-app wiring

The collab side follows `README_NewClient.txt` verbatim — peers link
`azt_collab_client` only, never `azt_collabd`. `examples/sister_app.py`
is the canonical reachability + register + sync demo.

The viewer is wired as a peer client (current contract: client
**0.28.x**, `MIN_SERVER_VERSION = 0.27.0`):

- On startup (after first paint, deferred 0.5 s) it calls
  `azt_collab_client.ui.bootstrap(...)` — the canonical 0.28.x
  one-call peer entry point. On Android, `bootstrap` runs
  `check_server_compat`, disambiguates "server APK absent" from
  "daemon unreachable" via `PackageManager.getPackageInfo`, and
  pops the appropriate Yes/No prompt:
  - **server APK absent** → "Install AZT Collaboration?" → on Yes,
    downloads the latest `azt_collab.apk` from
    `kent-rasmussen/azt-collab` and dispatches Android's system
    installer.
  - **server too old** → "Update AZT Collaboration?" → same install
    path.
  - **client too old** → probes the viewer's own latest release
    (`kent-rasmussen/azt-viewer`) → "Update A‑Z+T Viewer?" → self-
    installs.
  - Decline memory persists at
    `$AZT_HOME/config.json :: bootstrap.declined.<repo>=<version>`,
    so a "Not now" tap suppresses the prompt until upstream cuts a
    new version.
  - Desktop hosts no-op the bootstrap (no APKs to install).
  Status / progress strings ("Checking installation…",
  "Downloading 45 %…") route into the existing collab-status
  line below the search bar via `_log_bootstrap_status`. Buildozer
  requirement: `REQUEST_INSTALL_PACKAGES` in `android.permissions`
  (see `buildozer.spec.tmpl`).
- Bootstrap's `on_done` runs the viewer's startup RPCs
  (`_init_collab` for the compat status line and
  `_auto_load_last_project` for the suite-wide last-opened-project
  auto-load). 0.28.5+ guarantees `on_done` only fires when the
  daemon is reachable; 0.28.6 re-fires bootstrap after the system
  installer completes so `on_done` runs automatically post-install
  without a manual relaunch. Result: no "server unreachable" status
  flicker before the install popup, and no over-defensive
  try/except wrapping around the early RPCs.
- `_init_collab` only reports compat state — it does not draw a
  competing install popup. `bootstrap()` is the sole owner of the
  install/update flow.
- On opening a LIFT file it asks the daemon for a registered project
  whose `langcode` matches the picker's emitted `langcode` extra
  (Android) or whose `lift_path` / `working_dir` matches (desktop /
  CLI-arg flow). If none exists and the input is a regular path, it
  registers one keyed by the first analang via `register_project`.
- **Select project** (the toolbar button) calls
  `azt_collab_client.pick_project()` on a worker thread. On Android
  this dispatches an Intent to the server APK's PickerActivity; if
  the APK isn't installed the call returns
  `{'error': 'server_apk_not_installed'}` and the viewer surfaces
  that as a status-line error. Install is reached exclusively
  through the bootstrap prompt at launch (relaunch the app to
  re-trigger if the user previously declined; decline memory is
  per-version in `$AZT_HOME/config.json`).
- The header's `↻` refresh button calls
  `sync_project(langcode)` on a worker thread — per client contract
  § 17b (since client 0.43.0) `sync_project` is the user-gestured
  RPC: synchronous, returns `Result` directly, does commit + push
  + pull under one project lock, and retries transient transport
  failures internally (peers don't see `JOB_INTERRUPTED` on this
  path). Per § 12 peers do not pass `contributor` on the wire;
  the daemon resolves the committer from its store
  (`$AZT_HOME/config.json :: collab.contributor`) at commit time.
  When the worker thread returns, `_finish_refresh` reloads the
  LIFT from disk via `_refresh_in_place` per the client contract
  § 14 ("Smooth UI across reloads"): the user's scroll position
  and active search query are preserved across the refresh — sync
  is not a navigation event. The result is routed per § 17 (this
  is user-initiated sync; the viewer has no auto-sync path):
  `S.DATA_LOSS_RISK` / `S.COMMIT_REPEATEDLY_FAILED` always surface
  via the error popup (never silenced — these are data-loss-class
  signals, daemon may carry one through the viewer's sync attempt
  reflecting another peer's stuck commits on the shared project);
  `S.NOT_A_REPO` / `S.NO_REMOTE` / `S.AUTH_REQUIRED` /
  `S.CONTRIBUTOR_UNSET` / `S.WORK_OFFLINE_ENABLED` all call
  `open_server_ui()` so the user lands in the daemon's settings
  surface (which owns publish + GitHub Connect + identity + the
  work-offline toggle); `S.APP_NOT_INSTALLED` / `S.APP_SUSPENDED`
  / `S.REPO_NOT_AUTHORIZED` open the `url` param from the result
  directly (Android `Intent.ACTION_VIEW` / desktop
  `webbrowser.open`), falling back to `open_server_ui()` when no
  URL is present. Transient codes (`S.SERVER_UNAVAILABLE` /
  `S.SERVER_ERROR`) translate to the status line per the
  contract's explicit "do not route" guidance.
  `S.AUTH_REFRESH_STALE` piggybacks on whichever primary code came
  back: extracted up front via `translate_status` and appended to
  every routing-branch status line, so the deadline warning is
  never dropped when the primary code triggers a routing branch
  (the contract's hard rule on this).
- On launch (with no CLI arg), once `bootstrap.on_done` fires, the
  viewer reads `azt_collab_client.last_project()` and, if a langcode
  is recorded, resolves it via `open_project()` and lands on that
  LIFT automatically. The same suite-wide `$AZT_HOME/config.json`
  store is written by every peer that attaches to a project, so
  opening project X in the recorder makes the next viewer launch
  land on X (and vice versa). If `Project.lift_exists` is False
  (out-of-band wipe / external `rm`) the viewer falls through to a
  status message rather than crashing on a not-found.
- The same comparison runs on `App.on_resume` (client contract
  § 14a, since daemon 0.41.x): if `last_project()` differs from the
  currently-loaded project the viewer reloads through the shared
  `_load_project_by_langcode` helper. That catches the case where
  the user tapped "Switch project" in the daemon settings UI while
  the viewer was paused — without it, returning to the foreground
  would render the stale project.
- Per-entry audio playback (added in 0.7.0) resolves the sibling audio
  file via `azt_collab_client.audio_uri_for(self.api.filename, …)` —
  same call shape on desktop (returns
  `<lift_dir>/audio/<basename>`) and Android (returns
  `content://org.atoznback.aztcollab/<lang>/audio/<basename>`).
  Android plays through `MediaPlayer.setDataSource(ctx, Uri.parse(uri))`;
  desktop plays through Kivy's `SoundLoader`.
