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


_SEMDOM_TRAIT_NAMES = ('semantic-domain-ddp4', 'semantic-domain', 'domain-type')


def _trait_values(node, names):
    out = []
    for t in node.iter('trait'):
        if t.get('name') in names and t.get('value'):
            out.append(t.get('value'))
    return out


class LiftAPI:
    """Thin facade over ``LiftXML`` matching the methods listed in agenda.xml."""

    def __init__(self, filename, analang=None):
        self.filename = filename
        self.lift = LiftXML(filename, analang=analang)

    # ---- entries ---------------------------------------------------------
    def getEntries(self, offset=0, limit=None):
        entries = self.lift.entries
        if limit is None:
            return entries[offset:]
        return entries[offset:offset + limit]

    def getEntryById(self, id_):
        for e in self.lift.entries:
            if getattr(e, 'id', None) == id_ or e.get('id') == id_:
                return e
        return None

    def getEntryByGuid(self, guid):
        return self.lift.entrydict.get(guid)

    # ---- languages -------------------------------------------------------
    def getLanguages(self):
        return list(self.lift.analangs)

    def getGlossLanguages(self):
        return list(self.lift.glosslangs)

    # ---- headwords -------------------------------------------------------
    def getHeadwords(self, lang=None):
        out = []
        langs = [lang] if lang else self.lift.analangs
        for e in self.lift.entries:
            for l in langs:
                t = e.lx.textvaluebylang(l) or e.lc.textvaluebylang(l)
                if t:
                    out.append((l, t, e.guid))
        return out

    # ---- POS -------------------------------------------------------------
    def getAllPOS(self):
        from collections import Counter
        counts = Counter(s.psvalue() for s in self.lift.senses if s.psvalue())
        return counts.most_common()

    def getEntriesByPOS(self, pos):
        seen = set()
        out = []
        for s in self.lift.sensesbyps.get(pos, []):
            e = s.getentry() if hasattr(s, 'getentry') else None
            if e is None:
                continue
            if e.guid in seen:
                continue
            seen.add(e.guid)
            out.append(e)
        if not out:
            for e in self.lift.entries:
                if any(s.psvalue() == pos for s in e.senses):
                    out.append(e)
        return out

    # ---- semantic domains ------------------------------------------------
    def getAllSemanticDomains(self):
        from collections import Counter
        counts = Counter()
        for e in self.lift.entries:
            for s in e.senses:
                node = getattr(s, 'node', None) or getattr(s, '_node', None)
                if node is None:
                    continue
                for v in _trait_values(node, _SEMDOM_TRAIT_NAMES):
                    counts[v] += 1
        return counts.most_common()

    def getEntriesBySemanticDomain(self, domain):
        out = []
        for e in self.lift.entries:
            for s in e.senses:
                node = getattr(s, 'node', None) or getattr(s, '_node', None)
                if node is None:
                    continue
                if domain in _trait_values(node, _SEMDOM_TRAIT_NAMES):
                    out.append(e)
                    break
        return out

    # ---- search ----------------------------------------------------------
    def searchByHeadword(self, query, lang=None):
        q = (query or '').lower()
        if not q:
            return []
        langs = [lang] if lang else self.lift.analangs
        hits = []
        for e in self.lift.entries:
            for l in langs:
                t = e.lx.textvaluebylang(l) or e.lc.textvaluebylang(l)
                if t and q in t.lower():
                    hits.append(e)
                    break
        return hits

    def searchByGloss(self, query, lang=None):
        q = (query or '').lower()
        if not q:
            return []
        langs = [lang] if lang else self.lift.glosslangs
        hits = []
        seen = set()
        for e in self.lift.entries:
            if e.guid in seen:
                continue
            for s in e.senses:
                for l in langs:
                    g = s.glossbylang(l) if hasattr(s, 'glossbylang') else None
                    if g and q in g.lower():
                        hits.append(e)
                        seen.add(e.guid)
                        break
                if e.guid in seen:
                    break
        return hits

    def getGlosses(self, lang):
        out = []
        for s in self.lift.senses:
            if hasattr(s, 'glossbylang'):
                g = s.glossbylang(lang)
                if g:
                    out.append(g)
        return out

    # ---- relations -------------------------------------------------------
    def _iter_relations(self):
        for e in self.lift.entries:
            node = getattr(e, 'node', None) or getattr(e, '_node', None)
            if node is None:
                continue
            for r in node.iter('relation'):
                yield e, r

    def getRelationTypes(self):
        from collections import Counter
        counts = Counter(r.get('type') for _, r in self._iter_relations()
                         if r.get('type'))
        return counts.most_common()

    def getRelations(self, type_=None):
        out = []
        for e, r in self._iter_relations():
            if type_ and r.get('type') != type_:
                continue
            out.append({
                'from': e.guid,
                'type': r.get('type'),
                'ref': r.get('ref'),
            })
        return out

    # ---- stats -----------------------------------------------------------
    def getStats(self):
        return {
            'filename': self.filename,
            'entries': len(self.lift.entries),
            'senses': len(self.lift.senses),
            'analangs': list(self.lift.analangs),
            'glosslangs': list(self.lift.glosslangs),
            'pos_count': len(self.lift.pss),
            'semdom_count': len(self.getAllSemanticDomains()),
        }

    # ---- raw XML helper for the detail view ------------------------------
    def entryXml(self, entry):
        node = getattr(entry, 'node', None) or getattr(entry, '_node', None)
        if node is None:
            return ''
        try:
            return ET.tostring(node, encoding='unicode')
        except Exception:
            return repr(node)
