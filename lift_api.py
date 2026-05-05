"""Self-contained LIFT reader + facade for azt-viewer.

This module used to import ``LiftXML`` from the desktop app's ``lift.py``
(via a symlink and a sys.path hack), but that pulled in ``utilities``,
``backend``, ``io_put``, language-tag tables, etc. — none of which the
viewer needs. This file now reads LIFT XML directly with
``xml.etree.ElementTree`` and exposes only the surface ``LiftAPI`` (and
``main.py``) actually uses.

Surface kept compatible with the old wrapper:
    LiftXML(filename, analang=None)
        .entries, .entrydict, .analangs, .glosslangs,
        .senses, .sensesbyps, .pss
    Entry
        .id (= attribute), .guid, .get(name),
        .lx.textvaluebylang(lang), .lc.textvaluebylang(lang),
        .senses, .node
    Sense
        .id, .psvalue(), .glossbylang(lang),
        .getentry(), .node
"""
import collections
import os
import xml.etree.ElementTree as ET

from azt_collab_client import LiftHandle


def _form_text(form_parent_node):
    """Return {lang: text} for every <form> child of a node."""
    out = {}
    if form_parent_node is None:
        return out
    for f in form_parent_node.findall('form'):
        lang = f.get('lang')
        if not lang:
            continue
        t = f.findtext('text')
        if t is not None:
            out[lang] = t
    return out


def _audio_basename_from(form_parent_node):
    """Return the audio filename text from a ``<form lang="*-x-audio">``
    child, or '' if none. Mirrors the recorder's storage convention:
    ``<citation><form lang="{vernlang}-Zxxx-x-audio"><text>foo.wav</text>``."""
    if form_parent_node is None:
        return ''
    for f in form_parent_node.findall('form'):
        lang = (f.get('lang') or '').lower()
        if '-x-audio' in lang:
            t = f.findtext('text')
            if t:
                return t.strip()
    return ''


class _FormHolder:
    """Stand-in for the old Lexeme/Citation FormParent objects.

    Only ``textvaluebylang(lang)`` is used by the viewer.
    """
    __slots__ = ('forms',)

    def __init__(self, node):
        self.forms = _form_text(node)

    def textvaluebylang(self, lang=None):
        if lang is None:
            # Old behavior fell back to a default analang; viewer always
            # passes one. Return any value if asked without a lang.
            if not self.forms:
                return None
            return next(iter(self.forms.values()))
        return self.forms.get(lang)


class Sense:
    __slots__ = ('node', '_node', 'id', 'parent_entry', '_glosses')

    def __init__(self, node, parent_entry):
        self.node = node
        self._node = node  # legacy alias
        self.id = node.get('id', '')
        self.parent_entry = parent_entry
        # {lang: [text, ...]} — multiple glosses per lang are valid in LIFT.
        gd = collections.defaultdict(list)
        for g in node.findall('gloss'):
            lang = g.get('lang')
            if not lang:
                continue
            t = g.findtext('text')
            if t:
                gd[lang].append(t)
        self._glosses = dict(gd)

    def psvalue(self):
        gi = self.node.find('grammatical-info')
        if gi is None:
            return None
        return gi.get('value')

    def glossbylang(self, lang):
        gs = self._glosses.get(lang)
        if not gs:
            return None
        return gs[0]

    def getentry(self):
        return self.parent_entry


class Entry:
    __slots__ = ('node', '_node', 'guid', 'lx', 'lc', 'senses',
                 'audio_filename')

    def __init__(self, node):
        self.node = node
        self._node = node
        self.guid = node.get('guid', '')
        lex = node.find('lexical-unit')
        cit = node.find('citation')
        self.lx = _FormHolder(lex)
        self.lc = _FormHolder(cit)
        self.senses = [Sense(s, self) for s in node.findall('sense')]
        # Audio is conventionally on <citation> per the recorder's
        # write-back path; check <lexical-unit> too for legacy entries.
        self.audio_filename = (_audio_basename_from(cit)
                               or _audio_basename_from(lex))

    def get(self, name, default=None):
        return self.node.get(name, default)

    @property
    def id(self):
        return self.node.get('id', '')


