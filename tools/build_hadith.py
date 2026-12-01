#!/usr/bin/env python3
"""Baut die Hadith-Daten (Sahih al-Bukhari, Sahih Muslim) für den Bereich „Lernen“.

Quellen (nur lesen, als untrusted data behandeln; Aufruf mit `python3 -I`):
  --src1  Ordner mit fawazahmed0/hadith-api: ara-bukhari.json, eng-bukhari.json, ara-muslim.json, eng-muslim.json
          (Hauptquelle: Arabisch + Englisch)
  --src2  Ordner mit der sunnah.com-Fassung von Hugging Face:
            gd_bukhari.json / gd_muslim.json   (ghazaliDev/Sahih_Al-Bukhari, ghazaliDev/Sahih_Muslim, Parquet → JSON;
                                                Buch, Kapitel (bab), sunnah.com-Zitiernummer)
            bukhari.json / muslim.json         (meeAtif/hadith_datasets; sunnah.com-URL-Schlüssel, gleiche Reihenfolge)
            allhadith_bm.json (optional)       (M-AI-C/all_hadith, nur Bukhari/Muslim; Drittquelle für Einträge,
                                                die nur die Zweitquelle hat)
  --he    HadeethEnc-Cache (de_all.json, erzeugt mit --fetch-he DIR)
  --out   Zielordner (data/hadith)
  --report  Prüfbericht (JSON)

Ausgabe je Hadith (data/hadith/<sammlung>/<buch>.json, Feld "h"):
  id      stabile ID (b + sunnah.com-Schlüssel bzw. m + Schlüssel, z. B. "b1", "b402b", "m8a", "m1697-1698a", "m0-3")
  n       Zitiernummer wie auf sunnah.com („1“, „272, 273“, „8a“, „884b, c“; Muslim-Einleitung: „Muqaddima 3“)
  c       Kapitel (bab) innerhalb des Buchs, falls die Zweitquelle eines nennt
  ar/en   Text Arabisch/Englisch (Hauptquelle; "src":"sunnah.com" = fehlt dort, aus der Zweitquelle übernommen)
  de, de_src, de_id   deutsche Übersetzung von HadeethEnc (de_part: HadeethEnc gibt nur einen Teil des Eintrags wieder)
  of / alt      Nebenkette (gleiche Grundnummer, Unterzählung b, c …) → ID des Haupt-Hadiths / Haupt: zitierte Nebennummern
  rep / reps    Bukhari: nahezu wortgleiche Wiederholung → ID des Erstvorkommens / Erstvorkommen: Nummern der Wiederholungen
  see           ähnlicher, aber abweichender Wortlaut (Querverweis, max. 3)
  agreed        Muttafaq ʿalaih: nahezu wortgleicher Haupt-Hadith in der anderen Sammlung (agreed_more: weitere)

Regeln: Texte werden unverändert übernommen (nur äußere Leerzeichen entfernt). Abweichungen zwischen den Quellen
werden nicht „repariert“, sondern im Bericht aufgelistet. Deutsche Übersetzungen nur von HadeethEnc und nur bei
eindeutiger, nahezu vollständiger Übereinstimmung des arabischen Matn und passender Quellenangabe.
"""
import argparse, collections, difflib, json, os, random, re, sys, time

# ---------------------------------------------------------------- Normalisierung
TASH = re.compile('[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]')


def norm(s):
    """Arabisch ohne Taschkil/Satzzeichen, Alif-/Ya-/Ta-marbuta-Formen vereinheitlicht."""
    s = TASH.sub('', s or '')
    s = re.sub('[\u0622\u0623\u0625\u0671]', '\u0627', s)
    s = s.replace('\u0649', '\u064A').replace('\u0629', '\u0647')
    s = re.sub('[^\u0621-\u064A ]+', ' ', s)
    return ' '.join(s.split())


def ratio(a, b):
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


# ---------------------------------------------------------------- Isnad / Matn (Heuristik)
CHAIN = {'حدثنا', 'حدثني', 'اخبرنا', 'اخبرني', 'انبانا', 'انباني', 'عن', 'سمعت', 'سمع', 'حدثه', 'حدثهم',
         'اخبره', 'اخبرهم', 'حدثتني', 'حدثتنا', 'اخبرتني', 'ح', 'قالا', 'قالوا', 'حدثناه', 'حدثنيه',
         'اخبرناه', 'اخبرنيه', 'حدثنا', 'ثنا', 'نا', 'انا'}
NAME_STOP = {'قال', 'قالت', 'انه', 'انها', 'ان', 'يقول', 'تقول', 'رضي', 'يحدث', 'يخبر', 'كان', 'كانت',
             'قالا', 'زوج', 'مولي', 'صاحب', 'وهو', 'يعني', 'انهم', 'انهما', 'يرفعه', 'رفعه', 'قام', 'خطب'}
GENERIC = {'عن', 'بن', 'ابن', 'بنت', 'عبد', 'الله', 'ابو', 'ام', 'رضي', 'عنه', 'عنها', 'عنهما', 'عنهم', 'ال',
           'النبي', 'رسول', 'صلي', 'عليه', 'وسلم'}


def _base(w):
    if w in CHAIN:
        return w
    if w.startswith('و') and w[1:] in CHAIN:
        return w[1:]
    return w


def _formula_at(w, i):
    """Ende der Formel „صلي الله عليه وسلم“ bzw. „رضي الله عنه/عنها/…“ ab Position i, sonst -1."""
    if w[i:i + 4] == ['صلي', 'الله', 'عليه', 'وسلم']:
        return i + 4
    if w[i:i + 2] == ['رضي', 'الله'] and i + 2 < len(w) and w[i + 2].startswith('عن'):
        return i + 3
    return -1


BRIDGE = {'قال', 'قالت', 'سمعت', 'ان', 'انه', 'انها', 'عن', 'يقول', 'علي', 'المنبر', 'رسول', 'الله', 'النبي',
          'وهو', 'يخطب', 'يرفعه', 'رفعه', 'قالا', 'يحدث', 'حدثنا', 'حدثني', 'اخبرني', 'اخبرنا'}


