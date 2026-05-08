"""azt-viewer: simple Kivy LIFT browser + azt-collab sister-app smoke test.

Usage:
    python main.py /path/to/some.lift

Run with no argument to get a project picker.
"""
__version__ = "0.9.0"
import os
import sys
import traceback

from kivy.app import App
from kivy.clock import Clock
from kivy.factory import Factory
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (
    BooleanProperty, ListProperty, ObjectProperty, StringProperty,
)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.popup import Popup

print("not done with imports")
from lift_api import LiftAPI

import azt_collab_client
from azt_collab_client import (
    S,
    audio_uri_for,
    check_server_compat,
    is_content_uri,
    last_project,
    list_projects,
    open_project,
    pick_project,
    poll_job,
    register_project,
    request_sync,
    set_last_project,
    translate_result,
)
from azt_collab_client.ui import icon_path

from appinfo import APP_NAME

APP_ID = 'azt-viewer'

ROW_HEIGHT_DP = 36
ROW_SPACING_DP = 1

ICON_SYNC = icon_path('sync_dark')


def _langcode_from_uri(uri):
    """Defence-in-depth fallback: pull a langcode-shaped segment out
    of a picker-emitted content URI.

    Shape: ``content://org.atoznback.aztcollab/<dir>/<file>.lift``,
    where ``<dir>`` *happens* to equal the langcode for clones whose
    upstream URL is itself the langcode. Not reliable in general
    (punycoded clone URLs, project renames, future dir/langcode
    splits break it).

    Modern daemons (`azt_collabd` ≥ 0.14.2) stamp the canonical
    langcode on the picker's result Intent as its own Bundle extra,
    so ``_handle_pick`` prefers ``result.get('langcode')`` and this
    URI parse only kicks in against an older daemon — kept as
    belt-and-braces. New peer→daemon issues go in
    ``azt_collab_client/NOTES_TO_DAEMON.md``, not in here.
    """
    if not is_content_uri(uri):
        return ''
    rest = uri[len('content://'):]
    parts = rest.split('/')
    # parts = ['org.atoznback.aztcollab', '<langcode>', '<file>.lift']
    if len(parts) >= 2 and parts[1]:
        return parts[1]
    return ''


class IconButton(ButtonBehavior, Image):
    """Image that behaves like a Button — used for the refresh icon."""
    pass

