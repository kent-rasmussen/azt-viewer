"""azt-viewer: simple Kivy LIFT browser + azt-collab sister-app smoke test.

Usage:
    python main.py /path/to/some.lift

Run with no argument to get a file picker.
"""
__version__ = "0.3.0"
import os
import sys
import traceback

from kivy.app import App
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.properties import (
    BooleanProperty, ListProperty, ObjectProperty, StringProperty,
)
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.label import Label
from kivy.uix.popup import Popup

print("not done with imports")
from lift_api import LiftAPI

import azt_collab_client
from azt_collab_client import (
    check_server_compat,
    list_projects,
    poll_job,
    register_project,
    request_sync,
    translate_result,
    SERVER_APK_INSTALL_URL
)
from azt_collab_client.rpc import ServerUnavailable

APP_ID = 'azt-viewer'

KV = '''
<EntryRow@Button>:
    size_hint_y: None
    height: '36dp'
    halign: 'left'
    valign: 'middle'
    text_size: self.width - dp(12), None
    background_normal: ''
    background_color: (0.18, 0.18, 0.22, 1) if self.state == 'normal' else (0.30, 0.45, 0.65, 1)

<FilterButton@ToggleButton>:
    size_hint_y: None
    height: '32dp'
    halign: 'left'
    valign: 'middle'
    text_size: self.width - dp(12), None

<RootUI>:
    orientation: 'vertical'

    # ---- header (search bar + stats) — capped at ~18% of screen ----
    BoxLayout:
        id: header
        size_hint_y: 0.18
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
            height: '32dp'
            spacing: dp(6)
            Button:
                text: 'Open LIFT…'
                size_hint_x: None
                width: '110dp'
                on_release: app.pick_file()
            Label:
                id: stats_label
                text: root.stats_text
                halign: 'left'
                valign: 'middle'
                text_size: self.width, None
            Button:
                text: 'Sync'
                size_hint_x: None
                width: '70dp'
                disabled: not root.collab_ready
                on_release: app.do_sync()
            Button:
                text: 'Sync settings'
                size_hint_x: None
                width: '120dp'
                on_release: app.open_sync_settings()
        Label:
            id: collab_label
            size_hint_y: None
            height: '20dp'
            text: root.collab_status_text
            halign: 'left'
            valign: 'middle'
            text_size: self.width, None
            color: 0.8, 0.85, 0.95, 1
        BoxLayout:
            size_hint_y: None
            height: '32dp'
            spacing: dp(6)
            Spinner:
                id: search_field
                text: 'headword'
                values: ('headword', 'gloss')
                size_hint_x: None
                width: '110dp'
            Spinner:
                id: search_lang
                text: '(any lang)'
                values: ['(any lang)']
                size_hint_x: None
                width: '120dp'
            TextInput:
                id: search_box
                multiline: False
                hint_text: 'Type and press Enter…'
                on_text_validate: app.run_search()
            Button:
                text: 'Search'
                size_hint_x: None
                width: '90dp'
                on_release: app.run_search()
            Button:
                text: 'Clear'
                size_hint_x: None
                width: '70dp'
                on_release: app.clear_search()

    # ---- body: 3 columns (filters | entry list | detail) ----
    BoxLayout:
        orientation: 'horizontal'

        # left rail: filters
        BoxLayout:
            id: rail
            orientation: 'vertical'
            size_hint_x: 0.25
            padding: dp(4)
            spacing: dp(4)
            canvas.before:
                Color:
                    rgba: 0.13, 0.13, 0.17, 1
                Rectangle:
                    pos: self.pos
                    size: self.size
            BoxLayout:
                size_hint_y: None
                height: '28dp'
                ToggleButton:
                    id: tab_pos
                    text: 'POS'
                    group: 'filter_tab'
                    state: 'down'
                    on_release: app.show_filter('pos')
                ToggleButton:
                    id: tab_sem
                    text: 'SemDom'
                    group: 'filter_tab'
                    on_release: app.show_filter('sem')
                ToggleButton:
                    id: tab_van
                    text: 'Vern'
                    group: 'filter_tab'
                    on_release: app.show_filter('van')
                ToggleButton:
                    id: tab_glo
                    text: 'Gloss'
                    group: 'filter_tab'
                    on_release: app.show_filter('glo')
            ScrollView:
                BoxLayout:
                    id: filter_box
                    orientation: 'vertical'
                    size_hint_y: None
                    height: self.minimum_height
                    spacing: dp(2)

        # middle: entry list
        BoxLayout:
            orientation: 'vertical'
            size_hint_x: 0.30
            Label:
                id: list_header
                size_hint_y: None
                height: '24dp'
                text: root.list_header_text
                halign: 'left'
                valign: 'middle'
                text_size: self.width - dp(8), None
            ScrollView:
                BoxLayout:
                    id: entry_list
                    orientation: 'vertical'
                    size_hint_y: None
                    height: self.minimum_height
                    spacing: dp(1)

        # right: detail view
        BoxLayout:
            orientation: 'vertical'
            size_hint_x: 0.45
            padding: dp(4)
            ScrollView:
                Label:
                    id: detail_label
                    text: root.detail_text
                    markup: True
                    size_hint_y: None
                    height: self.texture_size[1]
                    text_size: self.width - dp(8), None
                    halign: 'left'
                    valign: 'top'
'''