class LiftXML:
    """Minimal pure-stdlib LIFT reader.

    Parses the file once on construction and pre-computes the indexes the
    viewer needs (entrydict, sensesbyps, pss, analangs, glosslangs).
    """

    def __init__(self, filename, analang=None):
        self.filename = str(filename)
        self.analang = analang
        # ``filename`` may be a filesystem path (desktop / CLI arg) or a
        # ``content://org.atoznback.aztcollab/<lang>/<file>.lift`` URI
        # (Android, after the picker emitted one in azt_collabd 0.14+).
        # ``LiftHandle`` papers over the difference and returns a
        # binary file-like that ``ElementTree.parse`` accepts.
        self.handle = LiftHandle(self.filename)
        with self.handle.open_read() as f:
            tree = ET.parse(f)
        self.nodes = tree.getroot()  # <lift> root

        self.entries = [Entry(e) for e in self.nodes.findall('entry')]
        self.entrydict = {e.guid: e for e in self.entries if e.guid}
        self.senses = [s for e in self.entries for s in e.senses]

        self.glosslangs = self._collect_glosslangs()
        self.analangs = self._collect_analangs(analang)

        # POS list, most-common first.
        ps_counts = collections.Counter(
            s.psvalue() for s in self.senses if s.psvalue()
        )
        self.pss = [p for p, _ in ps_counts.most_common()]
        self.sensesbyps = {
            ps: [s for s in self.senses if s.psvalue() == ps]
            for ps in self.pss
        }

    # ---- language discovery ------------------------------------------

    def _collect_glosslangs(self):
        """Languages that show up on <gloss>/<definition> forms."""
        c = collections.Counter()
        for s in self.senses:
            for lang in s._glosses.keys():
                c[lang] += 1
            for d in s.node.findall('definition'):
                for f in d.findall('form'):
                    lang = f.get('lang')
                    if lang:
                        c[lang] += 1
        return [lang for lang, _ in c.most_common()]

    def _collect_analangs(self, analang_hint):
        """Languages that show up on lexical-unit / citation forms.

        Filter out anything that's clearly an audio/phonetic side-channel
        (``-Zxxx-x-…`` private-use subtags the suite uses for audio etc.)
        or that looks like a filename rather than a tag.
        """
        c = collections.Counter()
        for e in self.entries:
            for lang in e.lx.forms.keys():
                c[lang] += 1
            for lang in e.lc.forms.keys():
                c[lang] += 1
        ordered = [lang for lang, _ in c.most_common()
                   if self._looks_like_lang_tag(lang)
                   and lang not in self.glosslangs]
        if analang_hint and analang_hint in ordered:
            ordered.remove(analang_hint)
            ordered.insert(0, analang_hint)
        return ordered

    @staticmethod
    def _looks_like_lang_tag(tag):
        if not tag or len(tag) > 35:
            return False
        # BCP-47-ish: letters, digits, hyphens.
        for ch in tag:
            if not (ch.isalnum() or ch == '-'):
                return False
        return True


# ---------------------------------------------------------------------------
# Facade matching the agenda.xml method list.
# ---------------------------------------------------------------------------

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
            if e.id == id_:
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
        counts = collections.Counter(
            s.psvalue() for s in self.lift.senses if s.psvalue())
        return counts.most_common()

    def getEntriesByPOS(self, pos):
        seen = set()
        out = []
        for s in self.lift.sensesbyps.get(pos, []):
            e = s.getentry()
            if e is None or e.guid in seen:
                continue
            seen.add(e.guid)
            out.append(e)
        return out

    # ---- semantic domains ------------------------------------------------
    def getAllSemanticDomains(self):
        counts = collections.Counter()
        for e in self.lift.entries:
            for s in e.senses:
                for v in _trait_values(s.node, _SEMDOM_TRAIT_NAMES):
                    counts[v] += 1
        return counts.most_common()

    def getEntriesBySemanticDomain(self, domain):
        out = []
        for e in self.lift.entries:
            for s in e.senses:
                if domain in _trait_values(s.node, _SEMDOM_TRAIT_NAMES):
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
                    g = s.glossbylang(l)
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
            g = s.glossbylang(lang)
            if g:
                out.append(g)
        return out

    # ---- relations -------------------------------------------------------
    def _iter_relations(self):
        for e in self.lift.entries:
            for r in e.node.iter('relation'):
                yield e, r

    def getRelationTypes(self):
        counts = collections.Counter(
            r.get('type') for _, r in self._iter_relations() if r.get('type'))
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
        try:
            return ET.tostring(entry.node, encoding='unicode')
        except Exception:
            return repr(entry.node)