KV = '''
<EntryRow@BoxLayout>:
    form: ''
    ps: ''
    glosses: ''
    audio_filename: ''
    orientation: 'horizontal'
    size_hint_y: None
    height: dp(36)
    padding: dp(8), dp(2)
    spacing: dp(10)
    canvas.before:
        Color:
            rgba: 0.18, 0.18, 0.22, 1
        Rectangle:
            pos: self.pos
            size: self.size
    Button:
        size_hint_x: None
        width: dp(28)
        background_normal: ''
        background_color: 0.22, 0.45, 0.30, 1 if root.audio_filename else 0
        disabled: not root.audio_filename
        opacity: 1 if root.audio_filename else 0
        on_release: app.play_audio_for(root.audio_filename)
        canvas.after:
            Color:
                rgba: 1, 1, 1, 1 if root.audio_filename else 0
            Triangle:
                points:
                    [self.center_x - dp(4), self.center_y + dp(7),
                    self.center_x - dp(4), self.center_y - dp(7),
                    self.center_x + dp(7), self.center_y]
    Label:
        text: root.form
        bold: True
        size_hint_x: 0.32
        halign: 'left'
        valign: 'middle'
        text_size: self.width - dp(4), None
        shorten: True
        shorten_from: 'right'
    Label:
        text: root.ps
        color: 0.65, 0.7, 0.8, 1
        italic: True
        size_hint_x: None
        width: dp(70)
        halign: 'left'
        valign: 'middle'
        text_size: self.width - dp(4), None
        shorten: True
        shorten_from: 'right'
    Label:
        text: root.glosses
        size_hint_x: 1
        halign: 'left'
        valign: 'middle'
        text_size: self.width - dp(4), None
        shorten: True
        shorten_from: 'right'

<LetterButton@Button>:
    size_hint_y: None
    height: dp(20)
    background_normal: ''
    background_color: 0.13, 0.13, 0.17, 1
    color: 0.7, 0.75, 0.85, 1
    font_size: '11sp'

<RootUI>:
    orientation: 'vertical'

    # ---- header ----
    BoxLayout:
        size_hint_y: None
        height: self.minimum_height
        orientation: 'vertical'
        padding: dp(6)
        spacing: dp(4)
        canvas.before:
            Color:
                rgba: 0.10, 0.12, 0.16, 1
            Rectangle:
                pos: self.pos
                size: self.size
        BoxLayout:
            size_hint_y: None
            height: dp(32)
            spacing: dp(6)
            Button:
                text: 'Select project'
                size_hint_x: None
                width: dp(130)
                on_release: app.select_project()
            Label:
                id: stats_label
                text: root.stats_text
                halign: 'left'
                valign: 'middle'
                text_size: self.width, None
            IconButton:
                id: refresh_btn
                source: app.icon_sync_path
                size_hint_x: None
                width: dp(36)
                allow_stretch: True
                keep_ratio: True
                disabled: not root.collab_ready
                opacity: 0.35 if self.disabled else 1.0
                on_release: app.do_refresh()
        BoxLayout:
            size_hint_y: None
            height: dp(32)
            spacing: dp(6)
            TextInput:
                id: search_box
                multiline: False
                hint_text: 'search forms or glosses'
                on_text_validate: app.run_search()
            Button:
                text: 'Search'
                size_hint_x: None
                width: dp(90)
                on_release: app.run_search()
        Label:
            id: collab_label
            size_hint_y: None
            height: dp(18)
            text: root.collab_status_text
            halign: 'left'
            valign: 'middle'
            text_size: self.width, None
            color: 0.7, 0.75, 0.85, 1
            font_size: '11sp'

    # ---- body: A-Z jump rail + entry list ----
    BoxLayout:
        orientation: 'horizontal'
        BoxLayout:
            id: az_rail
            orientation: 'vertical'
            size_hint_x: None
            width: dp(28)
            padding: dp(2), dp(4)
            spacing: dp(1)
            canvas.before:
                Color:
                    rgba: 0.13, 0.13, 0.17, 1
                Rectangle:
                    pos: self.pos
                    size: self.size
        RecycleView:
            id: entry_rv
            viewclass: 'EntryRow'
            RecycleBoxLayout:
                default_size: None, dp(36)
                default_size_hint: 1, None
                size_hint_y: None
                height: self.minimum_height
                orientation: 'vertical'
                spacing: dp(1)
'''


class RootUI(BoxLayout):
    stats_text = StringProperty('No file loaded.')
    collab_status_text = StringProperty('collab: not connected')
    collab_ready = BooleanProperty(False)