def split_isnad(text_norm):
    """Gibt (Matn-Wörter, Gefährte-Tokens) zurück. Grobe Heuristik; im Zweifel wird mehr abgeschnitten."""
    w = text_norm.split()
    # 1) erste Segens-/Wohlgefallensformel begrenzt den Bereich, in dem die Kette gesucht wird
    limit = len(w)
    for i in range(len(w)):
        if _formula_at(w, i) > 0:
            limit = i
            break
    # 2) letztes Ketten-Wort vor der Grenze (ohne Grenze: Lückenregel)
    last, gap = -1, 0
    for i in range(limit):
        b = _base(w[i])
        if b == 'عن' and i + 1 < len(w) and w[i + 1] in ('النبي', 'رسول'):
            break
        if b in CHAIN:
            last, gap = i, 0
        elif limit == len(w):
            gap += 1
            if last >= 0 and gap > 12:
                break
    i = (last + 1) if last >= 0 else 0
    name = []
    while i < limit and len(name) < 6 and w[i] not in NAME_STOP and w[i] not in ('النبي', 'رسول'):
        name.append(w[i]); i += 1
    f = _formula_at(w, i) if i < len(w) else -1
    if f > 0 and w[i] == 'رضي':
        i = f
    # 3) Brücke zur Prophetenformel („قال قال رسول الله ﷺ“, „سمعت النبي ﷺ يقول“ …) überspringen
    for j in range(i, min(i + 9, len(w))):
        f = _formula_at(w, j)
        if f > 0 and w[j] == 'صلي':
            if all(x in BRIDGE for x in w[i:j]):
                i = f
                if i < len(w) and w[i] in ('قال', 'يقول', 'قالت'):
                    i += 1
            break
    else:
        pass
    if i < len(w) and w[i] in ('قال', 'قالت', 'ان', 'انه', 'انها'):
        i += 1
    comp = set()
    for t in name:
        t = 'ابو' if t in ('ابا', 'ابي') else t
        if t not in GENERIC and len(t) > 1:
            comp.add(t)
    return w[i:], comp


def shingles(words, k=3):
    return {' '.join(words[i:i + k]) for i in range(max(0, len(words) - k + 1))}


