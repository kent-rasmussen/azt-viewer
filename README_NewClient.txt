Setting up a new AZT suite client app
=====================================

(Companion to the canonical README.md "Setting up a new sister app"
section. This file is the up-to-date instructions for the
post-standalone_server_apk world: peer APKs *only* link
``azt_collab_client`` and never bundle the daemon.)


1. Layout
---------

From your peer app's repo root:

    for x in azt_collab_client examples android \
             azt_collabd_cleanup_drafts.xml; do
        ln -s "../azt-collab/$x" "$x"
    done

NOTE: do NOT symlink ``azt_collabd``. Peer apps are pure clients.
Only ``azt_collabd`` lives in the server APK build (see
``server_apk/buildozer.spec``) and in desktop installs.


2. Identify the client at startup
---------------------------------

    import azt_collab_client
    azt_collab_client.configure(app_id='azt-my-app')

That is the *only* configure() call peers make. The daemon's GitHub
App identity is owned by the server APK; calling
``azt_collabd.configure`` from a peer is a no-op and a code smell.


3. Android manifest
-------------------

    <uses-permission android:name="org.atoznback.AZT_COLLAB_ACCESS" />
    <queries>
        <package android:name="org.atoznback.aztcollab" />
    </queries>

The ``<queries>`` element is required on Android 11+ for
PackageManager.queryContentProviders to see the server APK at all.

DO NOT declare a ``<provider>`` of your own in this manifest. The
server APK exports the only provider; peers are clients.


4. Signing
----------

The custom permission is ``protectionLevel="signature"``. Sign your
APK with the suite keystore (SHA-256 in ``android/SUITE_FINGERPRINT``).
A peer signed with a different key will install but the install-time
permission grant will be denied, and ContentResolver.call() will
silently fail.


5. Wiring an "Open Sync Settings" button (optional)
---------------------------------------------------

    from azt_collab_client import open_server_ui
    result = open_server_ui()      # opens the server APK's launcher
    if not result['ok']:
        # Server APK not installed / desktop_only — show a hint.
        ...

The helper picks the right path per platform: ``subprocess.Popen``
on desktop, Intent dispatch (planned) on Android.


6. Compatibility check
----------------------

On first call, the client probes the server's reported version and
compares against ``azt_collab_client.MIN_SERVER_VERSION``. If the
server is older, the client's call returns

    {'ok': False, 'error': 'server_too_old'}

and ``rpc.ServerUnavailable`` is *not* raised. Surface that as
"Please update the AZT collaboration service" in your UI.

Bumping ``MIN_SERVER_VERSION`` is how we obsolete an old server APK
without coordinating a release across every peer.


7. First-run install prompt
---------------------------

If the server APK isn't installed at all, the Android transport's
``discover()`` returns None and ``rpc.call()`` raises
``ServerUnavailable: server_apk_not_installed``. Catch it in your
startup code and link the user to the server APK's Play / sideload
URL. The peer cannot fall back to loopback on Android — there is no
Python interpreter to spawn.


8. Desktop "Open Sync settings" gotchas (learned the hard way)
--------------------------------------------------------------

When wiring a peer's "Open Sync settings" button on Linux/macOS dev
machines, ``azt_collab_client.open_server_ui()`` is *not* enough on
its own. The traps we hit while wiring azt-viewer in 2026-04:

(a) ``open_server_ui()`` spawns ``python -m azt_collabd ui`` with
    stderr=DEVNULL, and pure peers do **not** symlink ``azt_collabd``
    (per step 1 above). So when the daemon isn't pip-installed, the
    child exits instantly with ``No module named azt_collabd`` and
    the user just sees nothing happen. Two things to do:

    * Spawn it yourself instead, with PYTHONPATH augmented so the
      sibling ``../azt-collab`` is importable::

          env = dict(os.environ)
          env['PYTHONPATH'] = (
              os.path.abspath(
                  os.path.join(os.path.dirname(__file__),
                               '..', 'azt-collab'))
              + os.pathsep + env.get('PYTHONPATH', ''))
          proc = subprocess.Popen(
              [sys.executable, '-m', 'azt_collabd', 'ui'],
              stdin=subprocess.DEVNULL,
              stdout=err_file, stderr=subprocess.STDOUT,
              env=env, close_fds=True,
              start_new_session=hasattr(os, 'setsid'))

    * Send stdout/stderr to a temp file (not DEVNULL) and after a
      short delay (~1 s) check ``proc.poll()`` — if it's not None
      surface the tail of the log to the user *and* echo it to the
      peer's own stderr. Without this, every daemon-side import or
      KV error looks identical from the peer side: "the button does
      nothing."

(b) ``open_server_ui()`` returning ``{'ok': True, 'pid': N}`` only
    means ``Popen`` succeeded, not that the child stayed alive. Always
    re-poll the pid before reporting success in your UI.

(c) Two daemon-side bugs we tripped over while standing up
    azt-viewer (both fixed in ``azt_collabd/ui/app.py`` on
    2026-04-29; included here so a future peer hitting them on an
    older daemon knows what's going on):

    * ``<RootSM>: transition: SlideTransition()`` in the daemon's KV
      raised ``NameError: name 'SlideTransition' is not defined`` on
      Kivy ≥ 2.3 — KV expressions are evaluated against Kivy's
      Factory dict, not the module's locals, and ``SlideTransition``
      is not auto-registered. Fix is to drop the KV line and pass
      it in Python: ``RootSM(transition=SlideTransition())``.

    * ``SettingsScreen.on_enter`` / ``ProjectsScreen.on_enter``
      called ``self.refresh()`` synchronously and indexed
      ``self.ids.host_github_btn`` / ``self.ids.list_label``
      before Kivy had finished populating the ``ObservableDict`` for
      nested-BoxLayout ids. The error surfaces as the misleading
      ``AttributeError: 'super' object has no attribute
      '__getattr__'`` from ``ObservableDict.__getattr__`` (it's
      really "key not in dict"). Fix: defer the first refresh one
      frame with ``Clock.schedule_once(lambda *_: self.refresh(),
      0)`` and use ``self.ids.get('foo')`` rather than attribute
      access for any id you can't be 100 % sure is bound.

    Symptom signature for the next peer dev: the peer's "Sync
    settings" button reports ``rc=1`` and the temp-log tail mentions
    either ``NameError: SlideTransition`` or
    ``'super' object has no attribute '__getattr__'``. If you see
    either, your daemon predates the 2026-04-29 fix.