class RootUI(BoxLayout):
    stats_text = StringProperty('No file loaded.')
    list_header_text = StringProperty('Open a LIFT file to begin.')
    detail_text = StringProperty('')
    collab_status_text = StringProperty('collab: not connected')
    collab_ready = BooleanProperty(False)


class ViewerApp(App):
    api = ObjectProperty(None, allownone=True)
    current_filter = StringProperty('pos')
    current_entries = ListProperty([])
    project = ObjectProperty(None, allownone=True)
    _sync_job_id = StringProperty('')

    def build(self):
        Builder.load_string(KV)
        self.root_ui = RootUI()
        return self.root_ui

    def on_start(self):
        Clock.schedule_once(lambda dt: self._init_collab(), 0)
        if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
            Clock.schedule_once(lambda dt: self.load_file(sys.argv[1]), 0)

    # ---------------- collab init -----------------
    def _init_collab(self):
        try:
            azt_collab_client.configure(app_id=APP_ID)
            compat = check_server_compat()
        except ServerUnavailable as e:
            self._handle_server_unavailable(e)
            return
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
        else:
            self.root_ui.collab_status_text = (
                'collab: server unreachable — open Sync settings to start')

    def _handle_server_unavailable(self, exc):
        """Route ServerUnavailable to a platform-appropriate prompt.

        On Android, ``server_apk_not_installed`` means the suite's server
        APK isn't on the device — there's no loopback fallback (no Python
        interpreter to spawn), so prompt the user to install it. On
        desktop, the daemon is launched via "Open Sync settings", so just
        surface the error in the status bar.
        """
        reason = str(exc) or 'server_unavailable'
        try:
            from kivy.utils import platform
        except Exception:
            platform = ''
        if platform == 'android' and 'server_apk_not_installed' in reason:
            self.root_ui.collab_status_text = (
                'collab: AZT collaboration service not installed — '
                'tap to install')
            self._prompt_install_server_apk()
            return
        self.root_ui.collab_status_text = f'collab: unavailable — {reason}'

    def _prompt_install_server_apk(self):
        msg = ('The AZT collaboration service (server APK) is not '
               'installed.\n\nInstall it to enable sync, then reopen '
               f'this app.\n\n{SERVER_APK_INSTALL_URL}')
        box = BoxLayout(orientation='vertical', spacing=8, padding=8)
        box.add_widget(Label(text=msg, halign='left', valign='top'))
        row = BoxLayout(size_hint_y=None, height='40dp', spacing=6)
        open_btn = Button(text='Open install page')
        close_btn = Button(text='Dismiss')
        row.add_widget(open_btn)
        row.add_widget(close_btn)
        box.add_widget(row)
        popup = Popup(title='AZT collaboration service required',
                      content=box, size_hint=(0.85, 0.6))
        def _open(*_):
            try:
                from jnius import autoclass, cast
                Intent = autoclass('android.content.Intent')
                Uri = autoclass('android.net.Uri')
                PythonActivity = autoclass(
                    'org.kivy.android.PythonActivity')
                intent = Intent(Intent.ACTION_VIEW,
                                Uri.parse(SERVER_APK_INSTALL_URL))
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                cast('android.content.Context',
                     PythonActivity.mActivity).startActivity(intent)
            except Exception as ex:
                self.root_ui.collab_status_text = (
                    f'collab: could not open install page — {ex}')
            popup.dismiss()
        open_btn.bind(on_release=_open)
        close_btn.bind(on_release=lambda *_: popup.dismiss())
        popup.open()

    # ---------------- file picking -----------------
    def pick_file(self):
        chooser = FileChooserListView(filters=['*.lift', '*.xml'],
                                      path=os.path.expanduser('~'))
        box = BoxLayout(orientation='vertical')
        box.add_widget(chooser)
        row = BoxLayout(size_hint_y=None, height='40dp')
        ok = Button(text='Open')
        cancel = Button(text='Cancel')
        row.add_widget(ok)
        row.add_widget(cancel)
        box.add_widget(row)
        popup = Popup(title='Pick a LIFT file', content=box, size_hint=(0.9, 0.9))
        ok.bind(on_release=lambda *_: (
            self.load_file(chooser.selection[0]) if chooser.selection else None,
            popup.dismiss()))
        cancel.bind(on_release=lambda *_: popup.dismiss())
        popup.open()

    def load_file(self, path):
        try:
            self.api = LiftAPI(path)
        except Exception as e:
            traceback.print_exc()
            self._show_error(f'Failed to open {path}:\n{e}')
            return
        s = self.api.getStats()
        self.root_ui.stats_text = (
            f"{os.path.basename(s['filename'])}  •  "
            f"{s['entries']} entries  •  {s['senses']} senses  •  "
            f"vern: {','.join(s['analangs']) or '?'}  •  "
            f"gloss: {','.join(s['glosslangs']) or '?'}"
        )
        langs = ['(any lang)'] + s['analangs'] + s['glosslangs']
        self.root_ui.ids.search_lang.values = langs
        self.show_filter(self.current_filter)
        self.set_entries(self.api.getEntries(), 'All entries')
        self._collab_attach(path, s.get('analangs') or [])

    # ---------------- collab project wiring -----------------
    def _collab_attach(self, lift_path, analangs):
        """Associate the loaded LIFT with a registered project on the
        daemon. Tries to find an existing one whose ``lift_path`` or
        ``working_dir`` matches; otherwise registers a new one keyed by
        the first analang (or the parent dir name)."""
        self.project = None
        self.root_ui.collab_ready = False
        try:
            existing = list_projects()
        except Exception as e:
            self.root_ui.collab_status_text = f'collab: list_projects failed — {e}'
            return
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

    # ---------------- sync -----------------
    def do_sync(self):
        if self.project is None:
            return
        langcode = self.project.langcode
        self.root_ui.collab_status_text = f'collab: requesting sync for {langcode}…'
        try:
            job_id = request_sync(langcode, contributor=APP_ID)
        except Exception as e:
            self.root_ui.collab_status_text = f'collab: sync failed — {e}'
            return
        if not job_id:
            self.root_ui.collab_status_text = (
                'collab: sync failed — server unreachable')
            return
        self._sync_job_id = job_id
        self._sync_deadline = 30.0  # seconds
        self._sync_started = 0.0
        Clock.schedule_interval(self._poll_sync_job, 0.5)

    def _poll_sync_job(self, dt):
        self._sync_started += dt
        info = poll_job(self._sync_job_id) if self._sync_job_id else None
        if info is None:
            if self._sync_started >= self._sync_deadline:
                self.root_ui.collab_status_text = (
                    'collab: sync — job lookup failed (server gone?)')
                return False
            return True
        if info['state'] != 'DONE':
            self.root_ui.collab_status_text = (
                f'collab: sync {info["state"].lower()}…')
            if self._sync_started >= self._sync_deadline:
                self.root_ui.collab_status_text = (
                    'collab: sync timed out waiting for server')
                return False
            return True
        result = info.get('result')
        msg = translate_result(result) if result else 'no result'
        self.root_ui.collab_status_text = f'collab: sync done — {msg}'
        return False

    def open_sync_settings(self):
        """Spawn ``python -m azt_collabd ui`` with PYTHONPATH augmented so
        the daemon module is importable via the sister-app layout
        (peers don't symlink ``azt_collabd``). The upstream
        ``open_server_ui`` swallows stderr, so we do the spawn here to
        surface failures in the status bar."""
        import subprocess
        import tempfile
        daemon_root = os.path.abspath(
            os.path.join(os.path.dirname(__file__), '..', 'azt-collab'))
        env = dict(os.environ)
        env['PYTHONPATH'] = (
            daemon_root + os.pathsep + env.get('PYTHONPATH', ''))
        err_file = tempfile.NamedTemporaryFile(
            prefix='azt-viewer-collabd-', suffix='.err',
            delete=False, mode='wb')
        try:
            proc = subprocess.Popen(
                [sys.executable, '-m', 'azt_collabd', 'ui'],
                stdin=subprocess.DEVNULL,
                stdout=err_file,
                stderr=subprocess.STDOUT,
                env=env,
                close_fds=True,
                start_new_session=hasattr(os, 'setsid'),
            )
        except OSError as ex:
            err_file.close()
            self.root_ui.collab_status_text = (
                f'collab: open settings — spawn failed: {ex}')
            return
        err_file.close()
        self.root_ui.collab_status_text = (
            f'collab: launching settings UI (pid {proc.pid})…')
        self._collabd_proc = proc
        self._collabd_err_path = err_file.name
        Clock.schedule_once(self._check_collabd_started, 1.0)

    def _check_collabd_started(self, dt):
        proc = getattr(self, '_collabd_proc', None)
        if proc is None:
            return
        rc = proc.poll()
        if rc is None:
            self.root_ui.collab_status_text = (
                f'collab: settings UI running (pid {proc.pid})')
            return
        try:
            with open(self._collabd_err_path, 'rb') as f:
                tail = f.read().decode('utf-8', 'replace').strip()
        except Exception:
            tail = ''
        # Echo full output to *this* process's stderr so the controlling
        # terminal shows the daemon traceback in full.
        if tail:
            print(f'\n[collabd ui rc={rc}] full output '
                  f'({self._collabd_err_path}):\n{tail}\n',
                  file=sys.stderr, flush=True)
        last_lines = tail.splitlines()[-3:] if tail else []
        snippet = ' | '.join(last_lines) or '(no output)'
        self.root_ui.collab_status_text = (
            f'collab: settings UI exited rc={rc}. '
            f'log: {self._collabd_err_path} — {snippet}')

    # ---------------- filters -----------------
    def show_filter(self, which):
        self.current_filter = which
        box = self.root_ui.ids.filter_box
        box.clear_widgets()
        if not self.api:
            return
        if which == 'pos':
            items = self.api.getAllPOS()
            for pos, n in items:
                box.add_widget(self._filter_btn(
                    f'{pos}  ({n})',
                    lambda *_, p=pos: self.set_entries(
                        self.api.getEntriesByPOS(p), f'POS = {p}')))
        elif which == 'sem':
            items = self.api.getAllSemanticDomains()
            for dom, n in items:
                box.add_widget(self._filter_btn(
                    f'{dom}  ({n})',
                    lambda *_, d=dom: self.set_entries(
                        self.api.getEntriesBySemanticDomain(d),
                        f'SemDom = {d}')))
            if not items:
                box.add_widget(Label(text='(no semantic-domain traits)',
                                     size_hint_y=None, height='28dp'))
        elif which == 'van':
            for lang in self.api.getLanguages():
                box.add_widget(self._filter_btn(
                    lang,
                    lambda *_, l=lang: self.set_entries(
                        self.api.searchByHeadword('', l)
                        or [e for e in self.api.getEntries()
                            if e.lx.textvaluebylang(l) or e.lc.textvaluebylang(l)],
                        f'Vern = {lang}')))
        elif which == 'glo':
            for lang in self.api.getGlossLanguages():
                box.add_widget(self._filter_btn(
                    lang,
                    lambda *_, l=lang: self.set_entries(
                        [e for e in self.api.getEntries()
                         if any(s.glossbylang(l) for s in e.senses
                                if hasattr(s, 'glossbylang'))],
                        f'Gloss lang = {lang}')))

    def _filter_btn(self, text, cb):
        from kivy.uix.button import Button
        b = Button(text=text, size_hint_y=None, height='30dp',
                   halign='left', valign='middle')
        b.text_size = (b.width, None)
        b.bind(width=lambda inst, w: setattr(inst, 'text_size', (w, None)))
        b.bind(on_release=cb)
        return b

    # ---------------- search -----------------
    def run_search(self):
        if not self.api:
            return
        q = self.root_ui.ids.search_box.text.strip()
        kind = self.root_ui.ids.search_field.text
        lang = self.root_ui.ids.search_lang.text
        lang = None if lang.startswith('(') else lang
        if kind == 'headword':
            hits = self.api.searchByHeadword(q, lang)
        else:
            hits = self.api.searchByGloss(q, lang)
        self.set_entries(hits, f'Search: {kind} ~ "{q}"  ({len(hits)})')

    def clear_search(self):
        self.root_ui.ids.search_box.text = ''
        if self.api:
            self.set_entries(self.api.getEntries(), 'All entries')

    # ---------------- list + detail -----------------
    def set_entries(self, entries, header):
        self.current_entries = list(entries)
        self.root_ui.list_header_text = f'{header}  —  {len(self.current_entries)}'
        list_box = self.root_ui.ids.entry_list
        list_box.clear_widgets()
        for e in self.current_entries[:500]:
            label = self._entry_label(e)
            btn = Button(text=label, size_hint_y=None, height='32dp',
                         halign='left', valign='middle',
                         background_normal='',
                         background_color=(0.18, 0.18, 0.22, 1))
            btn.text_size = (btn.width, None)
            btn.bind(width=lambda inst, w: setattr(inst, 'text_size', (w, None)))
            btn.bind(on_release=lambda b, ent=e: self.show_entry(ent))
            list_box.add_widget(btn)
        if len(self.current_entries) > 500:
            list_box.add_widget(Label(
                text=f'… {len(self.current_entries) - 500} more not shown',
                size_hint_y=None, height='28dp'))

    def _entry_label(self, e):
        for l in self.api.getLanguages():
            t = e.lx.textvaluebylang(l) or e.lc.textvaluebylang(l)
            if t:
                return f'{t}   [{l}]'
        return f'(no lexical-unit) {e.guid[:8]}'

    def show_entry(self, e):
        api = self.api
        lines = []
        lines.append(f'[b]GUID:[/b] {e.guid}')
        lines.append(f'[b]ID:[/b] {e.get("id") or ""}')
        lines.append('')
        lines.append('[b]Lexical unit:[/b]')
        for l in api.getLanguages():
            t = e.lx.textvaluebylang(l)
            if t:
                lines.append(f'  [{l}] {t}')
        lines.append('')
        lines.append('[b]Citation:[/b]')
        for l in api.getLanguages():
            t = e.lc.textvaluebylang(l)
            if t:
                lines.append(f'  [{l}] {t}')
        lines.append('')
        for i, s in enumerate(e.senses, 1):
            lines.append(f'[b]Sense {i}[/b]  (id={s.id})')
            ps = s.psvalue() if hasattr(s, 'psvalue') else None
            if ps:
                lines.append(f'  POS: {ps}')
            for l in api.getGlossLanguages():
                if hasattr(s, 'glossbylang'):
                    g = s.glossbylang(l)
                    if g:
                        lines.append(f'  gloss[{l}]: {g}')
            node = getattr(s, 'node', None) or getattr(s, '_node', None)
            if node is not None:
                for d in node.iter('definition'):
                    for f in d.iter('form'):
                        txt = f.findtext('text') or ''
                        lines.append(f'  defn[{f.get("lang")}]: {txt}')
                for ex in node.iter('example'):
                    for f in ex.iter('form'):
                        txt = f.findtext('text') or ''
                        if txt:
                            lines.append(f'  ex[{f.get("lang")}]: {txt}')
                doms = []
                for t in node.iter('trait'):
                    if t.get('name') in ('semantic-domain-ddp4',
                                         'semantic-domain'):
                        doms.append(t.get('value'))
                if doms:
                    lines.append(f'  semdom: {", ".join(doms)}')
            lines.append('')
        lines.append('[b]Raw XML:[/b]')
        xml = api.entryXml(e)
        if len(xml) > 4000:
            xml = xml[:4000] + '\n…(truncated)…'
        lines.append('[size=12sp]' + xml.replace('[', '&bl;') + '[/size]')
        self.root_ui.detail_text = '\n'.join(lines)

    def _show_error(self, msg):
        Popup(title='Error',
              content=Label(text=msg),
              size_hint=(0.7, 0.4)).open()


if __name__ == '__main__':
    ViewerApp().run()
