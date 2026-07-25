"""azt-viewer: simple Kivy LIFT browser + azt-collab sister-app smoke test.

Usage:
    python main.py /path/to/some.lift

Run with no argument to get a project picker.
"""
__version__ = "0.18.2"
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
    cawl_cache_status,
    is_content_uri,
    last_project,
    list_projects,
    open_project,
    open_server_ui,
    pick_project,
    register_project,
    set_last_project,
    sync_project,
    translate_result,
    translate_status,
)
from azt_collab_client.ui import icon_path

from appinfo import APP_NAME

APP_ID = 'azt-viewer'

ROW_HEIGHT_DP = 36
ROW_SPACING_DP = 1

ICON_SYNC = icon_path('sync_dark')
ICON_SHARE = icon_path('share_dark')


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
            IconButton:
                id: invite_btn
                source: app.icon_share_path
                size_hint_x: None
                width: dp(36)
                allow_stretch: True
                keep_ratio: True
                disabled: not root.collab_ready
                opacity: 0.35 if self.disabled else 1.0
                on_release: app.grant_collaborator()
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
        Label:
            id: cache_label
            size_hint_y: None
            height: dp(18) if root.cache_status_text else 0
            opacity: 1 if root.cache_status_text else 0
            text: root.cache_status_text
            halign: 'left'
            valign: 'middle'
            text_size: self.width, None
            color: 0.7, 0.85, 0.7, 1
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
    cache_status_text = StringProperty('')
    collab_ready = BooleanProperty(False)


