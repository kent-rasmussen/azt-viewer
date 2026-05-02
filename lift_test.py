"""Wrapper that exposes the agenda.xml API on top of azt's LiftXML.

The symlinked ``lift.py`` lives inside the ``azt`` source tree and pulls in
``utilities``, ``backend``, ``io_put`` etc. We add the azt root to sys.path so
those imports resolve when the viewer runs from this directory.
"""
import os
import sys
import xml.etree.ElementTree as ET

_AZT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'azt'))
if _AZT_ROOT not in sys.path:
    sys.path.insert(0, _AZT_ROOT)

from lift import LiftXML  # noqa: E402