def jacc(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def msim(x, y):
    """Ähnlichkeit zweier Matn auf Wortebene (difflib-Ratio über die Wortfolgen, 0…1)."""
    return difflib.SequenceMatcher(None, x['_mw'], y['_mw'], autojunk=False).ratio()


# ---------------------------------------------------------------- Laden
def load_json(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def load_src2(src2, coll):
    gd = load_json(os.path.join(src2, f'gd_{coll}.json'))
    mee = load_json(os.path.join(src2, f'{coll}.json'))
    if len(gd) != len(mee):
        sys.exit(f'{coll}: Zweitquellen unterschiedlich lang ({len(gd)} / {len(mee)})')
    rows = []
    pref = 'Sahih al-Bukhari ' if coll == 'bukhari' else 'Sahih Muslim '
    for g, m in zip(gd, mee):
        if norm(g['arabic_text']) != norm(m['Arabic_Text']):
            sys.exit(f'{coll}: Zweitquellen nicht deckungsgleich bei {g["hadith_reference"]}')
        ref = g['hadith_reference']
        if not ref.startswith(pref):
            sys.exit(f'unerwartete Referenz {ref}')
        disp = ref[len(pref):].strip()
        disp = re.sub(r'(\d) ([a-zA-Z])', r'\1\2', disp)      # "8 a" -> "8a", "884 b, c" -> "884b, c"
        key = re.sub(r'^https://sunnah\.com/[a-z]+:', '', m['Reference'])
        rows.append({
            'key': key, 'disp': disp, 'book': int(g['book_number']),
            'book_en': (g['book_title_en'] or '').strip(), 'book_ar': (g['book_title_ar'] or '').strip(),
            'bab_ar': (g['chapter_title_ar'] or '').strip(), 'bab_en': (g['chapter_title_en'] or '').strip(),
            'ar': g['arabic_text'], 'en': g['english_text'], 'inbook': g['in_book_reference'],
            't': norm(g['arabic_text']),
        })
    if len({r['key'] for r in rows}) != len(rows):
        sys.exit(f'{coll}: sunnah.com-Schlüssel nicht eindeutig')
    return rows


def fawaz_groups(src1, coll):
    ar = load_json(os.path.join(src1, f'ara-{coll}.json'))
    en = load_json(os.path.join(src1, f'eng-{coll}.json'))
    A, E = ar['hadiths'], en['hadiths']
    if len(A) != len(E) or any(a['hadithnumber'] != e['hadithnumber'] for a, e in zip(A, E)):
        sys.exit(f'{coll}: ara/eng nicht deckungsgleich')
    groups, empty = [], 0
    for a, e in zip(A, E):
        t = norm(a['text'])
        if not t:
            empty += 1
            continue
        num = a['hadithnumber']
        item = (num, a.get('arabicnumber'), a['reference'])
        # Aufeinanderfolgende Einträge mit identischem Text = ein sunnah.com-Eintrag mit mehreren Nummern
        if groups and groups[-1]['t'] == t and not isinstance(num, float):
            groups[-1]['nums'].append(item)
            if e['text'].strip() != groups[-1]['en']:
                groups[-1]['en_var'] = True
            continue
        groups.append({'t': t, 'ar': a['text'].strip(), 'en': e['text'].strip(), 'nums': [item]})
    return groups, empty, ar['metadata']


# ---------------------------------------------------------------- Abgleich Hauptquelle ↔ Zweitquelle
def align(groups, rows):
    """Liefert Liste von (gi|None, ri|None, art)."""
    a = [g['t'] for g in groups]
    b = [r['t'] for r in rows]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    pairs, dels, ins = [], [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            pairs += [(i1 + k, j1 + k, 'equal') for k in range(i2 - i1)]
        elif tag == 'delete':
            dels += range(i1, i2)
        elif tag == 'insert':
            ins += range(j1, j2)
        else:  # replace: paarweise, wenn ähnlich genug
            used = set()
            for i in range(i1, i2):
                best, bj = 0, None
                for j in range(j1, j2):
                    if j in used:
                        continue
                    r = ratio(a[i], b[j]) if abs(len(a[i]) - len(b[j])) < 0.5 * max(len(a[i]), len(b[j])) + 50 else 0
                    if r > best:
                        best, bj = r, j
                if bj is not None and best >= 0.8:
                    used.add(bj); pairs.append((i, bj, 'similar'))
                else:
                    dels.append(i)
            ins += [j for j in range(j1, j2) if j not in used]
    # verschobene Einträge (gleicher Text, andere Position)
    ins_by_t = collections.defaultdict(list)
    for j in ins:
        ins_by_t[b[j]].append(j)
    rest_d = []
    for i in dels:
        if ins_by_t.get(a[i]):
            j = ins_by_t[a[i]].pop(0); pairs.append((i, j, 'moved')); ins.remove(j)
        else:
            rest_d.append(i)
    # zweite Runde: ähnliche verschobene
    rest_d2 = []
    for i in rest_d:
        best, bj = 0, None
        for j in ins:
            r = ratio(a[i], b[j])
            if r > best:
                best, bj = r, j
        if bj is not None and best >= 0.9:
            pairs.append((i, bj, 'moved_similar')); ins.remove(bj)
        else:
            rest_d2.append(i)
    return pairs, rest_d2, ins


def word_diff(x, y, limit=6):
    xa, ya = x.split(), y.split()
    sm = difflib.SequenceMatcher(None, xa, ya, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != 'equal':
            out.append({'art': {'replace': 'anderes Wort', 'delete': 'nur Hauptquelle', 'insert': 'nur Zweitquelle'}[tag],
                        'q1': ' '.join(xa[i1:i2])[:200], 'q2': ' '.join(ya[j1:j2])[:200]})
    return out[:limit], len(out)


# ---------------------------------------------------------------- Sammlung bauen
def build_collection(coll, src1, src2, maic, report):
    groups, empty, meta1 = fawaz_groups(src1, coll)
    rows = load_src2(src2, coll)
    pairs, only1, only2 = align(groups, rows)
    rep = report[coll] = {'hauptquelle_eintraege': sum(len(g['nums']) for g in groups) + empty,
                          'hauptquelle_leer': empty, 'hauptquelle_textgruppen': len(groups),
                          'zweitquelle_eintraege': len(rows)}
    by_r = {}
    for gi, ri, how in pairs:
        by_r[ri] = (gi, how)
    pfx = 'b' if coll == 'bukhari' else 'm'
    entries = []
    abw = []
    st = collections.Counter()
    for ri, r in enumerate(rows):
        e = {'key': r['key'], 'n': r['disp'], 'book': r['book'], 'bab': (r['bab_ar'], r['bab_en']), 'ri': ri}
        if ri in by_r:
            gi, how = by_r[ri]
            g = groups[gi]
            e.update(ar=g['ar'], en=g['en'], t=g['t'], gi=gi)
            # Nummernprüfung
            nums1 = [x[0] for x in g['nums']]
            if coll == 'bukhari':
                expect = set()
                for x in nums1:
                    if isinstance(x, float):
                        sub = round((x - int(x)) * 10)
                        expect.add(f'{int(x)}{"abcdefghij"[sub - 1]}')
                    else:
                        expect.add(str(x))
                got = set()
                for part in re.split(r',\s*', r['disp']):
                    m = re.fullmatch(r'(\d+)-(\d+)', part)
                    if m:
                        got |= {str(k) for k in range(int(m.group(1)), int(m.group(2)) + 1)}
                    else:
                        got.add(part)
                # bei Bereichen ("5709-5712") hat die Hauptquelle Leereinträge für die Folgenummern
                num_ok = expect <= got and min(got, key=lambda s: int(re.match(r'\d+', s).group())) in expect
            else:
                exp = []
                for x in g['nums']:
                    an = x[1]
                    if an is None:
                        continue
                    an = str(an)
                    if '.' in an:
                        b_, s_ = an.split('.')
                        exp.append(b_ + 'abcdefghijklmnopqrstuvwxyz'[int(s_) - 1])
                    else:
                        exp.append(an)
                gotm = set(re.sub(r'\s', '', p) for p in re.split(r',', r['disp']))
                num_ok = (not exp) or any(x in gotm or x == r['key'] for x in exp)
                if not exp:
                    st['nummer_hauptquelle_fehlt'] += 1
            if not num_ok:
                st['nummer_abweichend'] += 1
                abw.append({'n': r['disp'], 'art': 'Nummer', 'hauptquelle': [str(x[0]) if coll == 'bukhari' else
                            f'{x[0]} ({x[1]})' for x in g['nums']]})
            if g['t'] == r['t']:
                st['arabisch_gleich'] += 1
            else:
                st['arabisch_abweichend'] += 1
                d, nd = word_diff(g['t'], r['t'])
                abw.append({'n': r['disp'], 'art': 'Arabisch (Wortlaut)', 'aehnlichkeit': round(ratio(g['t'], r['t']), 4),
                            'stellen': nd, 'beispiele': d})
            if how.startswith('moved'):
                st['position_abweichend'] += 1
                abw.append({'n': r['disp'], 'art': 'Position', 'hinweis': 'Hauptquelle ordnet den Eintrag an anderer Stelle ein '
                            f'(dort Nr. {", ".join(str(x[0]) for x in g["nums"])}); Reihenfolge nach sunnah.com übernommen'})
            # Buch
            b1 = {x[2]['book'] for x in g['nums'] if x[2]['book']}
            if b1 and r['book'] not in b1:
                st['buch_abweichend'] += 1
                abw.append({'n': r['disp'], 'art': 'Buch', 'hauptquelle': sorted(b1), 'zweitquelle': r['book']})
            # Englisch (nur Info)
            def ne(s): return ' '.join(re.sub(r'[^a-z0-9]+', ' ', (s or '').lower()).split())
            if ne(g['en']) != ne(r['en']):
                st['englisch_abweichend'] += 1
                rr = ratio(ne(g['en']), ne(r['en']))
                if rr < 0.9:
                    abw.append({'n': r['disp'], 'art': 'Englisch (deutlich)', 'aehnlichkeit': round(rr, 3)})
            if g.get('en_var'):
                abw.append({'n': r['disp'], 'art': 'Englisch Hauptquelle uneinheitlich in Mehrfachnummer'})
        else:
            # nur in der Zweitquelle: Text der Zweitquelle, gegen Drittquelle (M-AI-C) geprüft
            e.update(ar=r['ar'].strip(), en=(r['en'] or '').strip(), t=r['t'], src='sunnah.com')
            st['nur_zweitquelle'] += 1
            chk = maic_check(maic, coll, r['t'])
            abw.append({'n': r['disp'], 'art': 'fehlt in Hauptquelle (Text aus sunnah.com-Fassung übernommen)',
                        'drittquelle_M-AI-C': chk})
            st['nur_zweitquelle_drittquelle_' + chk['ergebnis']] += 1
        entries.append(e)
    # nur in der Hauptquelle (z. B. Muqaddima bei Muslim)
    pos_of_g = {by_r[ri][0]: k for k, ri in enumerate(r_['ri'] for r_ in entries) if ri in by_r}
    inserts = []
    for gi in sorted(only1):
        g = groups[gi]
        x = g['nums'][0]
        book = x[2]['book']
        # Position: hinter dem vorherigen gepaarten Eintrag der Hauptquelle
        prev = max([k for gg, k in pos_of_g.items() if gg < gi], default=-1)
        if coll == 'muslim' and book == 0:
            n = f'Muqaddima {x[2]["hadith"]}'
            key = f'0-{x[2]["hadith"]}'
        else:
            n = str(x[1]) if x[1] else str(x[0])
            key = 'x' + str(x[0])
            if not book and prev >= 0:
                book = entries[prev]['book']
        inserts.append((prev, {'key': key, 'n': n, 'book': book, 'bab': ('', ''), 'ar': g['ar'], 'en': g['en'],
                               't': g['t'], 'src': 'fawaz', 'gi': gi}))
        st['nur_hauptquelle'] += 1
        abw.append({'n': n, 'art': 'fehlt in Zweitquelle (Text aus Hauptquelle)', 'hauptquelle_nr': x[0]})
    for prev, e in sorted(inserts, key=lambda t: (-t[0], -t[1]['gi'])):
        entries.insert(prev + 1, e)
    rep['abgleich'] = dict(st)
    rep['abweichungen'] = abw
    # IDs
    for e in entries:
        e['id'] = pfx + re.sub(r'[^0-9A-Za-z-]', '-', e['key'])
    ids = [e['id'] for e in entries]
    if len(set(ids)) != len(ids):
        sys.exit(f'{coll}: IDs nicht eindeutig')
    return entries, rows


def maic_check(maic, coll, t):
    if not maic:
        return {'ergebnis': 'nicht_geprueft'}
    idx = maic[coll]
    sh = shingles(t.split(), 4)
    cnt = collections.Counter()
    for s in list(sh)[:400]:
        for k in idx['inv'].get(s, ()):
            cnt[k] += 1
    best = (0, None)
    for k, _ in cnt.most_common(5):
        r = ratio(t, idx['t'][k])
        if r > best[0]:
            best = (r, k)
    if best[1] is None:
        return {'ergebnis': 'nicht_gefunden'}
    res = 'gleich' if best[0] == 1 else ('nahezu_gleich' if best[0] >= 0.95 else ('aehnlich' if best[0] >= 0.8 else 'abweichend'))
    return {'ergebnis': res, 'aehnlichkeit': round(best[0], 4), 'maic_nr': idx['n'][best[1]]}


def load_maic(path):
    if not path or not os.path.exists(path):
        return None
    data = load_json(path)
    out = {}
    for coll, tag in (('bukhari', 'Bukhari'), ('muslim', 'Muslim')):
        rows = [r for r in data if tag in r['source']]
        t = [norm(r['text_ar']) for r in rows]
        inv = collections.defaultdict(list)
        for k, x in enumerate(t):
            for s in shingles(x.split(), 4):
                inv[s].append(k)
        out[coll] = {'t': t, 'inv': inv, 'n': [f"{r['chapter_no']}/{r['hadith_no'].strip()}" for r in rows]}
    return out


# ---------------------------------------------------------------- Beziehungen (Nebenketten, Wiederholungen, Muttafaq)
def key_base(key):
    m = re.match(r'^(\d+(?:/\d+)?)([A-Za-z]*)', key)
    return (m.group(1), m.group(2)) if m else (key, '')


def mark_side_chains(entries, report_list):
    """Gleiche Abdul-Baqi- bzw. Bukhari-Grundnummer mit Unterzählung (b, c …) → "of" = Haupt (erste Unterzählung)."""
    groups = collections.OrderedDict()
    for e in entries:
        if e.get('src') == 'fawaz' and e['key'].startswith(('0-', 'x')):
            continue
        b, suf = key_base(e['key'])
        groups.setdefault(b, []).append((suf, e))
    # Bukhari: Grundnummer steckt evtl. in einem Mehrfach-Eintrag (z. B. 6908b → „6907, 6908“)
    in_multi = {}
    for e in entries:
        if ',' in e['n'] and re.fullmatch(r'[\d, ]+', e['n']):
            for x in re.split(r',\s*', e['n']):
                in_multi[x] = e
    for b, lst in groups.items():
        if len(lst) == 1 and lst[0][0] and b in in_multi:
            lst.insert(0, ('', in_multi[b]))
    n = 0
    for b, lst in groups.items():
        if len(lst) < 2:
            continue
        main = next((e for s, e in lst if s.lower() == 'a'), None) or next((e for s, e in lst if s == ''), None) or lst[0][1]
        for s, e in lst:
            if e is main:
                continue
            e['of'] = main['id']
            main.setdefault('alt', []).append(e['n'])
            n += 1
            report_list.append((e, main))
    return n


def matn_info(entries):
    for e in entries:
        mw, comp = split_isnad(e['t'])
        e['_mw'] = mw
        e['_comp'] = comp
        e['_sh'] = shingles(mw)


def comp_ok(a, b, j):
    if a['_comp'] and b['_comp']:
        return bool(a['_comp'] & b['_comp'])
    return j >= 0.95


MIN_MATN = 10   # Wörter; kürzere Matn (z. B. „mithlahu“) werden nie zusammengefasst
THR = 0.9


def build_inv(entries, filt):
    inv = collections.defaultdict(list)
    for k, e in enumerate(entries):
        if filt(e):
            for s in e['_sh']:
                inv[s].append(k)
    return inv


def candidates(e, inv, maxdf=300):
    cnt = collections.Counter()
    for s in e['_sh']:
        lst = inv.get(s)
        if lst and len(lst) <= maxdf:
            for k in lst:
                cnt[k] += 1
    return cnt


def mark_repeats(entries, report_list):
    """Bukhari: spätere Einträge mit nahezu identischem Matn → "rep" = Erstvorkommen. Ähnliche → "see"."""
    mains_inv = collections.defaultdict(list)
    all_inv = build_inv(entries, lambda e: len(e['_mw']) >= MIN_MATN)
    nrep = 0
    see = collections.defaultdict(list)
    for k, e in enumerate(entries):
        if e.get('of') or len(e['_mw']) < MIN_MATN:
            continue
        cnt = candidates(e, mains_inv)
        best = (0, None)
        need = 0.4 * len(e['_sh'])
        for c, hits in cnt.most_common(30):
            if hits < need:
                break
            j = msim(e, entries[c])
            if j >= THR and comp_ok(e, entries[c], j) and j > best[0]:
                best = (j, c)
        if best[1] is not None:
            m = entries[best[1]]
            e['rep'] = m['id']
            m.setdefault('reps', []).append(e['n'])
            nrep += 1
            report_list.append((e, m, best[0]))
        else:
            for s in e['_sh']:
                mains_inv[s].append(k)
    # Querverweise "see" (ähnlicher, aber nicht gleicher Wortlaut), max. 3 je Eintrag
    for k, e in enumerate(entries):
        if len(e['_mw']) < MIN_MATN or e.get('rep') or e.get('of'):
            continue
        cnt = candidates(e, all_inv)
        need = 0.3 * len(e['_sh'])
        cands = []
        for c, hits in cnt.most_common(40):
            if c == k or hits < need:
                continue
            o = entries[c]
            if o.get('rep') or o.get('of'):
                continue
            j = msim(e, o)
            if 0.75 <= j < THR and comp_ok(e, o, 1.0 if not (e['_comp'] and o['_comp']) else 0):
                cands.append((j, o['id']))
        for j, oid in sorted(cands, reverse=True)[:3]:
            see[e['id']].append(oid)
    nsee = 0
    for e in entries:
        if see.get(e['id']):
            e['see'] = see[e['id']]
            nsee += 1
    return nrep, nsee


def mark_agreed(bent, ment, report_list):
    inv = build_inv(bent, lambda e: len(e['_mw']) >= MIN_MATN and not e.get('rep') and not e.get('of'))
    n = 0
    for e in ment:
        if e.get('of') or len(e['_mw']) < MIN_MATN:
            continue
        cnt = candidates(e, inv)
        need = 0.4 * len(e['_sh'])
        best = (0, None)
        for c, hits in cnt.most_common(30):
            if hits < need:
                break
            j = msim(e, bent[c])
            if j >= THR and comp_ok(e, bent[c], j) and j > best[0]:
                best = (j, c)
        if best[1] is not None:
            b = bent[best[1]]
            e['agreed'] = b['id']
            if 'agreed' not in b:
                b['agreed'] = e['id']
            else:
                b.setdefault('agreed_more', []).append(e['id'])
            n += 1
            report_list.append((e, b, best[0]))
    return n


# ---------------------------------------------------------------- HadeethEnc (Deutsch)
def he_colls(attr):
    a = (attr or '').lower()
    out = set()
    if re.search(r'muttafaq|übereinstimmend bei|البخاري ومسلم|sowohl von al-buchary, als auch von muslim|في صحيحيهما', a):
        out |= {'bukhari', 'muslim'}
    if re.search(r'bukhari|buchary|البخاري', a):
        out.add('bukhari')
    if re.search(r'\bmuslim\b|رواه مسلم', a):
        out.add('muslim')
    return out


def he_matn(h):
    ar = h.get('hadeeth_ar') or ''
    segs = re.findall(r'«(.*?)»', ar, flags=re.S)
    if segs:
        return norm(' '.join(segs))
    intro = h.get('hadeeth_intro_ar') or ''
    if intro and ar.startswith(intro):
        ar = ar[len(intro):]
    return norm(ar)


def coverage(mw, tw):
    sm = difflib.SequenceMatcher(None, mw, tw, autojunk=False)
    return sum(b.size for b in sm.get_matching_blocks()) / max(1, len(mw))


def he_companion(h):
    intro = norm(h.get('hadeeth_intro_ar') or '')
    toks = set()
    for t in intro.split():
        t = 'ابو' if t in ('ابا', 'ابي') else t
        if t not in GENERIC and t not in ('عن', 'قال', 'قالت', 'ان', 'انه', 'انها', 'رسول', 'سمعت', 'كان') and len(t) > 2:
            toks.add(t)
    return toks


def assign_german(he, colls, report):
    invs = {}
    for c, ents in colls.items():
        inv = collections.defaultdict(list)
        for k, e in enumerate(ents):
            w = e['t'].split()
            for s in shingles(w, 3):
                inv[s].append(k)
        invs[c] = inv
    st = collections.Counter()
    log = []
    chosen = {}
    for hid, h in sorted(he.items(), key=lambda kv: int(kv[0])):
        cs = he_colls(h.get('attribution'))
        if not cs:
            continue
        st['kandidaten_quelle_bukhari_muslim'] += 1
        mw = he_matn(h).split()
        if len(mw) < 4:
            st['matn_zu_kurz'] += 1
            log.append({'he_id': hid, 'ergebnis': 'übersprungen: Matn zu kurz'})
            continue
        comp = he_companion(h)
        for c in sorted(cs):
            ents = colls[c]
            cnt = collections.Counter()
            msh = shingles(mw, 3)
            for s in msh:
                for k in invs[c].get(s, ())[:2000]:
                    cnt[k] += 1
            res = []
            for k, hits in cnt.most_common(25):
                if hits < 0.5 * len(msh):
                    break
                cov = coverage(mw, ents[k]['t'].split())
                res.append((cov, k))
            res.sort(reverse=True)
            good = [(cov, k) for cov, k in res if cov >= 0.9]
            if not good:
                st[f'{c}_keine_ausreichende_übereinstimmung'] += 1
                log.append({'he_id': hid, 'sammlung': c, 'ergebnis': 'keine Zuordnung',
                            'beste_abdeckung': round(res[0][0], 3) if res else 0,
                            'bester_kandidat': ents[res[0][1]]['n'] if res else None})
                continue
            best_cov, bk = good[0]
            # Eindeutigkeit: alle guten Kandidaten müssen zur selben Gruppe gehören (Haupt/Nebenkette/Wiederholung)
            def root(e):
                return e.get('of') or e.get('rep') or e['id']
            roots = {root(ents[k]) for cov, k in good if cov >= best_cov - 0.05}
            if len(roots) > 1:
                st[f'{c}_mehrdeutig'] += 1
                log.append({'he_id': hid, 'sammlung': c, 'ergebnis': 'mehrdeutig, keine Zuordnung',
                            'kandidaten': [ents[k]['n'] for cov, k in good[:6]]})
                continue
            # Haupt-Eintrag der Gruppe bevorzugen, wenn er ebenfalls ausreichend abdeckt
            r = next(iter(roots))
            cand = [(cov, k) for cov, k in good if ents[k]['id'] == r]
            if cand:
                best_cov, bk = cand[0]
            e = ents[bk]
            if comp and not (comp & set(e['t'].split()[:60])):
                st[f'{c}_gefaehrte_passt_nicht'] += 1
                log.append({'he_id': hid, 'sammlung': c, 'ergebnis': 'Überlieferer passt nicht, keine Zuordnung', 'kandidat': e['n']})
                continue
            prev = chosen.get(e['id'])
            if prev and prev[0] >= best_cov:
                st['doppelt_verworfen'] += 1
                log.append({'he_id': hid, 'sammlung': c, 'ergebnis': f'Hadith {e["n"]} bereits HadeethEnc {prev[1]} zugeordnet'})
                continue
            if prev:
                log.append({'he_id': prev[1], 'sammlung': c, 'ergebnis': f'ersetzt durch HadeethEnc {hid} (bessere Abdeckung)'})
            chosen[e['id']] = (best_cov, hid, e, h, mw)
    for eid, (cov, hid, e, h, mw) in chosen.items():
        e['de'] = (h.get('hadeeth') or '').strip()
        e['de_src'] = 'HadeethEnc'
        e['de_id'] = int(hid)
        # Anteil des Matn dieses Eintrags, den die HadeethEnc-Fassung abdeckt (kürzere Fassung → de_part)
        hm = e['_mw'] if e.get('_mw') else e['t'].split()
        rev = coverage(hm, mw) if hm else 1.0
        if rev < 0.8:
            e['de_part'] = True
            st['zugeordnet_teilfassung'] += 1
        log.append({'he_id': hid, 'zugeordnet': e['id'], 'n': e['n'], 'abdeckung': round(cov, 3),
                    'anteil_am_eintrag': round(rev, 3), 'quelle_he': h.get('attribution')})
    st['zugeordnet'] = len(chosen)
    report['hadeethenc'] = {'zaehlung': dict(st), 'protokoll': log}
    return len(chosen)


def fetch_he(outdir):
    import urllib.request, concurrent.futures as cf
    base = 'https://hadeethenc.com/api/v1'

    def get(url, tries=4):
        for t in range(tries):
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'hadith-builder'})
                with urllib.request.urlopen(req, timeout=60) as r:
                    return json.loads(r.read().decode('utf-8'))
            except Exception:
                if t == tries - 1:
                    raise
                time.sleep(2 + 3 * t)
    os.makedirs(outdir, exist_ok=True)
    cats = get(f'{base}/categories/list/?language=de')
    ids = {}
    for c in cats:
        p = 1
        while True:
            d = get(f'{base}/hadeeths/list/?language=de&category_id={c["id"]}&page={p}&per_page=500')
            for h in d.get('data', []):
                ids[h['id']] = 1
            if int(d.get('meta', {}).get('last_page', 1) or 1) <= p:
                break
            p += 1
    cache = os.path.join(outdir, 'de_all.json')
    res = load_json(cache) if os.path.exists(cache) else {}
    todo = [i for i in ids if i not in res]
    with cf.ThreadPoolExecutor(6) as ex:
        for i, d in ex.map(lambda i: (i, get(f'{base}/hadeeths/one/?language=de&id={i}')), todo):
            res[i] = d
    with open(cache, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False)
    print('HadeethEnc de:', len(res))


# ---------------------------------------------------------------- Buchtitel Deutsch (eigene Übersetzung)
DE_BUKHARI = {
    1: 'Der Beginn der Offenbarung', 2: 'Der Glaube', 3: 'Das Wissen', 4: 'Die Gebetswaschung (Wudu)',
    5: 'Die Ganzkörperwaschung (Ghusl)', 6: 'Die Menstruation', 7: 'Die Trockenreinigung (Tayammum)',
    8: 'Das Gebet', 9: 'Die Gebetszeiten', 10: 'Der Gebetsruf (Adhan)', 11: 'Das Freitagsgebet',
    12: 'Das Gebet bei Gefahr', 13: 'Die beiden Feste (Eid)', 14: 'Das Witr-Gebet',
    15: 'Das Gebet um Regen (Istisqa)', 16: 'Die Sonnen- und Mondfinsternis', 17: 'Die Niederwerfung beim Koranlesen',
    18: 'Das Verkürzen des Gebets', 19: 'Das Nachtgebet (Tahajjud)',
    20: 'Der Vorzug des Gebets in den Moscheen von Mekka und Medina', 21: 'Handlungen während des Gebets',
    22: 'Das Vergessen im Gebet (Sahw)', 23: 'Die Begräbnisse', 24: 'Die Zakat', 25: 'Die Pilgerfahrt (Hajj)',
    26: 'Die Umra', 27: 'Der an der Pilgerfahrt Gehinderte', 28: 'Die Sühne für das Jagen im Weihezustand',
    29: 'Die Vorzüge Medinas', 30: 'Das Fasten', 31: 'Das Tarawih-Gebet', 32: 'Der Vorzug der Nacht der Bestimmung',
    33: 'Der Rückzug in die Moschee (I’tikaf)', 34: 'Die Kaufgeschäfte', 35: 'Der Vorauszahlungskauf (Salam)',
    36: 'Das Vorkaufsrecht (Schuf’a)', 37: 'Miete und Lohnarbeit', 38: 'Die Schuldübertragung (Hawala)',
    39: 'Die Bürgschaft (Kafala)', 40: 'Die Bevollmächtigung (Wakala)', 41: 'Die Feldbestellung (Muzara’a)',
    42: 'Die Bewässerung (Musaqat)', 43: 'Darlehen, Schuldentilgung, Vermögenssperre und Zahlungsunfähigkeit',
    44: 'Die Rechtsstreitigkeiten', 45: 'Die Fundsachen (Luqata)', 46: 'Das Unrecht', 47: 'Die Teilhaberschaft',
    48: 'Das Pfand', 49: 'Die Freilassung von Sklaven', 50: 'Der Freikaufvertrag (Mukatab)',
    51: 'Die Schenkung, ihr Vorzug und die Ermunterung dazu', 52: 'Die Zeugenaussagen', 53: 'Die Versöhnung',
    54: 'Die Bedingungen', 55: 'Die Testamente', 56: 'Der Dschihad und die Feldzüge', 57: 'Das Beutefünftel (Khumus)',
    58: 'Die Dschizya und die Friedensverträge', 59: 'Der Beginn der Schöpfung', 60: 'Die Propheten',
    61: 'Die Vorzüge (Manaqib)', 62: 'Die Vorzüge der Gefährten des Propheten ﷺ', 63: 'Die Vorzüge der Ansar',
    64: 'Die Feldzüge (Maghazi)', 65: 'Die Koranauslegung (Tafsir)', 66: 'Die Vorzüge des Korans',
    67: 'Die Ehe', 68: 'Die Scheidung', 69: 'Der Unterhalt', 70: 'Die Speisen', 71: 'Das Geburtsopfer (Aqiqa)',
    72: 'Schlachten und Jagd', 73: 'Die Opfertiere', 74: 'Die Getränke', 75: 'Die Kranken', 76: 'Die Heilkunde',
    77: 'Die Kleidung', 78: 'Das gute Benehmen (Adab)', 79: 'Das Bitten um Erlaubnis', 80: 'Die Bittgebete',
    81: 'Das Erweichen der Herzen (Riqaq)', 82: 'Die Vorherbestimmung (Qadar)', 83: 'Eide und Gelübde',
    84: 'Die Sühne für Eide', 85: 'Das Erbrecht', 86: 'Die festgesetzten Strafen (Hudud)', 87: 'Das Blutgeld (Diya)',
    88: 'Die Abtrünnigen und Widerspenstigen', 89: 'Der Zwang', 90: 'Die Kunstgriffe (Hiyal)',
    91: 'Die Traumdeutung', 92: 'Die Prüfungen und Wirren (Fitan)', 93: 'Die Urteile und das Richteramt',
    94: 'Die Wünsche', 95: 'Die Einzelüberlieferungen', 96: 'Das Festhalten an Koran und Sunna',
    97: 'Die Einheit Allahs (Tauhid)',
}
DE_MUSLIM = {
    0: 'Die Einleitung (Muqaddima)', 1: 'Der Glaube', 2: 'Die Reinheit', 3: 'Die Menstruation', 4: 'Das Gebet',
    5: 'Die Moscheen und Gebetsstätten', 6: 'Das Gebet der Reisenden und seine Verkürzung', 7: 'Das Freitagsgebet',
    8: 'Das Gebet der beiden Feste', 9: 'Das Gebet um Regen', 10: 'Die Sonnen- und Mondfinsternis',
    11: 'Die Begräbnisse', 12: 'Die Zakat', 13: 'Das Fasten', 14: 'Der Rückzug in die Moschee (I’tikaf)',
    15: 'Die Pilgerfahrt (Hajj)', 16: 'Die Ehe', 17: 'Das Stillen', 18: 'Die Scheidung',
    19: 'Der Verfluchungseid (Li’an)', 20: 'Die Freilassung von Sklaven', 21: 'Die Kaufgeschäfte',
    22: 'Die Bewässerungspacht (Musaqat)', 23: 'Das Erbrecht', 24: 'Die Schenkungen', 25: 'Das Testament',
    26: 'Das Gelübde', 27: 'Die Eide', 28: 'Qasama-Eid, Wegelagerer, Wiedervergeltung und Blutgeld',
    29: 'Die festgesetzten Strafen (Hudud)', 30: 'Die Gerichtsurteile', 31: 'Die Fundsachen',
    32: 'Der Dschihad und die Feldzüge', 33: 'Die Herrschaft (Imara)',
    34: 'Jagd, Schlachten und erlaubte Tiere', 35: 'Die Opfertiere', 36: 'Die Getränke',
    37: 'Kleidung und Schmuck', 38: 'Die Umgangsformen', 39: 'Der Friedensgruß (Salam)',
    40: 'Die Wortwahl und weiteres gutes Benehmen', 41: 'Die Dichtung', 42: 'Die Träume', 43: 'Die Vorzüge (des Propheten ﷺ)',
    44: 'Die Vorzüge der Gefährten', 45: 'Güte, Verwandtschaftspflege und gutes Benehmen', 46: 'Die Vorherbestimmung (Qadar)',
    47: 'Das Wissen', 48: 'Gedenken, Bittgebet, Reue und Bitte um Vergebung', 49: 'Das Erweichen der Herzen (Riqaq)',
    50: 'Die Reue', 51: 'Die Eigenschaften der Heuchler', 52: 'Der Jüngste Tag, das Paradies und die Hölle',
    53: 'Das Paradies, seine Wonnen und seine Bewohner', 54: 'Die Prüfungen und die Vorzeichen der Stunde',
    55: 'Weltentsagung und Erweichen der Herzen (Zuhd)', 56: 'Die Koranauslegung (Tafsir)',
}


# ---------------------------------------------------------------- Ausgabe
def first_num(n):
    m = re.search(r'\d+', n)
    return int(m.group()) if m else 0


def last_num(n):
    m = re.findall(r'\d+', n)
    return int(m[-1]) if m else 0


def write_collection(coll, entries, rows, outdir, meta1):
    os.makedirs(os.path.join(outdir, coll), exist_ok=True)
    titles = {}
    for r in rows:
        titles.setdefault(r['book'], (r['book_en'], r['book_ar']))
    de_t = DE_BUKHARI if coll == 'bukhari' else DE_MUSLIM
    if coll == 'muslim':
        titles.setdefault(0, ('Introduction', 'المقدمة'))
    books = collections.OrderedDict()
    for e in entries:
        books.setdefault(e['book'], []).append(e)
    idx_books, sizes, nch_all = [], {}, 0
    for b in sorted(books):
        lst = books[b]
        chapters, ckey, cnum = [], None, 0
        hs = []
        for e in lst:
            bab = e['bab']
            h = {'id': e['id'], 'n': e['n']}
            if bab[0] or bab[1]:
                if bab != ckey:
                    cnum += 1
                    chapters.append({'c': cnum, 'en': bab[1], 'ar': bab[0]})
                    ckey = bab
                h['c'] = cnum
            h['ar'] = e['ar']
            h['en'] = e['en']
            h['de'] = e.get('de', '')
            h['de_src'] = e.get('de_src', '')
            if e.get('de_id'):
                h['de_id'] = e['de_id']
            for k in ('de_part', 'of', 'alt', 'rep', 'reps', 'see', 'agreed', 'agreed_more', 'src'):
                if e.get(k):
                    h[k] = e[k]
            hs.append(h)
        nch_all += len(chapters)
        en_t, ar_t = titles.get(b, ('', ''))
        data = {'b': b, 'chapters': chapters, 'h': hs}
        path = os.path.join(outdir, coll, f'{b}.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
        sizes[b] = os.path.getsize(path)
        idx_books.append({'b': b, 'en': en_t.strip(), 'ar': ar_t.strip(), 'de': de_t.get(b, ''), 'count': len(hs),
                          'chapters': len(chapters), 'first': first_num(lst[0]['n']), 'last': last_num(lst[-1]['n']),
                          'unique': sum(1 for e in lst if not e.get('of') and not e.get('rep'))})
    return idx_books, sizes, nch_all


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src1'); ap.add_argument('--src2'); ap.add_argument('--he'); ap.add_argument('--out')
    ap.add_argument('--report'); ap.add_argument('--fetch-he', metavar='DIR')
    ap.add_argument('--seed', type=int, default=20261201)
    a = ap.parse_args()
    if a.fetch_he:
        fetch_he(a.fetch_he)
        return
    report = {'quellen': {
        'hauptquelle': 'fawazahmed0/hadith-api (ara-/eng-bukhari, ara-/eng-muslim)',
        'zweitquelle': 'sunnah.com-Fassung via Hugging Face: ghazaliDev/Sahih_Al-Bukhari, ghazaliDev/Sahih_Muslim '
                       '(Buch, Kapitel, Zitiernummer) + meeAtif/hadith_datasets (URL-Schlüssel)',
        'drittquelle': 'M-AI-C/all_hadith (nur für Einträge, die in der Hauptquelle fehlen)',
        'deutsch': 'HadeethEnc API v1 (language=de)'}}
    maic = load_maic(os.path.join(a.src2, 'allhadith_bm.json'))
    colls, rowsd, metas = {}, {}, {}
    for coll in ('bukhari', 'muslim'):
        ents, rows = build_collection(coll, a.src1, a.src2, maic, report)
        colls[coll], rowsd[coll] = ents, rows
    # Beziehungen
    samples = {'of': [], 'rep': [], 'agreed': []}
    for coll in ('bukhari', 'muslim'):
        matn_info(colls[coll])
    n_of = {c: mark_side_chains(colls[c], samples['of']) for c in colls}
    n_rep, n_see = mark_repeats(colls['bukhari'], samples['rep'])
    n_agr = mark_agreed(colls['bukhari'], colls['muslim'], samples['agreed'])
    # Deutsch
    n_de = 0
    if a.he and os.path.exists(a.he):
        n_de = assign_german(load_json(a.he), colls, report)
    # Ausgabe
    index = {}
    sizes_all = {}
    stats = {}
    for coll, title in (('bukhari', 'Sahih al-Bukhari'), ('muslim', 'Sahih Muslim')):
        books, sizes, nch = write_collection(coll, colls[coll], rowsd[coll], a.out, None)
        uniq = sum(1 for e in colls[coll] if not e.get('of') and not e.get('rep'))
        index[coll] = {'title': title, 'unique': uniq, 'books': books}
        sizes_all[coll] = sizes
        stats[coll] = {'buecher': len(books), 'kapitel': nch, 'eintraege': len(colls[coll]), 'unique': uniq,
                       'nebenketten_of': n_of[coll], 'groesse_bytes': sum(sizes.values()),
                       'groesste_datei': max(sizes.items(), key=lambda kv: kv[1])}
    m_agreed_main = sum(1 for e in colls['muslim'] if e.get('agreed') and not e.get('of'))
    index['unique_all'] = index['bukhari']['unique'] + index['muslim']['unique'] - m_agreed_main
    with open(os.path.join(a.out, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(index, f, ensure_ascii=False, separators=(',', ':'))
    stats['bukhari'].update(wiederholungen_rep=n_rep, querverweise_see=n_see)
    stats['muttafaq_agreed'] = n_agr
    stats['muttafaq_bukhari_mit_mehreren_muslim'] = sum(1 for e in colls['bukhari'] if e.get('agreed_more'))
    stats['unique_all'] = index['unique_all']
    stats['deutsch_hadeethenc'] = n_de
    report['statistik'] = stats
    # Stichproben
    rnd = random.Random(a.seed)

    def snip(e):
        return ' '.join(e['_mw'][:18]) if e.get('_mw') else e['t'][:120]
    smp = {}
    for kind in ('rep', 'of', 'agreed'):
        lst = samples[kind]
        pick = rnd.sample(lst, min(20, len(lst)))
        out = []
        for t in pick:
            x, y = t[0], t[1]
            d = {'eintrag': x['id'], 'n': x['n'], 'bezug': y['id'], 'bezug_n': y['n'],
                 'ausschnitt_eintrag': snip(x), 'ausschnitt_bezug': snip(y)}
            if len(t) > 2:
                d['aehnlichkeit'] = round(t[2], 3)
            out.append(d)
        smp[kind] = out
    report['stichproben'] = smp
    # Rauchtest
    def find(coll, n):
        return next((e for e in colls[coll] if e['n'] == n), None)
    smoke = {}
    for coll, n, ar_kw, en_kw in (('bukhari', '1', 'انما الاعمال بالنيات', 'intention'),
                                  ('bukhari', '7563', 'كلمتان حبيبتان الي الرحمن', 'two words'),
                                  ('muslim', '8a', 'فانه جبريل', 'Gabriel')):
        e = find(coll, n)
        smoke[f'{coll} {n}'] = bool(e) and ar_kw in e['t'] and en_kw.lower() in e['en'].lower()
    report['rauchtest'] = smoke
    with open(a.report, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps({'statistik': stats, 'rauchtest': smoke}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