class ViewerApp(App):
    title = APP_NAME
    api = ObjectProperty(None, allownone=True)
    current_entries = ListProperty([])
    project = ObjectProperty(None, allownone=True)
    icon_sync_path = StringProperty(ICON_SYNC)
    icon_share_path = StringProperty(ICON_SHARE)

    def build(self):
        # Pre-warm the AZT collab service binding so the daemon's
        # lazy-spawn overlaps with our Kivy initialisation rather
        # than serializing after it. Required by the client contract
        # § 3 ("Required: pre-warm in App.build()") since 0.33.0,
        # gated on ram_tier per § 18: on ≤ 3 GB devices the prewarm
        # cost outweighs the overlap savings, so skip.
        from azt_collab_client.ui.bootstrap import prewarm
        try:
            from azt_collab_client.lowpower import ram_tier
            tier = ram_tier()
        except Exception:
            tier = 'mid'
        if tier != 'low':
            prewarm()
        else:
            print('[boot] prewarm skipped — ram_tier=low',
                  file=sys.stderr)
        # Diagnostic line for the multi-density splash picker — the
        # client contract § 18 expects this on every peer so a
        # combined logcat can verify the right drawable bucket
        # landed without on-device PIL-rescale.
        try:
            from azt_collab_client.lowpower import log_presplash_variant
            log_presplash_variant(tag='presplash')
        except Exception as ex:
            print(f'[presplash] log helper unavailable: {ex}',
                  file=sys.stderr)
        Builder.load_string(KV)
        self.root_ui = RootUI()
        self._letter_index = {}
        self._sound = None           # SoundLoader handle (desktop)
        self._media_players = []     # MediaPlayer refs (Android)
        self._cache_status_event = None
        self._cache_status_langcode = None
        self._cache_status_last = None
        return self.root_ui

    def on_start(self):
        # Hard rule 7: identity / provider routing must be set before
        # the first client RPC. bootstrap() will issue
        # check_server_compat() momentarily, so configure goes here
        # synchronously. Currently a no-op upstream — calling it is
        # the contract.
        azt_collab_client.configure(app_id=APP_ID)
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
        UI thread inside the helper. ``on_done`` is wired straight
        to ``_auto_load_last_project`` per the contract — client
        0.28.5+ guarantees on_done only fires when the daemon is
        reachable, so no defensive try/except is needed in the
        first RPC."""
        from azt_collab_client.ui import bootstrap
        bootstrap(
            peer_repo='kent-rasmussen/azt-viewer',
            peer_version=__version__,
            # peer_asset_filename omitted — derived at runtime from
            # the running peer's Android package name (= aztviewer.apk
            # for org.atoznback.aztviewer). The suite convention is
            # "Android package no separator"; hardcoding the
            # underscore form (`azt_viewer.apk`) is the
            # documented anti-pattern that 404s self-update.
            peer_display_name=APP_NAME,
            on_status=self._log_bootstrap_status,
            on_error=self._log_bootstrap_status,
            on_done=self._auto_load_last_project,
        )

    def _log_bootstrap_status(self, message):
        """Surface bootstrap progress / errors. Routes to the viewer's
        collab-status line if the UI is up, and prints to stderr so
        desktop devs and Android logcat see it too."""
        print(f'[bootstrap] {message}', file=sys.stderr)
        try:
            self.root_ui.collab_status_text = f'collab: {message}'
        except Exception:
            pass

    # ---------------- auto-load last project -----------------
    def _auto_load_last_project(self):
        """Bootstrap's ``on_done`` callback. Land on the suite-wide
        last-opened project if there is one.

        ``last_project()`` (client 0.19.0) reads the langcode written
        by whichever peer most recently attached — ours via
        ``_set_collab_ready`` or another peer (recorder, etc.) via the
        same shared ``$AZT_HOME/config.json`` store. Resolves the
        langcode to a current path/URI through ``open_project``.

        Both client calls swallow ``ServerUnavailable`` internally
        (returning ``''`` / ``None``); no peer-side try/except needed
        — client 0.28.5+ guarantees ``on_done`` only fires on the
        healthy path (server reachable + peer current).

        Skips when the user passed an explicit LIFT path on the
        CLI — that file's already loading from ``on_start`` and
        we don't want to clobber it with the recorded last
        project."""
        if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
            return
        self._load_project_by_langcode(last_project())

    def _load_project_by_langcode(self, langcode):
        """Resolve a daemon langcode to a peer-loadable handle and
        open the LIFT. Shared between bootstrap's `on_done`
        callback and `on_resume`'s § 14a reconciliation. Returns
        ``True`` on a successful load, ``False`` otherwise (no
        langcode, daemon unreachable, file gone, etc.) — callers
        that want to fall through to the picker on failure check
        the return value."""
        if not langcode:
            return False
        proj = open_project(langcode)
        if proj is None:
            return False
        # Out-of-band wipe / external rm: daemon's stat shows the
        # canonical LIFT vanished. Surface and bail; the user can
        # use Select project.
        if not getattr(proj, 'lift_exists', True):
            self.root_ui.collab_status_text = (
                f'collab: project "{proj.langcode}" — LIFT file '
                'no longer present, use Select project')
            return False
        handle = self._peer_handle_for_project(proj)
        if not handle:
            return False
        self.load_file(handle, analang=proj.langcode)
        return True

    # ---------------- on_resume: § 14a reconciliation -----------------
    def on_resume(self):
        """Reconcile with the daemon's ``last_project()`` when the
        peer returns to the foreground. Required by the client
        contract § 14a since daemon 0.41.x: the user may have
        switched projects from elsewhere (the daemon settings UI's
        "Switch project" button, or any future path that calls
        ``daemon.set_last_langcode(new)``) and the peer needs to
        catch up rather than render the old project. Cheap in-
        memory dict lookup daemon-side; wrap in try/except so a
        transient transport failure leaves the current view
        alone."""
        if self.project is None:
            # No project loaded — initial state or CLI-only mode.
            # Don't trigger a daemon load from a resume event;
            # let the normal load flow continue.
            return
        try:
            server_langcode = (last_project() or '').strip()
        except Exception:
            return
        if not server_langcode:
            return
        peer_langcode = (self.project.langcode or '').strip()
        if server_langcode == peer_langcode:
            return
        print(f'[on_resume] daemon last_project={server_langcode!r} '
              f'differs from peer langcode={peer_langcode!r}; '
              f'reloading', file=sys.stderr)
        self._load_project_by_langcode(server_langcode)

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
            langcode = result.get('langcode') or None
            self.load_file(path, analang=langcode)
            return
        err = result.get('error', 'unknown')
        if err == 'cancelled':
            # Per the client contract § 5: picker emits cancelled
            # only when it had no last_project to auto-resume to —
            # i.e. brand-new install, user backed out. The viewer is
            # in an unusable state (no project loaded); closing the
            # app is the right action so next launch is a clean
            # retry.
            if not last_project():
                App.get_running_app().stop()
                return
            # Defensive: returning user with a recorded last_project
            # — the picker shouldn't have emitted cancelled. Surface
            # the anomaly in status and continue.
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
        # Daemon auto-fires cawl.auto_prefetch from _touch_project on
        # every langcode-bound RPC (since client 0.41.21), so the
        # cache warm has *already* started server-side by the time we
        # get here. Per § 10 the peer's obligation is the
        # user-visible progress indicator: keep the "don't disconnect"
        # phrasing in front of the user so they don't kill the warm
        # by toggling Wi-Fi between gestures.
        self._start_cawl_warm(p.langcode)

    # ---------------- CAWL prefetch indicator (§ 10) -----------------
    def _start_cawl_warm(self, langcode):
        """Begin the 1 Hz cache-status poll for ``langcode``. Cancels
        any prior poll so a project switch points us at the new one."""
        self._stop_cawl_warm()
        self._cache_status_langcode = langcode
        self._cache_status_last = None
        self._cache_status_event = Clock.schedule_interval(
            lambda _dt: self._tick_cache_status(), 1.0)
        self._tick_cache_status()

    def _stop_cawl_warm(self):
        ev = self._cache_status_event
        if ev is not None:
            try:
                ev.cancel()
            except Exception:
                pass
        self._cache_status_event = None
        self._cache_status_langcode = None
        self.root_ui.cache_status_text = ''

    def _tick_cache_status(self):
        langcode = self._cache_status_langcode
        if not langcode:
            return
        try:
            status = cawl_cache_status(langcode)
        except Exception as ex:
            print(f'[cache-status] poll failed: {ex}', file=sys.stderr)
            return
        cached = status.get('cached', 0)
        total = status.get('total', 0)
        offline = status.get('offline', False)
        circuit_open = status.get('circuit_open', False)
        # Log on state change only — a 1 Hz log of unchanged values
        # is just noise.
        key = (cached, total, offline, circuit_open)
        if key != self._cache_status_last:
            print(f'[cache-status] {cached}/{total} '
                  f'offline={offline} circuit_open={circuit_open}',
                  file=sys.stderr)
            self._cache_status_last = key
        if total == 0:
            # Pre-0.41.21 daemon (no prefetch data) or no images in
            # this project — hide the indicator but keep polling in
            # case the daemon-side state catches up.
            self.root_ui.cache_status_text = ''
            return
        if cached >= total:
            self._stop_cawl_warm()
            return
        # Keep polling while offline / circuit_open — daemon's
        # scheduler edge will re-fire auto_prefetch on the
        # offline→online transition and our running poll lets the
        # banner flip back to live progress automatically.
        if offline:
            self.root_ui.cache_status_text = (
                f'Image cache: {cached} / {total} '
                f'(offline — will resume when online)')
        elif circuit_open:
            self.root_ui.cache_status_text = (
                f'Image cache: {cached} / {total} '
                f'(paused — connectivity lost)')
        else:
            self.root_ui.cache_status_text = (
                f'Caching images: {cached} / {total} '
                f'(network in use — please stay online)')

    # ---------------- grant collaborator -----------------
    def grant_collaborator(self):
        """Open the GitHub-collaborator-invite popup for the current
        project. Per the client contract § 10
        the popup is per-project (not global) and looks the project
        up server-side via `project_status(langcode)`, so we hand it
        the current langcode and let it surface the
        NO_REMOTE / NOT_GITHUB_REMOTE / AUTH_REQUIRED states."""
        from azt_collab_client.ui import grant_collaborator_popup
        if self.project is None:
            self.root_ui.collab_status_text = (
                'collab: no project loaded')
            return
        grant_collaborator_popup(langcode=self.project.langcode)

    # ---------------- refresh (sync + reload) -----------------
    def do_refresh(self):
        """Pull from remote, then reload the LIFT from disk.

        Replaces the old separate Sync button: this client is read-only,
        so the only meaningful sync is "fetch updates and re-render".

        Per § 17b (client 0.43.0+) ``sync_project`` is the user-
        gestured RPC: synchronous, returns ``Result`` directly, does
        commit + push + pull under one project lock and retries
        transient transport failures internally (peers don't see
        ``JOB_INTERRUPTED`` on this path). ``request_sync`` /
        ``commit_project`` is now commit-only and never pulls — the
        wrong call for a viewer that wants remote updates.

        ``sync_project`` blocks on the network, so we run it on a
        worker thread and post the result back via ``Clock``.
        """
        if self.project is None:
            if self.api:
                self._refresh_in_place()
            return
        langcode = self.project.langcode
        self.root_ui.collab_status_text = f'collab: refreshing {langcode}…'
        import threading

        def _worker():
            try:
                result = sync_project(langcode)
            except Exception as ex:
                Clock.schedule_once(
                    lambda dt, e=ex: self._finish_refresh(None, e), 0)
                return
            Clock.schedule_once(
                lambda dt: self._finish_refresh(result, None), 0)

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_refresh(self, result, exc):
        """UI-thread tail of ``do_refresh``. Routes the synchronous
        ``sync_project`` ``Result`` per § 17 of the client contract,
        then re-renders the LIFT if the refresh hadn't bailed earlier.
        ``exc`` carries an unexpected exception (transport wrappers
        normally translate failures into ``SERVER_UNAVAILABLE`` /
        ``SERVER_ERROR`` statuses)."""
        if exc is not None:
            self.root_ui.collab_status_text = f'collab: refresh failed — {exc}'
            return
        # § 17: DATA_LOSS_RISK and COMMIT_REPEATEDLY_FAILED MUST be
        # surfaced — they signal "files written on this device aren't
        # reaching git history", which is data-loss-class severity.
        # The viewer is read-only and never commits itself, but the
        # daemon retries stuck commits in the background, so a viewer-
        # triggered sync may carry a status reflecting a recorder-side
        # failure on the same project. Pop the translated message so
        # the user is told to investigate before more files accumulate.
        if result:
            for s in result.statuses:
                if s.code in (S.DATA_LOSS_RISK,
                              S.COMMIT_REPEATEDLY_FAILED):
                    self._show_error(translate_status(s))
        # Per the client contract § 17, AUTH_REFRESH_STALE piggybacks
        # on the primary code (PUSHED + STALE, NOT_A_REPO + STALE,
        # etc.). Extract it BEFORE the routing branches consume the
        # result so the deadline warning isn't silently dropped on the
        # way to the sync-settings page. ``_status_with_stale``
        # appends the translated deadline message to whichever status
        # line the routing branch sets.
        stale_msg = ''
        if result:
            stale = next((s for s in result.statuses
                          if s.code == S.AUTH_REFRESH_STALE), None)
            if stale is not None:
                stale_msg = translate_status(stale)

        def _status_with_stale(primary):
            return (f'collab: {primary}'
                    + (f' · {stale_msg}' if stale_msg else ''))

        # User-initiated sync routes config-class failures to the
        # place where they can be fixed. The viewer has no internal
        # publish-settings / GitHub-Connect screens — the server
        # APK's settings UI owns both — so route there via
        # open_server_ui(). APP_NOT_INSTALLED / APP_SUSPENDED /
        # REPO_NOT_AUTHORIZED additionally carry a ``url`` param
        # pointing at the GitHub page that fixes the install state;
        # open that directly when present.
        if result and result.has_any(S.NOT_A_REPO, S.NO_REMOTE):
            self.root_ui.collab_status_text = _status_with_stale(
                'project not yet published — opening sync settings')
            open_server_ui()
            return
        if result and result.has(S.AUTH_REQUIRED):
            self.root_ui.collab_status_text = _status_with_stale(
                'GitHub sign-in required — opening sync settings')
            open_server_ui()
            return
        if result and result.has(S.CONTRIBUTOR_UNSET):
            # § 17: user-initiated sync with no committer name yet
            # configured routes to the daemon settings UI where the
            # name can be set. The daemon refuses the commit until
            # then; the viewer is read-only and isn't blocked by
            # this, but a future write peer would be, so push the
            # user toward setting the name now.
            self.root_ui.collab_status_text = _status_with_stale(
                'committer name not set — opening sync settings')
            open_server_ui()
            return
        if result and result.has(S.WORK_OFFLINE_ENABLED):
            # § 17b (0.43.0+): user explicitly turned the daemon's
            # work-offline toggle on, then tapped Sync. Surface the
            # translated message and route to the daemon settings
            # UI's work-offline toggle. Auto-sync paths never see
            # this code — only the user Sync button.
            self.root_ui.collab_status_text = _status_with_stale(
                translate_result(result))
            open_server_ui()
            return
        if result and result.has_any(
                S.APP_NOT_INSTALLED, S.APP_SUSPENDED,
                S.REPO_NOT_AUTHORIZED):
            url = self._result_param(result, 'url')
            if url:
                self._open_url(url)
                self.root_ui.collab_status_text = _status_with_stale(
                    f'GitHub authorization needed — opened {url}')
            else:
                self.root_ui.collab_status_text = _status_with_stale(
                    'GitHub authorization needed — '
                    'opening sync settings')
                open_server_ui()
            return
        # SERVER_UNAVAILABLE / SERVER_ERROR / AUTH_REFRESH_STALE all
        # fall through to the translated status line: the contract
        # explicitly says NOT to route on those (no user-fixable
        # config for the first two; the AUTH_REFRESH_STALE toast text
        # already names the next step). Success codes (PUSHED, PULLED,
        # NOTHING_TO_COMMIT, …) also land here. ``translate_result``
        # already concatenates AUTH_REFRESH_STALE into the rendered
        # text on this path, so no separate stale append needed.
        msg = translate_result(result) if result else 'no result'
        self.root_ui.collab_status_text = f'collab: refreshed — {msg}'
        if self.api:
            self._refresh_in_place()

    def _refresh_in_place(self):
        """Reload the LIFT from disk and re-render preserving the
        user's anchor (scroll position + active search query). Per
        the client contract § 11 "Smooth UI across reloads": sync
        is not a navigation event — same context, fresh content.

        Skips `_collab_attach` because the attached project hasn't
        changed (refresh only updates the bytes); ``load_file``
        would re-issue ``list_projects()`` and reset
        ``stats_text`` / ``collab_status_text`` to a fresh-load
        shape, which counts as the kind of navigation the
        contract prohibits."""
        if not self.api:
            return
        rv = self.root_ui.ids.entry_rv
        search_box = self.root_ui.ids.search_box
        saved_scroll_y = rv.scroll_y
        saved_query = search_box.text.strip()
        try:
            self.api = LiftAPI(self.api.filename,
                               analang=self.api.lift.analang)
        except Exception as e:
            traceback.print_exc()
            self._show_error(f'Refresh re-parse failed: {e}')
            return
        s = self.api.getStats()
        self.root_ui.stats_text = (
            f"{os.path.basename(s['filename'])}  •  "
            f"{s['entries']} entries  •  {s['senses']} senses"
        )
        if saved_query:
            head_hits = self.api.searchByHeadword(saved_query)
            gloss_hits = self.api.searchByGloss(saved_query)
            seen = set()
            entries = []
            for e in head_hits + gloss_hits:
                if e.guid in seen:
                    continue
                seen.add(e.guid)
                entries.append(e)
            self.set_entries(entries)
        else:
            self.set_entries(self.api.getEntries())
        # ``set_entries`` resets scroll_y to 1.0; restore the user's
        # anchor after the new data lays out. Defer one frame so the
        # RecycleView has computed its new heights before the scroll
        # value is applied.
        Clock.schedule_once(
            lambda dt: setattr(rv, 'scroll_y', saved_scroll_y), 0)

    @staticmethod
    def _result_param(result, key):
        """First ``params[key]`` found across the result's statuses,
        or empty string. Mirrors the contract's example use of
        ``result.first_param('url')`` — the Result class itself
        doesn't expose that accessor, so we walk the statuses
        list ourselves."""
        for s in result.statuses:
            v = s.params.get(key)
            if v:
                return v
        return ''

    def _open_url(self, url):
        """Open a URL in the platform browser. On Android dispatches
        ``Intent.ACTION_VIEW`` to whatever the user's default browser
        is; on desktop uses ``webbrowser.open``."""
        try:
            from kivy.utils import platform
        except Exception:
            platform = ''
        if platform == 'android':
            try:
                from jnius import autoclass, cast
                Intent = autoclass('android.content.Intent')
                Uri = autoclass('android.net.Uri')
                PythonActivity = autoclass(
                    'org.kivy.android.PythonActivity')
                intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                ctx = cast('android.content.Context',
                           PythonActivity.mActivity)
                ctx.startActivity(intent)
                return
            except Exception as ex:
                print(f'[viewer] open_url android failed: {ex}',
                      file=sys.stderr)
                return
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception as ex:
            print(f'[viewer] open_url desktop failed: {ex}',
                  file=sys.stderr)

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