class ViewerApp(App):
    api = ObjectProperty(None, allownone=True)
    current_entries = ListProperty([])
    project = ObjectProperty(None, allownone=True)
    icon_sync_path = StringProperty(ICON_SYNC)
    _sync_job_id = StringProperty('')

    def build(self):
        Builder.load_string(KV)
        self.root_ui = RootUI()
        self._letter_index = {}
        self._sound = None           # SoundLoader handle (desktop)
        self._media_players = []     # MediaPlayer refs (Android)
        return self.root_ui

    def on_start(self):
        # CLI-arg path doesn't need the daemon: load the file directly
        # and let _collab_attach handle (or skip) project registration
        # later when bootstrap completes.
        if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
            Clock.schedule_once(lambda dt: self.load_file(sys.argv[1]), 0)
        # One-shot install/update workflow. bootstrap() runs the
        # server-APK install/update prompts and the viewer's own
        # self-update probe in sequence; on Android only, on desktop
        # it fires on_done immediately. Defer one frame so the UI is
        # up before any popup. See azt_collab_client/CLAUDE.md.
        Clock.schedule_once(lambda dt: self._run_bootstrap(), 0.5)

    def _run_bootstrap(self):
        """Drive the suite-wide install/update workflow.

        Delegates to ``azt_collab_client.ui.bootstrap`` so the
        server-APK install/update prompts and the viewer's own
        self-update probe share one canonical implementation across
        every peer in the suite. Status callbacks route into the
        viewer's existing collab-status line; popups marshal to the
        UI thread inside the helper. ``on_done`` runs the viewer's
        startup RPCs once the daemon is confirmed reachable
        (client 0.28.5+ guarantees this — pre-0.28.5 fired
        ``on_done`` even with the install popup up, which forced
        peers into defensive try/except wrapping)."""
        from azt_collab_client.ui import bootstrap
        bootstrap(
            peer_repo='kent-rasmussen/azt-viewer',
            peer_version=__version__,
            peer_asset_filename='azt_viewer.apk',
            peer_display_name=APP_NAME,
            on_status=self._log_bootstrap_status,
            on_error=self._log_bootstrap_status,
            on_done=self._on_bootstrap_done,
        )

    def _on_bootstrap_done(self):
        """Bootstrap's terminal callback: daemon is reachable (or this
        is desktop and the helper short-circuited to no-op). Now run
        the startup RPCs that previously fired at t=0 and raced the
        install popup. Skips ``_auto_load_last_project`` if the user
        passed an explicit LIFT path on the CLI — that file's already
        loading."""
        self._init_collab()
        if not (len(sys.argv) > 1 and os.path.isfile(sys.argv[1])):
            self._auto_load_last_project()

    def _log_bootstrap_status(self, message):
        """Surface bootstrap progress / errors. Routes to the viewer's
        collab-status line if the UI is up, and prints to stderr so
        desktop devs and Android logcat see it too."""
        print(f'[bootstrap] {message}', file=sys.stderr)
        try:
            self.root_ui.collab_status_text = f'collab: {message}'
        except Exception:
            pass

    # ---------------- collab init -----------------
    def _init_collab(self):
        """Surface the server-compat handshake in the status line.

        Install/update prompts are owned by ``bootstrap()`` (scheduled
        from ``on_start``); this method only reports state. A
        ``server_unreachable`` here just means bootstrap will pop the
        "Install AZT Collaboration?" dialog momentarily — don't draw
        a competing popup or even tell the user to "tap to install"
        (bootstrap is about to ask)."""
        try:
            azt_collab_client.configure(app_id=APP_ID)
            compat = check_server_compat()
        except Exception as e:
            self.root_ui.collab_status_text = f'collab: error — {e}'
            return
        if compat.get('ok'):
            self.root_ui.collab_status_text = (
                f'collab: server {compat.get("server_version")} reachable')
        elif compat.get('error') == 'server_too_old':
            self.root_ui.collab_status_text = (
                f'collab: server too old '
                f'({compat.get("server_version")} < '
                f'{compat.get("min_required")}) — please update')
        elif compat.get('error') == 'client_too_old':
            self.root_ui.collab_status_text = (
                f'collab: this app is too old '
                f'(client {compat.get("client_version")} < '
                f'{compat.get("min_required")}) — please update azt-viewer')
        elif compat.get('error') == 'server_unreachable':
            self.root_ui.collab_status_text = 'collab: server unreachable'
        else:
            self.root_ui.collab_status_text = (
                f'collab: handshake failed — {compat.get("error", "unknown")}')

    # ---------------- auto-load last project -----------------
    def _auto_load_last_project(self):
        """Land on the suite-wide last-opened project if there is one.

        ``last_project()`` (client 0.19.0) reads the langcode written
        by whichever peer most recently attached — ours via
        ``_set_collab_ready`` or another peer (recorder, etc.) via the
        same shared ``$AZT_HOME/config.json`` store. Resolves the
        langcode to a current path/URI through ``open_project``.

        Both client calls swallow ``ServerUnavailable`` internally
        (returning ``''`` / ``None``); no peer-side try/except needed
        — gating this method behind ``bootstrap.on_done`` already
        guarantees the daemon is reachable on Android, and desktop
        no-ops fall through naturally."""
        langcode = last_project()
        if not langcode:
            return
        proj = open_project(langcode)
        if proj is None:
            return
        # Out-of-band wipe / external rm: daemon's stat shows the
        # canonical LIFT vanished. Fall through to the picker rather
        # than crash on a not-found.
        if not getattr(proj, 'lift_exists', True):
            self.root_ui.collab_status_text = (
                f'collab: last project "{proj.langcode}" — LIFT file '
                'no longer present, use Select project')
            return
        handle = self._peer_handle_for_project(proj)
        if not handle:
            return
        self.load_file(handle, analang=proj.langcode)

    @staticmethod
    def _peer_handle_for_project(project):
        """Return a path / URI string the peer's ``LiftHandle`` can open.

        Desktop: ``project.lift_path`` is a regular filesystem path the
        peer's UID can read. Android: the daemon's stored ``lift_path``
        lives in the server APK's private filesDir, which the viewer's
        UID can't ``open()`` — compose the canonical
        ``content://org.atoznback.aztcollab/<lang>/<file>.lift`` URI
        instead, matching the shape the picker emits."""
        try:
            from kivy.utils import platform
        except Exception:
            platform = ''
        if platform == 'android':
            basename = (os.path.basename(project.lift_path)
                        or f'{project.langcode}.lift')
            return (f'content://org.atoznback.aztcollab/'
                    f'{project.langcode}/{basename}')
        return project.lift_path or ''

    # ---------------- project picking -----------------
    def select_project(self):
        """Ask the daemon (desktop) or server APK (Android) to present
        the project picker. ``pick_project`` blocks, so it runs on a
        worker thread and posts the result back via ``Clock``."""
        self.root_ui.collab_status_text = 'collab: opening project picker…'
        import threading

        def _worker():
            try:
                result = pick_project()
            except Exception as ex:
                result = {'ok': False, 'error': 'spawn_failed',
                          'detail': f'{type(ex).__name__}: {ex}'}
            Clock.schedule_once(lambda dt: self._handle_pick(result), 0)

        threading.Thread(target=_worker, daemon=True).start()

    def _handle_pick(self, result):
        if result.get('ok'):
            path = result.get('path') or ''
            if not path:
                self.root_ui.collab_status_text = (
                    'collab: picker returned no path')
                return
            langcode = (result.get('langcode')
                        or _langcode_from_uri(path)
                        or None)
            self.load_file(path, analang=langcode)
            return
        err = result.get('error', 'unknown')
        if err == 'cancelled':
            self.root_ui.collab_status_text = (
                'collab: project pick cancelled')
            return
        if err == 'timeout':
            self.root_ui.collab_status_text = (
                'collab: project picker timed out')
            return
        detail = result.get('detail') or ''
        sep = ' — ' if detail else ''
        self.root_ui.collab_status_text = (
            f'collab: pick failed — {err}{sep}{detail}')

    def load_file(self, path, analang=None):
        try:
            self.api = LiftAPI(path, analang=analang)
        except Exception as e:
            traceback.print_exc()
            self._show_error(f'Failed to open {path}:\n{e}')
            return
        s = self.api.getStats()
        # ``filename`` may be a content:// URI — ``os.path.basename``
        # still returns the trailing ``<file>.lift`` segment for those.
        self.root_ui.stats_text = (
            f"{os.path.basename(s['filename'])}  •  "
            f"{s['entries']} entries  •  {s['senses']} senses"
        )
        self.set_entries(self.api.getEntries())
        # The picker (azt_collabd 0.14+) forwards its emitted langcode
        # through ``analang`` so it doubles as the collab match key.
        self._collab_attach(path, s.get('analangs') or [], langcode_hint=analang)

    # ---------------- collab project wiring -----------------
    def _collab_attach(self, lift_path, analangs, langcode_hint=None):
        """Associate the loaded LIFT with a registered project.

        ``langcode_hint`` is the picker's emitted langcode (forwarded
        from ``_handle_pick`` via ``load_file(analang=…)``). It's the
        only stable key on Android post-0.14: the picker now hands back
        a ``content://`` URI for ``lift_path`` whose textual form bears
        no relation to the daemon-side ``Project.lift_path`` (which
        lives under the server APK's private filesDir). Path-based
        matching still works on desktop and is kept as a fallback for
        the CLI-arg flow (``python main.py /path/to/foo.lift``)."""
        self.project = None
        self.root_ui.collab_ready = False
        try:
            existing = list_projects()
        except Exception as e:
            self.root_ui.collab_status_text = f'collab: list_projects failed — {e}'
            return

        match = None
        if langcode_hint:
            match = next(
                (p for p in existing if p.langcode == langcode_hint), None)
        if match is None and not is_content_uri(lift_path):
            abs_lift = os.path.abspath(lift_path)
            working_dir = os.path.dirname(abs_lift)
            match = next(
                (p for p in existing
                 if os.path.abspath(p.lift_path or '') == abs_lift
                 or os.path.abspath(p.working_dir or '') == working_dir),
                None,
            )
        if match is not None:
            self.project = match
            self._set_collab_ready()
            return

        if is_content_uri(lift_path):
            # Picker handed back a URI but the daemon's project list
            # doesn't include it (shouldn't happen — the picker only
            # emits URIs for projects it just created or registered).
            # Surface it in status; don't try to register, since
            # ``register_project`` needs a daemon-resolvable
            # ``working_dir``/``lift_path`` and we have neither.
            self.root_ui.collab_status_text = (
                'collab: opened LIFT via URI but no matching project — '
                'try Select project again')
            return

        abs_lift = os.path.abspath(lift_path)
        working_dir = os.path.dirname(abs_lift)
        langcode = (analangs[0] if analangs
                    else os.path.basename(working_dir) or 'demo')
        try:
            proj = register_project(langcode, working_dir, abs_lift)
        except Exception as e:
            self.root_ui.collab_status_text = (
                f'collab: register_project failed — {e}')
            return
        if proj is None:
            self.root_ui.collab_status_text = (
                f'collab: server refused to register {langcode}')
            return
        self.project = proj
        self._set_collab_ready()

    def _set_collab_ready(self):
        p = self.project
        self.root_ui.collab_ready = True
        self.root_ui.collab_status_text = (
            f'collab: project "{p.langcode}" — {p.working_dir} '
            f'(remote: {p.remote_url or "none"})'
        )
        try:
            set_last_project(p.langcode)
        except Exception as ex:
            print(f'[recent] set_last_project: {ex}', file=sys.stderr)

    # ---------------- refresh (sync + reload) -----------------
    def do_refresh(self):
        """Pull from remote, then reload the LIFT from disk.

        Replaces the old separate Sync button: this client is read-only,
        so the only meaningful sync is "fetch updates and re-render".
        """
        if self.project is None:
            if self.api:
                self.load_file(self.api.filename, analang=self.api.lift.analang)
            return
        langcode = self.project.langcode
        self.root_ui.collab_status_text = f'collab: refreshing {langcode}…'
        try:
            # Empty contributor: daemon's resolve_contributor() falls
            # back to the user-set display name in config.json.
            job_id = request_sync(langcode, contributor='')
        except Exception as e:
            self.root_ui.collab_status_text = f'collab: refresh failed — {e}'
            return
        if not job_id:
            self.root_ui.collab_status_text = (
                'collab: refresh failed — server unreachable')
            return
        self._sync_job_id = job_id
        self._sync_deadline = 30.0
        self._sync_started = 0.0
        self._sync_retried = False
        Clock.schedule_interval(self._poll_refresh_job, 0.5)

    def _poll_refresh_job(self, dt):
        self._sync_started += dt
        info = poll_job(self._sync_job_id) if self._sync_job_id else None
        if info is None:
            if self._sync_started >= self._sync_deadline:
                self.root_ui.collab_status_text = (
                    'collab: refresh — job lookup failed (server gone?)')
                return False
            return True
        if info['state'] != 'DONE':
            self.root_ui.collab_status_text = (
                f'collab: refresh {info["state"].lower()}…')
            if self._sync_started >= self._sync_deadline:
                self.root_ui.collab_status_text = (
                    'collab: refresh timed out waiting for server')
                return False
            return True
        result = info.get('result')
        # Daemon was killed mid-job (OOM / restart) and respawned; the
        # worker thread's state is gone. Spec: treat as transient and
        # retry the underlying op once. Single retry to bound the loop
        # — a second JOB_INTERRUPTED surfaces as a refresh failure.
        if (result and result.has(S.JOB_INTERRUPTED)
                and not getattr(self, '_sync_retried', False)):
            self._sync_retried = True
            try:
                new_id = request_sync(self.project.langcode, contributor='')
            except Exception as e:
                self.root_ui.collab_status_text = (
                    f'collab: refresh failed on retry — {e}')
                return False
            if not new_id:
                self.root_ui.collab_status_text = (
                    'collab: refresh failed on retry — server unreachable')
                return False
            self._sync_job_id = new_id
            self._sync_started = 0.0
            self.root_ui.collab_status_text = (
                'collab: server respawned mid-sync, retrying…')
            return True
        msg = translate_result(result) if result else 'no result'
        self.root_ui.collab_status_text = f'collab: refreshed — {msg}'
        if self.api:
            self.load_file(self.api.filename, analang=self.api.lift.analang)
        return False

    # ---------------- search -----------------
    def run_search(self):
        if not self.api:
            return
        q = self.root_ui.ids.search_box.text.strip()
        if not q:
            self.set_entries(self.api.getEntries())
            return
        head_hits = self.api.searchByHeadword(q)
        gloss_hits = self.api.searchByGloss(q)
        seen = set()
        combined = []
        for e in head_hits + gloss_hits:
            if e.guid in seen:
                continue
            seen.add(e.guid)
            combined.append(e)
        self.set_entries(combined)

    # ---------------- list rendering -----------------
    def set_entries(self, entries):
        self.current_entries = list(entries)
        api = self.api
        rv = self.root_ui.ids.entry_rv
        if api is None:
            rv.data = []
            self._letter_index = {}
            self._populate_az_rail()
            return
        langs = api.getLanguages()
        glosslangs = api.getGlossLanguages()
        rows = []
        letter_index = {}
        for i, e in enumerate(self.current_entries):
            form = ''
            for l in langs:
                t = e.lx.textvaluebylang(l) or e.lc.textvaluebylang(l)
                if t:
                    form = t
                    break
            ps = ''
            for s in e.senses:
                p = s.psvalue()
                if p:
                    ps = p
                    break
            parts = []
            for s in e.senses:
                for l in glosslangs:
                    g = s.glossbylang(l)
                    if g:
                        parts.append(f'{l}: {g}')
                        break
            glosses = '  ·  '.join(parts)
            rows.append({
                'form': form,
                'ps': ps,
                'glosses': glosses,
                'audio_filename': getattr(e, 'audio_filename', '') or '',
            })
            if form:
                letter = form[:1].upper()
                letter_index.setdefault(letter, i)
        rv.data = rows
        rv.scroll_y = 1.0
        self._letter_index = letter_index
        self._populate_az_rail()

    def _populate_az_rail(self):
        rail = self.root_ui.ids.az_rail
        rail.clear_widgets()
        if not self._letter_index:
            return
        for letter in sorted(self._letter_index.keys()):
            b = Factory.LetterButton(text=letter)
            b.bind(on_release=lambda inst, L=letter: self._scroll_to_letter(L))
            rail.add_widget(b)

    def _scroll_to_letter(self, letter):
        rv = self.root_ui.ids.entry_rv
        n = len(rv.data)
        if n == 0:
            return
        target = self._letter_index.get(letter, 0)
        row_h = dp(ROW_HEIGHT_DP) + dp(ROW_SPACING_DP)
        total = n * row_h
        view_h = max(1.0, rv.height)
        scrollable = total - view_h
        if scrollable <= 0:
            rv.scroll_y = 1.0
            return
        offset = target * row_h
        rv.scroll_y = max(0.0, min(1.0, 1.0 - offset / scrollable))

    # ---------------- audio playback -----------------
    def play_audio_for(self, basename):
        """Play the audio file ``basename`` belonging to the currently
        loaded LIFT. Resolves to a sibling ``audio/<basename>`` URI on
        Android (server APK provider) or a path on desktop, mirroring
        the recorder's ``play_audio`` dispatch."""
        if not basename or not self.api:
            return
        try:
            target = audio_uri_for(self.api.filename, basename)
        except Exception as ex:
            print(f'[audio] resolve {basename!r} failed: {ex}',
                  file=sys.stderr)
            return
        try:
            from kivy.utils import platform
        except Exception:
            platform = ''
        if platform == 'android':
            self._play_android(target)
        else:
            self._play_desktop(target)

    def _play_android(self, target):
        try:
            from jnius import autoclass
            MediaPlayer = autoclass('android.media.MediaPlayer')
            mp = MediaPlayer()
            if isinstance(target, str) and target.startswith('content://'):
                Uri = autoclass('android.net.Uri')
                PythonActivity = autoclass(
                    'org.kivy.android.PythonActivity')
                mp.setDataSource(PythonActivity.mActivity, Uri.parse(target))
            else:
                mp.setDataSource(target)
            mp.prepare()
            # Hold a ref so the player isn't GC'd while it plays;
            # release on poll once it finishes.
            self._media_players.append(mp)
            mp.start()

            def _check(dt, _mp=mp):
                try:
                    if _mp.isPlaying():
                        return True
                except Exception:
                    pass
                try:
                    _mp.release()
                except Exception:
                    pass
                if _mp in self._media_players:
                    self._media_players.remove(_mp)
                return False

            Clock.schedule_interval(_check, 0.25)
        except Exception as ex:
            print(f'[audio] android play failed: {ex}', file=sys.stderr)

    def _play_desktop(self, target):
        try:
            from kivy.core.audio import SoundLoader
        except Exception as ex:
            print(f'[audio] SoundLoader unavailable: {ex}', file=sys.stderr)
            return
        prev = self._sound
        if prev is not None:
            try:
                prev.stop()
                prev.unload()
            except Exception:
                pass
            self._sound = None
        sound = SoundLoader.load(target)
        if not sound:
            print(f'[audio] failed to load {target!r}', file=sys.stderr)
            return
        # Persist; SDL2 stops if the SoundLoader object is GC'd.
        self._sound = sound
        sound.play()

    def _show_error(self, msg):
        Popup(title='Error',
              content=Label(text=msg),
              size_hint=(0.7, 0.4)).open()


if __name__ == '__main__':
    ViewerApp().run()
