# azt-viewer

Version: **0.6.0**

A simple LIFT-file viewer that doubles as a sister-app smoke test for
[`azt-collab`](../azt-collab/). It opens any LIFT lexicon and lets you
scroll through forms and glosses, jump by first letter, and full-text
search across forms and glosses.

## What it is

Two things in one small Kivy app:

1. **A LIFT reader.** Drop in any `.lift` file and get a single
   full-width list: each row is `form · POS · glosses` (one per sense,
   joined). A thin A‑Z rail on the left jumps the scroll to the first
   entry starting with a given letter. The header is one search field +
   a `Search` button (matches both headword and gloss across every
   language), a `Select project` button, and a `↻` refresh button that
   pulls from remote and re-renders.
2. **A peer-client demo for `azt-collab`.** The repo is laid out as a
   sister app per `README_NewClient.txt`: it symlinks `azt_collab_client`,
   `examples`, and `android/` from `../azt-collab/`. There is no bundled
   daemon — the viewer is a pure client. As of 0.3.0 the LIFT reader
   (`lift_api.py`) is self-contained and no longer depends on the
   desktop app's `lift.py`.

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

Run with no argument and tap **Select project** — the daemon (desktop)
or installed server APK (Android) presents its own project picker and
hands back a registered LIFT path.

## API exposed by `lift_api.LiftAPI`

This is the surface listed in `agenda.xml`. It wraps a local `LiftXML`
defined in the same file — pure stdlib, no dependency on the desktop
`azt/` tree.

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

The viewer is wired as a peer client:

- On startup it calls `azt_collab_client.configure(app_id='azt-viewer')`
  and `check_server_compat()` and surfaces the result in a status line
  under the search bar.
- On opening a LIFT file it asks the daemon for a registered project
  whose `lift_path` or `working_dir` matches; if none exists it
  registers one keyed by the first analang (or the parent dir name)
  via `register_project`.
- The header's `↻` refresh button calls `request_sync`, polls
  `poll_job` to completion, and reloads the LIFT from disk so the
  read-only client picks up remote changes. Sync settings are reached
  through the daemon UI / server APK directly — there is no longer a
  separate button for them in the viewer.
- On launch (with no CLI arg) the viewer reads
  `azt_collab_client.last_project()` and, if a langcode is recorded,
  resolves it via `open_project()` and lands on that LIFT
  automatically. The same suite-wide `$AZT_HOME/config.json` store is
  written by every peer that attaches to a project, so opening project
  X in the recorder makes the next viewer launch land on X (and vice
  versa).
