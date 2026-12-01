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
            hj_muslim.json (optional)          (AhmedBaset/hadith-json, sunnah.com-Scrape; nur für die Muqaddima)
  --src3  Ordner mit 706_pages.jsonl: Sahih al-Bukhari, Ausgabe Mustafa al-Bugha (Shamela, Datensatz
          AuthenticIlm/Shamela4_Full_DB, Buch 706) – Atraf (Wiederholungen) und Takhrij bei Muslim
  --he    HadeethEnc-Cache (de_all.json, erzeugt mit --fetch-he DIR)
  --out   Zielordner (data/hadith)
  --report  Prüfbericht (JSON)

Ausgabe je Hadith (data/hadith/<sammlung>/<buch>.json, Feld "h"):
  id      stabile ID (b + sunnah.com-Schlüssel bzw. m + Schlüssel, z. B. "b1", "b402b", "m8a", "m1697-1698a", "m0-3")
  n       Zitiernummer wie auf sunnah.com („1“, „272, 273“, „8a“, „884b, c“; Muslim-Einleitung: „Muqaddima 3“)
  c       Kapitel (bab) innerhalb des Buchs, falls die Zweitquelle eines nennt
  ar/en   Text Arabisch/Englisch (Hauptquelle; "src":"sunnah.com" = fehlt dort, aus der Zweitquelle übernommen)
  de, de_src, de_id   deutsche Übersetzung von HadeethEnc (de_part: HadeethEnc gibt nur einen Teil des Eintrags wieder)
  fix / en_fix  Arabisch bzw. Englisch aus der sunnah.com-Fassung übernommen (Fehler der Hauptquelle, siehe Bericht)
  en_src        Herkunft des Englischen, wenn nicht Hauptquelle (Muqaddima: anderer Übersetzer)
  en_note       deutscher Hinweis, wenn der englische Kopf einen anderen Überlieferer nennt als das Arabische
  n_note        Begründung einer Nummernkorrektur
  of / of_b / alt   Nebenkette (gleiche Grundnummer, Unterzählung b, c …) → ID und Buch des Haupt-Hadiths /
                    Haupt: zitierte Nebennummern
  rep / rep_b / rep_n / rep_src / reps   Bukhari: Wiederholung → ID, Buch, Nummer des Erstvorkommens; rep_src
                    "atraf" (Atraf der Ausgabe al-Bugha) oder "text" (nahezu wortgleich, Textvergleich ≥ 0,9);
                    Erstvorkommen: Nummern der Wiederholungen
  see           ähnlicher, aber abweichender Wortlaut (Querverweis, max. 3)
  agreed / agreed_b / agreed_n / agreed_src   Muttafaq ʿalaih nach der Takhrij der Ausgabe al-Bugha
                    („أخرجه مسلم … رقم“): Haupt-Hadith der anderen Sammlung (agreed_more: weitere)
  agreed_see    Takhrij-Partner, der selbst eine versteckte Wiederholung ist: nur Querverweis, Eintrag bleibt sichtbar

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


# Englisch aus der sunnah.com-Fassung, wo die Hauptquelle nachweislich falsch zuordnet (geprüft)
EN_FROM_S2 = {
    'bukhari': {
        '2624': 'Englisch der Hauptquelle gehört zu Bukhari 2620 (Asmāʾ); Arabisch: Söhne Ṣuhaibs/Marwān',
        '4023': 'Hauptquelle hängt den Teil über die Gefangenen von Badr an, der im Arabischen zu 4024 gehört',
        '4024': 'Hauptquelle lässt den ersten Teil (Jubair ibn Muṭʿim, Gefangene von Badr) weg',
    },
}
# Nummernkorrektur (Sammlung, zitierte Nummer, Buch) -> (neue Nummer, Begründung)
NUM_FIX = {
    ('muslim', '2383', 44): ('2483', 'Nummer korrigiert: sunnah.com und Hauptquelle führen diesen Hadith (Vorzug '
                             'ʿAbdullāh ibn Salāms, Buch 44, In-book 210) als „2383“; nach Abdul-Baqi ist es 2483 (steht '
                             'zwischen 2482 und 2484; al-Bugha verweist in der Takhrij auf Muslim 2483).'),
}
# Englischer Kopf nennt einen anderen Überlieferer als der arabische Text (Quellfehler, auch bei sunnah.com).
# Englisch bleibt unverändert, nur Hinweis.
MUQ_EN_INCOMPLETE = {36, 76, 81, 84, 92}   # englischer Text in hadith-json verstümmelt/abgebrochen (Zweitprüfung)
EN_EMPTY_OK = {('muslim', '2525a')} | {('muslim', f'Muqaddima {k}') for k in MUQ_EN_INCOMPLETE}
EN_NOTES = {
    'bukhari': {
        '2170': 'Hinweis: Im arabischen Text ist der Überlieferer ʿUmar (Mālik ibn Aus hörte ʿUmar), nicht Ibn ʿUmar.',
        '2715': 'Hinweis: Im arabischen Text ist der Überlieferer Jarīr ibn ʿAbdillāh, nicht Jābir.',
        '7204': 'Hinweis: Im arabischen Text ist der Überlieferer Jarīr ibn ʿAbdillāh, nicht Jābir.',
        '3997': 'Hinweis: Im arabischen Text überliefert Ibn Khabbāb (von Abū Saʿīd al-Khudrī), nicht Ibn ʿAbbās.',
        '4670': 'Hinweis: Im arabischen Text ist der Überlieferer Ibn ʿUmar, nicht Ibn ʿAbbās.',
        '6433': 'Hinweis: Im arabischen Text überliefert Ibn Abān (Ḥumrān, von ʿUthmān), nicht Ibn ʿAbbās.',
        '6931': 'Hinweis: Im arabischen Text überliefern Abū Salama und ʿAṭāʾ ibn Yasār (von Abū Saʿīd al-Khudrī), '
                'nicht „ʿAbdullāh ibn ʿAmr ibn Yasār“.',
        '4011': 'Hinweis: Im arabischen Text heißt der Überlieferer ʿAbdullāh ibn ʿĀmir ibn Rabīʿa, nicht ibn ʿAmr.',
        '5679': 'Hinweis: Im arabischen Text heißt die Überliefererin ar-Rubayyiʿ bint Muʿawwidh ibn ʿAfrāʾ, nicht bint Muʿādh.',
    },
    'muslim': {
        '2732a': 'Hinweis: Im arabischen Text ist der Überlieferer Abū d-Dardāʾ, nicht Abū Dharr.',
        '2352b': 'Hinweis: Im arabischen Text ist der Überlieferer Jarīr, nicht Jābir.',
        '2476a': 'Hinweis: Im arabischen Text ist der Überlieferer Jarīr, nicht Jābir.',
        '1159m': 'Hinweis: Im arabischen Text berichtet Abū Qilāba (von Abū l-Malīḥ), nicht Abū Qatāda.',
    },
}


def maic_word_check(maic, coll, t1, t2):
    """Bei Wortabweichung Hauptquelle (t1) ↔ sunnah.com (t2): stützt M-AI-C die sunnah.com-Lesart?"""
    if not maic:
        return 'nicht_geprueft'
    chk = maic_check(maic, coll, t2)
    if chk['ergebnis'] in ('nicht_gefunden', 'nicht_geprueft'):
        return 'nicht_gefunden'
    mt = ' ' + maic[coll]['t'][maic[coll]['n'].index(chk['maic_nr'])] + ' '
    a, b = t1.split(), t2.split()
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    res = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        w1 = ' ' + ' '.join(a[max(0, i1 - 3):i2 + 3]) + ' '
        w2 = ' ' + ' '.join(b[max(0, j1 - 3):j2 + 3]) + ' '
        res.append((w2 in mt) and (w1 not in mt))
    return 'stuetzt_sunnah.com' if res and all(res) else 'stuetzt_nicht'


def build_muqaddima(src2, maic, groups, report):
    """Einleitung (Muqaddima) aus der sunnah.com-Fassung in AhmedBaset/hadith-json; nur Einträge, deren Arabisch
    (normalisiert) exakt mit M-AI-C übereinstimmt. Zählung „Muqaddima N“ = Nummer bei M-AI-C (deckt sich mit der
    Zählung der Hauptquelle, soweit diese Text hat: 3, 4)."""
    path = os.path.join(src2, 'hj_muslim.json')
    out, log = [], []
    if not os.path.exists(path) or not maic:
        return out
    hj = [h for h in load_json(path)['hadiths'] if h['chapterId'] == 0]
    mi = maic['muslim_intro']
    fw = {g['t']: g for g in groups if g['nums'][0][2]['book'] == 0}
    for k, h in enumerate(hj):
        t = norm(h['arabic'])
        hit = [n for n, x in mi if x == t]
        if len(hit) != 1:
            log.append({'hadith_json_pos': k + 1, 'ergebnis': 'nicht übernommen (keine exakte Übereinstimmung mit M-AI-C)'})
            continue
        n = hit[0]
        en = ' '.join(((h['english'].get('narrator') or '') + ' ' + (h['english'].get('text') or '')).split())
        e = {'key': f'0-{n}', 'n': f'Muqaddima {n}', 'book': 0, 'bab': ('', ''), 'ar': h['arabic'].strip(), 'en': en,
             't': t, 'src': 'sunnah.com', 'en_src': 'sunnah.com-Einleitung (anderer Übersetzer)'}
        if n in MUQ_EN_INCOMPLETE:
            e['en'] = ''
            e['en_note'] = ('Hinweis: Die englische Übersetzung ist in der Quelle unvollständig und wird deshalb '
                            'nicht angezeigt.')
        if t in fw:      # Hauptquelle hat denselben Text
            e['ar'] = fw[t]['ar']
            e['src'] = 'fawaz'
        out.append(e)
        log.append({'hadith_json_pos': k + 1, 'n': e['n'], 'ergebnis': 'übernommen'})
    report['muqaddima'] = {'hadith_json': len(hj), 'uebernommen': len(out), 'protokoll': log,
                           'hinweis': 'Hauptquelle hatte nur 3 Texte (3, 4, 15); 15 ist dort mit einer weiteren Kette '
                                      'zusammengezogen und weicht ab – ersetzt durch die sunnah.com-Fassung.'}
    return out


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
    korr = report.setdefault('korrekturen_arabisch', [])
    enkorr = report.setdefault('korrekturen_englisch', [])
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
            if g['t'] == r['t'] and '\ufffd' not in g['ar']:
                st['arabisch_gleich'] += 1
            else:
                st['arabisch_abweichend'] += 1
                d, nd = word_diff(g['t'], r['t'])
                item = {'n': r['disp'], 'art': 'Arabisch (Wortlaut)', 'aehnlichkeit': round(ratio(g['t'], r['t']), 4),
                        'stellen': nd, 'beispiele': d}
                fix = None
                if '\ufffd' in g['ar']:
                    if '\ufffd' in r['ar']:
                        sys.exit(f'{coll} {r["disp"]}: U+FFFD in beiden Quellen')
                    fix = 'Hauptquelle enthält U+FFFD (zerstörtes Zeichen)'
                else:
                    mc = maic_word_check(maic, coll, g['t'], r['t'])
                    item['drittquelle_M-AI-C'] = mc
                    if mc == 'stuetzt_sunnah.com':
                        fix = 'Wortabweichung; Drittquelle M-AI-C stimmt mit sunnah.com überein'
                if fix:
                    e.update(ar=r['ar'].strip(), t=r['t'], fix='sunnah.com')
                    item['korrigiert'] = fix
                    st['arabisch_korrigiert_aus_sunnah.com'] += 1
                else:
                    item['korrigiert'] = 'nein (Hauptquelle beibehalten)'
                abw.append(item)
                korr.append(item)
            if how.startswith('moved'):
                st['position_abweichend'] += 1
                abw.append({'n': r['disp'], 'art': 'Position', 'hinweis': 'Hauptquelle ordnet den Eintrag an anderer Stelle ein '
                            f'(dort Nr. {", ".join(str(x[0]) for x in g["nums"])}); Reihenfolge nach sunnah.com übernommen'})
            # Buch
            b1 = {x[2]['book'] for x in g['nums'] if x[2]['book']}
            if b1 and r['book'] not in b1:
                st['buch_abweichend'] += 1
                abw.append({'n': r['disp'], 'art': 'Buch', 'hauptquelle': sorted(b1), 'zweitquelle': r['book']})
            # Englisch
            def ne(s): return ' '.join(re.sub(r'[^a-z0-9]+', ' ', (s or '').lower()).split())

            def nd(s): return ' '.join(w for w in ne(s).split() if not w.isdigit())
            s2en = ' '.join((r['en'] or '').split())
            if e['en'].strip().lower() == 'empty':
                e['en'] = s2en
                enkorr.append({'n': r['disp'], 'art': 'Platzhalter „empty“ entfernt', 'zweitquelle_leer': not s2en})
            elif r['disp'] in EN_FROM_S2.get(coll, {}):
                e['en'] = s2en; e['en_fix'] = 'sunnah.com'
                enkorr.append({'n': r['disp'], 'art': 'Englisch aus sunnah.com-Fassung', 'grund': EN_FROM_S2[coll][r['disp']]})
            elif s2en and nd(g['en']) == nd(s2en) and len(re.findall(r'\d+', s2en)) > len(re.findall(r'\d+', g['en'])):
                e['en'] = s2en; e['en_fix'] = 'sunnah.com'
                enkorr.append({'n': r['disp'], 'art': 'Englisch aus sunnah.com-Fassung', 'grund': 'Verweisnummern fehlten in der Hauptquelle'})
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
            st['muqaddima_hauptquelle_ersetzt'] += 1
            continue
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
    # Nummernkorrekturen
    for e in entries:
        fx = NUM_FIX.get((coll, e['n'], e['book']))
        if fx:
            abw.append({'n': e['n'], 'art': 'Nummer korrigiert', 'neu': fx[0], 'grund': fx[1]})
            e['n'], e['key'], e['n_note'] = fx[0], fx[0], fx[1]
    if coll == 'muslim':
        muq = build_muqaddima(src2, maic, groups, report)
        entries[0:0] = muq
        st['muqaddima_eintraege'] = len(muq)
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
        if coll == 'muslim':
            out['muslim_intro'] = [(int(r['hadith_no'].strip()), tt) for r, tt in zip(rows, t) if r['chapter_no'] == 1]
    return out


# ---------------------------------------------------------------- Atraf und Takhrij nach der Ausgabe al-Bugha
# Quelle: Sahih al-Bukhari, hrsg. Mustafa Dib al-Bugha (Dar Ibn Kathir/al-Yamama, Damaskus, 5. Aufl. 1993),
# Shamela-Fassung (Datensatz AuthenticIlm/Shamela4_Full_DB, Buch 706). Nach jedem Hadith stehen in eckigen Klammern
# die Stellen, an denen Bukhari ihn wiederholt (Atraf, nach R. M. Ridwan, Faharis al-Bukhari), bei Wiederholungen
# „[ر: N]“ = Verweis auf das Erstvorkommen. In den Fußnoten: „أخرجه مسلم … رقم: N“ (Muslim-Nummer nach Abdul-Baqi).
# Die Bugha-Zählung (1–7124) weicht von der Fath-al-Bari-Zählung ab; die Zuordnung erfolgt über den Text.
AR_DIG = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def _bugha_nums(s):
    out = []
    for tok in re.split(r'[،,]', s):
        tok = tok.strip().translate(AR_DIG)
        m = re.fullmatch(r'(\d+)\s*-\s*(\d+)', tok)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out += list(range(a, b + 1)) if 0 < b - a <= 6 else [a, b]   # „a - b“: Bereich nur bei kleinem Abstand
        elif re.fullmatch(r'\d+', tok):
            out.append(int(tok))
    return out


def load_bugha(path):
    pages = [json.loads(l) for l in open(path, encoding='utf-8')]
    pages.sort(key=lambda d: d['shamela_page_id'])
    units, cur = [], None
    for d in pages:
        body = (d['body'] or '').replace('\r', '\n')
        foot = d['footnotes'] or ''
        starts = list(re.finditer(r'(?m)^\s*([٠-٩]+)\s*-\s', body))
        if cur is not None:
            cur['text'] += '\n' + (body[:starts[0].start()] if starts else body)
        page_units = []
        for i, m in enumerate(starts):
            end = starts[i + 1].start() if i + 1 < len(starts) else len(body)
            head = re.sub(r'[ً-ٰٟ]', '', body[m.end():m.end() + 12]).strip()
            if head.startswith(('باب', 'كتاب', '(باب', '[باب')):   # nummerierte Kapitel-/Buchüberschrift
                cur = None
                continue
            cur = {'n': int(m.group(1).translate(AR_DIG)), 'text': body[m.end():end], 'foot': ''}
            units.append(cur)
            page_units.append(cur)
        if page_units:
            page_units[0]['foot'] += foot
        elif cur is not None:
            cur['foot'] += foot
    for x in units:
        # nur den Hadith selbst auswerten: was unter einer folgenden Kapitelüberschrift steht (muʿallaq-Texte mit
        # eigenen Klammern), gehört nicht zu dieser Nummer
        main = re.split(r'<span data-type=[\'"]title', x['text'])[0]
        x['first'], x['ref'], x['see'] = [], [], []
        for b in re.findall(r'\[([^\]]*)\]', main):
            b = b.strip()
            parts = re.split(r'و?انظر\s*:?', b, maxsplit=1)
            head = parts[0].strip(' -،,')
            if len(parts) > 1:
                x['see'] += _bugha_nums(parts[1])          # „وانظر“ = Querverweis, keine Wiederholung
            if head.startswith('ر'):
                x['ref'] += _bugha_nums(re.sub(r'^ر\s*:?', '', head))
            elif head and re.fullmatch(r'[٠-٩،,\s\-]+', head):
                x['first'] += _bugha_nums(head)
        x['t'] = norm(re.sub(r'\[[^\]]*\]', ' ', re.sub(r'<[^>]+>', ' ', main)))
        w = x['t'].split()
        x['sh2'] = {w[i] + ' ' + w[i + 1] for i in range(len(w) - 1)}
        x['mus'] = []
        for m in re.finditer(r'أخرجه مسلم(.*?)(?=\(|أخرجه|\Z)', x['foot'], flags=re.S):
            for g in re.findall(r'رقم[:\s]*([٠-٩]+(?:\s*(?:[،,]|و)\s*[٠-٩]+)*)', m.group(1)):
                x['mus'] += [int(v.translate(AR_DIG)) for v in re.findall(r'[٠-٩]+', g)]
    return units


def map_bugha(entries, units, minc=0.6):
    """Jeder Bukhari-Eintrag → Bugha-Einheit (monoton, Anteil gemeinsamer Wortpaare ≥ minc). Eine Bugha-Einheit kann
    mehrere sunnah.com-Einträge umfassen."""
    i, emap = 0, {}
    for e in entries:
        w = e['t'].split()
        sh = {w[k] + ' ' + w[k + 1] for k in range(len(w) - 1)}
        if not sh:
            continue
        best = (0, None)
        for q in range(max(0, i - 5), min(len(units), i + 40)):
            c = len(sh & units[q]['sh2']) / len(sh)
            if c > best[0]:
                best = (c, q)
        if best[1] is not None and best[0] >= 0.5:
            i = best[1]
            if best[0] >= minc:
                emap[e['id']] = (units[best[1]]['n'], round(best[0], 3))
    by_n = collections.defaultdict(list)
    for e in entries:
        if e['id'] in emap:
            by_n[emap[e['id']][0]].append(e['id'])
    return emap, by_n


def apply_atraf(entries, units, by_n, report_list, stat, rejected, grenz):
    """rep/reps aus den Atraf: Wiederholung → Haupt = Erstvorkommen (die Einheit mit der Stellenliste)."""
    byid = {e['id']: e for e in entries}
    pos = {e['id']: k for k, e in enumerate(entries)}
    un = {x['n']: x for x in units}
    heads = {n for n, x in un.items() if x['first'] or x['see']}
    listed = collections.defaultdict(set)
    for n in heads:
        for m in un[n]['first']:
            listed[m].add(n)
    related = set()
    for n, x in un.items():
        if x['first'] or x['ref'] or listed.get(n):
            related.update(by_n.get(n, []))
    for i in related:
        byid[i]['_bugha'] = True
    target = {}
    for n, x in un.items():
        if n in heads:
            continue
        refs = set(x['ref'])
        cand = refs & listed[n]
        if len(cand) == 1:
            target[n] = cand.pop(); stat['atraf_verweis_und_liste'] += 1
        elif not cand and not listed[n] and len(refs & heads) == 1:
            target[n] = (refs & heads).pop(); stat['atraf_nur_verweis'] += 1
        elif not refs and len(listed[n]) == 1:
            target[n] = next(iter(listed[n])); stat['atraf_nur_liste'] += 1
        elif refs or listed[n]:
            stat['atraf_mehrdeutig_nicht_gesetzt'] += 1
    rep = {}
    for n, t in target.items():
        if not by_n.get(n) or not by_n.get(t):
            stat['atraf_ohne_textzuordnung'] += 1
            continue
        main, me = by_n[t][0], by_n[n][0]      # nur der Haupteintrag der Bugha-Einheit (Folgeeinträge sind andere Texte)
        if me != main and pos[me] > pos[main] and not byid[me].get('of'):
            rep[me] = main
    for i in list(rep):           # Ketten auflösen (höchstens 3 Stufen)
        r, k = rep[i], 0
        while r in rep and k < 3:
            r, k = rep[r], k + 1
        rep[i] = r
    for i in sorted(rep, key=lambda x: pos[x]):
        e, m = byid[i], byid[rep[i]]
        if m.get('of') or m.get('rep'):
            continue
        ok, why = plausible(e, m)
        if ok and why == 'grenzfall':      # sichere Linie: ohne gemeinsame Inhaltswörter nicht verstecken
            grenz.append((e, m))
            ok = False
        if not ok:      # Pflichtprüfung nicht bestanden: nicht verstecken, nur Querverweis
            stat['atraf_verworfen_' + why] += 1
            e.setdefault('see', [])
            if m['id'] not in e['see']:
                e['see'].append(m['id'])
            rejected.append({'eintrag': e['n'], 'ziel': m['n'], 'grund': why})
            continue
        e['rep'] = m['id']
        e['rep_src'] = 'atraf'
        m.setdefault('reps', []).append(e['n'])
        report_list.append((e, m))
    return sum(1 for e in entries if e.get('rep_src') == 'atraf')


# Bekannte Fehler in den Takhrij-Fußnoten der Bugha-Ausgabe bzw. Nummernverschiebungen bei sunnah.com
# (Zweitprüfung): (Bukhari-ID der Einheit, Muslim-Nummer in der Fußnote) -> richtige Nummer / Muslim-ID / None
TAKHRIJ_FIX = {
    ('b117', 673): 763,          # Druckfehler 673 statt 763
    ('b2801', 766): 677,         # Druckfehler 766 statt 677
    ('b1375', 2769): 2869,       # Druckfehler 2769 statt 2869 (Kapitel „ʿArḍ maqʿad al-mayyit“)
    ('b1081', 694): 693,         # gemeint ist 693 (Anas, Reise nach Mekka)
    ('b1022', 1254): 'm1254b',   # Abdul-Baqi 1254 = Zaid ibn Arqam, bei sunnah.com 1254b
    ('b3949', 1254): 'm1254b',
    ('b6243', 2657): 'm2658a',   # sunnah.com zählt verschoben: Abdul-Baqi 2657 (Anteil an Zinā) = „2658a“
    ('b1358', 2658): 'm2658b',   # Abdul-Baqi 2658 (Fiṭra) = sunnah.com „2658b–g“
    ('b5270', 1691): None,       # Māʿiz-Fassungen; Zuordnung zum Haupt 1691a (ʿUmars Predigt) falsch
    ('b5569', 1947): 1974,       # Ziffernvertauschung bei Bugha (Salama b. al-Akwaʿ, Opferfleisch)
}
TAKHRIJ_EXTRA = {'m1691a': ['b6829', 'b6830']}   # ʿUmars Rajm-Predigt
# Hauptpartner (Viertprüfung): Muslim-ID -> Bukhari-ID
AGREED_MAIN = {'m1625a': 'b2625', 'm157a': 'b4635', 'm884a': 'b979', 'm1946a': 'b5391', 'm2869': 'b1375'}


# ---------------------------------------------------------------- Korrektur aus Druckausgaben (Shamela)
# Für Einträge, deren Arabisch in ALLEN sunnah.com-Kopien (ghazaliDev, meeAtif, hadith-json) und in der Hauptquelle
# abgebrochen oder verderbt ist: Text aus der Druckausgabe (Muslim: Abdul-Baqi, Shamela-Buch 1481; Bukhari: al-Bugha,
# Shamela-Buch 706). Nur für geprüfte Einträge (Liste), Abschnitt = vom Anfang des Eintrags bis zum Beginn des nächsten
# Eintrags bzw. Ende der Druck-Einheit. Seitenmarken ⦗…⦘, Fußnotenzeichen und Atraf-Klammern werden entfernt.
# Einzeln geprüfte Fälle (Abgleich mit der Druckausgabe). Der eigene Text bleibt erhalten; ergänzt wird nur, was fehlt:
#  PRINT_APPEND: Text bricht ab → fehlender Schluss aus dem Druck angehängt (bis zur nächsten Kette/zum Einheitsende)
#  PRINT_MERGE:  „أنّ“ mit dem folgenden Wort verschmolzen, dazwischen fehlen Wörter (meist ein Name, der bei sunnah.com
#                als Link verloren ging) → fehlende Wörter aus dem Druck eingesetzt
# Wert: (Befund, trägt Inhalt?)  – „Inhalt“ = fehlender Teil gehört zum Matn/zur Rahmenerzählung (Nachübersetzung)
PRINT_APPEND = {
    'b7112': ('zwei Sätze fehlen („وإن هؤلاء الذين بين أظهركم … وإن ذاك الذي بمكة …“)', True),
    'm820a': ('Schluss fehlt ab „أن هوّن على أمتي“ (zweite/dritte Rückfrage, sieben Lesarten, Bittgebete)', True),
    'm886a': ('Schluss fehlt ab „أخبرني جابر …“ („أن لا أذان للصلاة يوم الفطر …“)', True),
    'm897c': ('Schluss fehlt ab „فجعلت“ („تمطر حواليها وما تمطر بالمدينة قطرة …“)', True),
    'm899c': ('Schluss fehlt ab „أرى الناس“ (Freude über Wolken, Furcht vor Strafe, Sure 46:24)', True),
    'm984b': ('Schluss fehlt: „عبد أو حر صغير أو كبير“', True),
    'm1094a': ('Matn fehlt ganz: „لا يغرن أحدكم نداء بلال من السحور ولا هذا البياض حتى يستطير“', True),
}
PRINT_MERGE = {
    'm865': ('„أنّحدثاه“: „عمر وأبا هريرة“ fehlt (Isnad)', False),
    'm896': ('„أنّحدثهم“: „أنس بن مالك“ fehlt (Isnad)', False),
    'm897a': ('„أنّجمعة“: „رجلا دخل المسجد يوم“ fehlt (Rahmenerzählung)', True),
    'm142g': ('„أنّإني“: Rahmenerzählung (ʿUbaidullāh b. Ziyād bei Maʿqil) fehlt', True),
    'm1161a': ('„أنّصلى …“: „رسول الله/النبي“ fehlt', True), 'm1161d': ('„أنّصلى …“: Subjekt fehlt', True),
    'm1162e': ('„أنّرسول“: Leerzeichen fehlt', False),
    'm1166': ('„أنّالله …“: „رسول“ fehlt', True),
    'm1187e': ('„أنّأخبره“: Name fehlt (Isnad)', False), 'm1270a': ('„أنّحدثه“: Name fehlt (Isnad)', False),
    'm1288a': ('„أنّأخبره“: „عبيد الله بن عبد الله بن عمر“ fehlt (Isnad)', False),
    'm1409a': ('„أنّفقال أبان“: Rahmenerzählung (ʿUmar b. ʿUbaidillāh, Heirat) fehlt', True),
    'm1449c': ('„أنّحدثه“: Name fehlt (Isnad)', False),
    'm1460e': ('„أنّصلى …“: Subjekt fehlt', True), 'm1479e': ('„أنْأسأل“: Leerzeichen fehlt', False),
    'm1485b': ('„غير أنّقال“: Name fehlt (Kettenhinweis)', False), 'm1500c': ('„أنّصلى …“: Subjekt fehlt', True),
    'm1554c': ('„أنّوسلم“: Subjekt und Formel fehlen', True), 'm1606': ('„أنّسمعت“: „أبا هريرة قال“ fehlt (Isnad)', False),
    'm1610b': ('„أنّحدثه“: Name fehlt (Isnad)', False), 'm1706e': ('„أنّوسلم“: Subjekt und Formel fehlen', True),
    'm1759b': ('„أنّصلى …“: Subjekt fehlt', True), 'm1766a': ('„أنّالله …“: Subjekt fehlt', True),
    'm1840a': ('„أنّعليه …“: Subjekt fehlt', True), 'm1932c': ('„أنّالله …“: Subjekt fehlt', True),
'm2040h': ('„أنّحدثه“: Name fehlt (Isnad)', False),
    'm2092a': ('„أنّوسلم“: Subjekt und Formel fehlen', True),
    'm2122b': ('„غير أنّحديثهما“: Namen fehlen (Kettenhinweis)', False),
    'm2156b': ('„أنّأخبره“: Name fehlt (Isnad)', False), 'm2163b': ('„أنّعليه …“: Subjekt fehlt', True),
    'm2176a': ('„أنّالله …“: Subjekt fehlt', True), 'm2303a': ('„أنّحدثه“: Name fehlt (Isnad)', False),
    'm2365a': ('„أنّأخبره“: Name fehlt (Isnad)', False), 'm2449a': ('„أنّحدثه“: Name fehlt (Isnad)', False),
    'm2477': ('„أنّوسلم“: Subjekt und Formel fehlen', True), 'm2559d': ('„أنّوسلم“: Subjekt und Formel fehlen', True),
    'm2605b': ('„غير أنّفي حديث“: Name fehlt (Kettenhinweis)', False),
    'm2629': ('„أنّأخبره“: Name fehlt (Isnad)', False),
    'm2673d': ('„بلغني أنّحمل“: „عبد الله بن عمرو مارّ بنا …“ fehlt (Rahmenerzählung)', True),
    'm2688c': ('„أنّعليه …“: Subjekt fehlt', True), 'm2930b': ('„أنّالله …“: Subjekt fehlt', True),
    'm930': ('„أنّحدثه“: Name fehlt (Isnad)', False),
}


def load_print_units(path, kind):
    pages = [json.loads(l) for l in open(path, encoding='utf-8')]
    pages.sort(key=lambda d: d['shamela_page_id'])
    units, cur = [], None
    pat = r'(?m)^\s*([٠-٩]+)\s*-\s*(?:\(([٠-٩]+)\))?' if kind == 'muslim' else r'(?m)^\s*([٠-٩]+)\s*-\s'
    for d in pages:
        body = (d['body'] or '').replace('\r', '\n')
        starts = list(re.finditer(pat, body))
        if cur is not None:
            cur['text'] += '\n' + (body[:starts[0].start()] if starts else body)
        for i, m in enumerate(starts):
            end = starts[i + 1].start() if i + 1 < len(starts) else len(body)
            head = re.sub(r'[\u064B-\u065F\u0670]', '', body[m.end():m.end() + 12]).strip()
            if head.startswith(('باب', 'كتاب', '(باب', '[باب')):
                cur = None
                continue
            cur = {'text': body[m.end():end]}
            units.append(cur)
    for x in units:
        t = re.split(r'<span data-type=[\'"]title', x['text'])[0]
        t = re.sub(r'⦗[^⦘]*⦘', '', t)
        t = re.sub(r'<[^>]+>', ' ', t)
        t = re.sub(r'\(¬[٠-٩]+\)', '', t)
        t = re.sub(r'\[[^\]]*\]', ' ', t)
        t = re.sub(r'\([٠-٩]+\)\s*-\s*', '', t)          # eingebettete Nummern „(٨٩٥) -“
        x['clean'] = t
        toks = []
        for m in re.finditer(r'\S+', t):
            for part in norm(m.group()).split():
                toks.append((part, m.start(), m.end()))
        x['toks'] = toks
        x['w'] = [p for p, _, _ in toks]
        x['sh'] = {x['w'][i] + ' ' + x['w'][i + 1] for i in range(len(x['w']) - 1)}
    return units


def _find_seq(w, seq, start=0):
    k = len(seq)
    for i in range(start, len(w) - k + 1):
        if w[i:i + k] == seq:
            return i
    return -1


def print_segment(units, e, nxt):
    """Abschnitt der Druckausgabe für Eintrag e (bis zum Beginn von nxt)."""
    w = e['t'].split()
    sh = {w[i] + ' ' + w[i + 1] for i in range(len(w) - 1)}
    if not sh:
        return None
    u = max(units, key=lambda x: len(sh & x['sh']))      # Druck-Einheit mit der größten Übereinstimmung
    s0 = -1
    for k0 in (0, 1, 2):
        s0 = _find_seq(u['w'], w[k0:k0 + 5])
        if s0 >= 0:
            # vorangehende Wörter nur übernehmen, wenn sie zum Eintrag gehören (z. B. „و“ fehlt im Druck)
            for j in range(k0):
                if s0 > 0 and u['w'][s0 - 1] in (w[k0 - 1 - j], w[k0 - 1 - j].lstrip('و')):
                    s0 -= 1
            break
    if s0 < 0:
        return None
    end = len(u['w'])
    if nxt is not None:
        nw = nxt['t'].split()
        for k0 in (0, 1):
            p2 = _find_seq(u['w'], nw[k0:k0 + 5], s0 + 3)
            if p2 >= 0:
                end = p2 - k0 if k0 and u['w'][p2 - 1:p2] else p2
                break
    a, b = u['toks'][s0][1], u['toks'][end - 1][2]
    seg = ' '.join(u['clean'][a:b].split())
    # Plausibilität: der bisherige Text muss fast vollständig im Abschnitt stehen
    sw = norm(seg).split()
    fw = [x for x in w if x not in ('صلي', 'الله', 'عليه', 'وسلم')]      # „ﷺ“ im Druck statt ausgeschriebener Formel
    fs = [x for x in sw if x not in ('صلي', 'الله', 'عليه', 'وسلم')]
    cov = sum(m.size for m in difflib.SequenceMatcher(None, fw, fs, autojunk=False).get_matching_blocks()) / max(1, len(fw))
    return seg if cov >= 0.8 and len(fs) >= len(fw) * 0.9 else None


_MERGE_RE = re.compile('(?<![\u0621-\u064A])(أَ?ن[\u064B-\u0652]*)([\u0621-\u064A][\u0621-\u0652]*)')
_PRON = {'ه', 'ها', 'هم', 'هما', 'هن', 'ك', 'كم', 'كما', 'كن', 'ي', 'نا', 'ني', 'نه', 'نها', 'نهم', 'ما', 'ا'}
_FORMULA = ['صلي', 'الله', 'عليه', 'وسلم']
_CHAIN_START = {'حدثنا', 'وحدثنا', 'حدثني', 'وحدثني', 'حدثناه', 'وحدثناه', 'وحدثنيه', 'حدثنيه', 'اخبرنا', 'واخبرنا'}


def _best_unit(units, w):
    sh = {w[i] + ' ' + w[i + 1] for i in range(len(w) - 1)}
    return max(units, key=lambda x: len(sh & x['sh'])) if sh else None


def _print_text(u, i, j):
    """Originaltext (mit Taschkil) der Druck-Wörter i..j-1."""
    if j <= i:
        return ''
    t = u['clean'][u['toks'][i][1]:u['toks'][j - 1][2]]
    # Zeichen des Drucks wie im übrigen Text ausschreiben
    t = t.replace('ﷺ', ' صلى الله عليه وسلم ').replace('﵁', ' رضى الله عنه ').replace('﵂', ' رضى الله عنها ')
    t = t.replace('﵄', ' رضى الله عنهما ').replace('﷿', ' عز وجل ')
    return ' '.join(t.split())


def patch_append(units, e, nxt):
    w = e['t'].split()
    u = _best_unit(units, w)
    if u is None:
        return None
    uw = u['w']
    e0 = -1
    for ww in (w, [x for x in w if x not in _FORMULA]):     # „ﷺ“ im Druck: Formel ignorieren
        for L in (10, 8, 6, 5, 4, 3):
            hits, j = [], 0
            while True:
                p = _find_seq(uw, ww[-L:], j)
                if p < 0:
                    break
                hits.append(p + L)
                j = p + 1
            if hits:
                e0 = hits[0] if len(hits) == 1 else hits[-1]
                break
        if e0 >= 0:
            break
    if e0 < 0:
        return None
    end = len(uw)
    if nxt is not None:
        nw = nxt['t'].split()
        p2 = _find_seq(uw, nw[:4], e0)
        if p2 >= 0:
            end = p2
    k = e0
    while k < end and uw[k] not in _CHAIN_START:
        k += 1
    if k == e0:
        return None
    # Originaltext: auch die Satzzeichen nach dem letzten gemeinsamen Wort mitnehmen
    tail = _print_text(u, e0, k)
    return tail or None


def patch_merge(units, e):
    """Liefert neuen arabischen Text oder None."""
    ar = e['ar']
    w = e['t'].split()
    u = _best_unit(units, w)
    if u is None:
        return None
    uw = u['w']
    out, last, changed = [], 0, 0
    for m in _MERGE_RE.finditer(ar):
        rest = norm(m.group(2))
        head = m.group(1)
        if rest in _PRON or ('\u0651' not in head and '\u0652' not in head):
            continue
        # Kontext vor dem Token (normalisiert)
        bw = norm(ar[:m.start()]).split()
        while bw and bw[-1] in ('رضي', 'الله', 'عنه', 'عنها', 'عنهما', 'عنهم') and 'رضي' in bw[-4:]:
            bw.pop()                                   # „رضي الله عنه“ steht im Druck als Zeichen
        q = -1
        for L in (4, 3, 2):
            before = bw[-L:]
            j = 0
            while True:
                p = _find_seq(uw, before, j)
                if p < 0:
                    break
                if p + L < len(uw) and uw[p + L] == 'ان':
                    q = p + L + 1
                    break
                j = p + 1
            if q >= 0:
                break
        if q < 0:
            continue
        # Ende der fehlenden Wörter: nächstes Wort unseres Textes nach dem Token (ohne Formel-Reste)
        after = norm(ar[m.end():]).split()
        frag_end = m.end()
        anchor = rest
        if rest in _FORMULA:
            # Formelreste („…الله عليه وسلم“) gehören zum verschmolzenen Teil
            mm = re.match(r'(\s*(?:صلى|الله|عليه|وسلم))*', ar[m.end():])
            frag_end = m.end() + (mm.end() if mm else 0)
            after = norm(ar[frag_end:]).split()
            anchor = after[0] if after else None
        if not anchor:
            continue
        r = q
        while r < len(uw) and uw[r] != anchor and r - q < 40:
            r += 1
        if r >= len(uw) or uw[r] != anchor:
            continue
        if rest in _FORMULA and r - q >= 4 and uw[r - 1] == 'وسلم' and uw[r - 2] in ('عليه', 'علي'):
            r -= 4                                     # im Druck ausgeschriebene Formel nicht doppelt übernehmen
        missing = _print_text(u, q, r)
        if rest in _FORMULA:
            new = head + ' ' + missing + ' صلى الله عليه وسلم'
            frag_start = m.start()
        else:
            new = head + (' ' + missing if missing else '') + ' ' + m.group(2)
            frag_start = m.start()
            frag_end = m.end()
        out.append(ar[last:frag_start] + new)
        last = frag_end
        changed += 1
    if not changed:
        return None
    return ''.join(out) + ar[last:]


# Einzelkorrekturen nach Sichtprüfung (Druckfehler des Drucks nicht übernehmen bzw. Fall ohne passenden Druckabschnitt)
MANUAL_PATCH = {
    # m820a: Abschreibfehler des Drucks (Shamela) nach ʿAbd al-Bāqī/islamweb berichtigt
    'm820a': [('رددتها', 'رَدَدْتُكَهَا'), ('تسألينها', 'تَسْأَلُنِيهَا'),
              # Druck-Schreibung mit Schadda vor Fatha (\u0651\u064e)
              ('\u0641\u0642\u0644\u062a: \u0627\u0644\u0644\u0651\u064e\u0647\u064f\u0645\u0651\u064e! '
               '\u0627\u063a\u0652\u0641\u0650\u0631\u0652 \u0644\u0650\u0623\u064f\u0645\u0651\u064e'
               '\u062a\u0650\u064a.',
               'فَقُلْتُ: اللَّهُمَّ اغْفِرْ لِأُمَّتِي، اللَّهُمَّ اغْفِرْ لِأُمَّتِي.'),
              ('يَرْغَبُ إلى', 'يَرْغَبُ إِلَيَّ'), ('حتى إبراهيم', 'حَتَّى إِبْرَاهِيمُ صلى الله عليه وسلم')],
    'm897c': [('الأكليل', 'الإِكْلِيلِ')],
    'm142g': [('عَلَى مَعْقِلَ بْنَ يَسَارٍ', 'عَلَى مَعْقِلِ بْنِ يَسَارٍ')],
    'm2040h': [('\u064a\u064e\u0639\u0652\u0642\u064f\u0648\u0628\u064e \u0627\u0628\u0646 ',
                'يَعْقُوبَ بْنَ ')],
    'm2163b': [('\u0623\u064e\u0635\u0652\u062d\u064e\u0627\u0628\u0650 \u0627\u0644\u0646',
                '\u0623\u064e\u0635\u0652\u062d\u064e\u0627\u0628\u064e \u0627\u0644\u0646')],  # Druck: „أصحابِ“ → „أصحابَ“
}


def apply_print_fixes(colls, src3, report):
    log = {'abgeschnitten': [], 'verschmolzen': [], 'nicht_ersetzt': []}
    paths = {'muslim': os.path.join(src3, '1481_pages.jsonl'), 'bukhari': os.path.join(src3, '706_pages.jsonl')}
    units = {c: load_print_units(p, c) for c, p in paths.items() if os.path.exists(p)}
    for c in colls:
        ents = colls[c]
        pos = {e['id']: k for k, e in enumerate(ents)}
        if c not in units:
            continue
        for eid, (why, inhalt) in PRINT_APPEND.items():
            if eid not in pos:
                continue
            e = ents[pos[eid]]
            nxt = ents[pos[eid] + 1] if pos[eid] + 1 < len(ents) else None
            tail = patch_append(units[c], e, nxt)
            if not tail:
                log['nicht_ersetzt'].append({'id': eid, 'art': 'abgeschnitten'})
                continue
            e['ar'] = e['ar'].rstrip() + ' ' + tail
            e['t'] = norm(e['ar'])
            e['fix'] = 'druck-abdulbaqi' if c == 'muslim' else 'druck-bugha'
            log['abgeschnitten'].append({'id': eid, 'n': e['n'], 'befund': why, 'inhalt': inhalt, 'ergaenzt': tail})
        for eid, (why, inhalt) in PRINT_MERGE.items():
            if eid not in pos:
                continue
            e = ents[pos[eid]]
            new = patch_merge(units[c], e)
            if not new:
                log['nicht_ersetzt'].append({'id': eid, 'art': 'verschmolzen'})
                continue
            old = e['ar']
            e['ar'], e['t'] = new, norm(new)
            e['fix'] = 'druck-abdulbaqi' if c == 'muslim' else 'druck-bugha'
            d = difflib.SequenceMatcher(None, old.split(), new.split(), autojunk=False)
            ch = [' '.join(new.split()[j1:j2]) for t, i1, i2, j1, j2 in d.get_opcodes() if t != 'equal']
            log['verschmolzen'].append({'id': eid, 'n': e['n'], 'befund': why, 'inhalt': inhalt, 'neu': ch})
    for c in colls:
        for e in colls[c]:
            for old_s, new_s in MANUAL_PATCH.get(e['id'], []):
                if old_s not in e['ar']:
                    log['nicht_ersetzt'].append({'id': e['id'], 'art': 'manuell', 'alt': old_s})
                if old_s in e['ar']:
                    e['ar'] = e['ar'].replace(old_s, new_s, 1)
                    e['t'] = norm(e['ar'])
                    e['fix'] = e.get('fix') or 'manuell'
                    log.setdefault('manuell', []).append(
                        {'id': e['id'], 'n': e['n'], 'befund': 'Einzelkorrektur', 'inhalt': False, 'neu': [new_s]})
    report['korrekturen_druckausgabe'] = log


def muslim_main_for(base, ment_by_base, in_multi_m):
    lst = ment_by_base.get(str(base))
    if lst:
        e = next((e for s, e in lst if s.lower() == 'a'), None) or next((e for s, e in lst if s == ''), None) or lst[0][1]
        return e
    return in_multi_m.get(str(base))


def apply_takhrij(bent, ment, units, by_n, report_list, stat, rejected, grenz):
    """agreed aus „أخرجه مسلم … رقم: N“ der Bugha-Ausgabe: Bukhari-Haupt ↔ Muslim-Haupt (Abdul-Baqi-Nummer N)."""
    byid = {e['id']: e for e in bent}
    ment_by_base = collections.defaultdict(list)
    in_multi_m = {}
    for e in ment:
        if e['key'].startswith('0-'):
            continue
        b, suf = key_base(e['key'])
        ment_by_base[b].append((suf, e))
        for part in re.split(r',\s*', e['n']):
            m = re.fullmatch(r'(\d+)[a-zA-Z]*', part.strip())
            if m and m.group(1) not in in_multi_m:
                in_multi_m[m.group(1)] = e
    pairs = []
    mbyid = {e['id']: e for e in ment}
    for x in units:
        if not x['mus'] or not by_n.get(x['n']):
            continue
        cands = [byid[i] for i in by_n[x['n']]]
        cids = {c['id'] for c in cands}
        for N in x['mus']:
            fx = next((v for (bid, n0), v in TAKHRIJ_FIX.items() if n0 == N and bid in cids), N)
            if fx is None:
                stat['takhrij_entfernt_bekannter_fehler'] += 1
                rejected.append({'bukhari': cands[0]['n'], 'muslim_nr': N, 'grund': 'bekannter Fehler, entfernt'})
                continue
            if fx != N:
                stat['takhrij_nummer_korrigiert'] += 1
            m = mbyid[fx] if isinstance(fx, str) else muslim_main_for(fx, ment_by_base, in_multi_m)
            if m is None:
                stat['takhrij_muslim_nummer_nicht_gefunden'] += 1
                continue
            if m.get('of'):
                m = mbyid[m['of']]
            # Hauptpartner nach Inhalt wählen (meiste gemeinsame Inhaltswörter); Grenzfälle nicht verknüpfen
            ok = []
            for c in cands:
                pk, why = plausible(m, c)
                if pk and why == 'grenzfall':
                    grenz.append((m, c))
                elif pk:
                    ok.append((len(m['_cw'] & c['_cw']), -cands.index(c), c))
            b = max(ok, key=lambda t: (t[0], t[1]))[2] if ok else None
            if b is None:
                stat['takhrij_verworfen_plausibilitaet'] += 1
                rejected.append({'bukhari': cands[0]['n'], 'muslim': m['n'], 'grund': plausible(m, cands[0])[1]})
                continue
            pairs.append((m, b, N))
    for mid, bids in TAKHRIJ_EXTRA.items():
        m = mbyid[mid]
        b = next((byid[i] for i in bids if plausible(m, byid[i]) == (True, '')), None)
        if b is not None:
            pairs.append((m, b, 0))
            stat['takhrij_ergaenzt'] += 1
    for mid, bid in AGREED_MAIN.items():      # geprüfte Hauptpartner (Viertprüfung) sicher aufnehmen
        if mid in mbyid and bid in byid and not byid[bid].get('rep'):
            pairs.append((mbyid[mid], byid[bid], 0))
    seen = set()
    # sichtbare Bukhari-Partner zuerst, dann nach gemeinsamen Inhaltswörtern (Hauptpartner nach Inhalt)
    pairs.sort(key=lambda t: (bool(t[1].get('rep')), AGREED_MAIN.get(t[0]['id']) != t[1]['id'],
                              -len(t[0]['_cw'] & t[1]['_cw'])))
    for m, b, N in pairs:
        if (m['id'], b['id']) in seen:
            continue
        seen.add((m['id'], b['id']))
        if 'agreed' not in m and b.get('rep'):
            # Partner ist selbst eine (versteckte) Wiederholung: nicht auf das rep-Ziel umhängen; Muslim-Eintrag bleibt
            # sichtbar, Verknüpfung nur als agreed_see (beidseitig)
            m.setdefault('agreed_see', []).append(b['id'])
            b.setdefault('agreed_see', []).append(m['id'])
            stat['takhrij_partner_ist_wiederholung'] += 1
            continue
        if 'agreed' not in m:
            m['agreed'] = b['id']
        else:
            m.setdefault('agreed_more', []).append(b['id'])
        if 'agreed' not in b:
            b['agreed'] = m['id']
        else:
            b.setdefault('agreed_more', []).append(m['id'])
        m['agreed_src'] = b['agreed_src'] = 'takhrij'
        report_list.append((m, b))
    # Bukhari-Seite: „agreed“ nur, wenn der Muslim-Eintrag diesen Bukhari-Eintrag als Hauptpartner hat; sonst agreed_more
    for b in bent:
        lst = ([b['agreed']] if b.get('agreed') else []) + b.get('agreed_more', [])
        if not lst:
            continue
        main = next((i for i in lst if mbyid[i].get('agreed') == b['id']), None)
        b.pop('agreed', None)
        b.pop('agreed_more', None)
        if main:
            b['agreed'] = main
        rest = [i for i in lst if i != main]
        if rest:
            b['agreed_more'] = rest
    stat['takhrij_paare'] = len(seen) - stat['takhrij_partner_ist_wiederholung']
    return stat['takhrij_paare']


# ---------------------------------------------------------------- Beziehungen (Nebenketten, Wiederholungen, Muttafaq)
# ---------------------------------------------------------------- Pflicht-Plausibilitätsprüfung für Verknüpfungen
# Hartes Kriterium: gleicher Gefährte. Ein Widerspruch gilt nur als erkannt, wenn BEIDE Signale ihn zeigen: die Namen im
# englischen Kopf („Narrated X:“) haben nichts gemeinsam UND die (eindeutigen) Gefährtennamen am Isnad-Ende bzw. am
# Matn-Anfang sind verschieden. Matn-Überlappung ist nur schwaches Kriterium: keine gemeinsamen Inhaltswörter → „grenzfall“
# (bleibt verknüpft, steht im Bericht); nur die Einleitungsformel gemeinsam → verworfen.
FORMULA_WORDS = {'نحن', 'الاخرون', 'السابقون'}      # „نحن الآخرون السابقون يوم القيامة“ (Einleitung bei Hammām)
COMPANION = {
    'هريره': 'Abu Huraira', 'عائشه': 'ʿAisha', 'انس': 'Anas', 'انسا': 'Anas', 'عمر': 'ʿUmar/Ibn ʿUmar',
    'عباس': 'Ibn ʿAbbas', 'جابر': 'Jabir', 'جابرا': 'Jabir', 'الخدري': 'Abu Saʿid', 'البراء': 'al-Baraʾ',
    'ذر': 'Abu Dharr', 'حذيفه': 'Hudhaifa', 'معاذ': 'Muʿadh', 'بكره': 'Abu Bakra', 'ميمونه': 'Maimuna',
    'حفصه': 'Hafsa', 'اسماء': 'Asmaʾ', 'عطيه': 'Umm ʿAtiyya', 'عثمان': 'ʿUthman', 'عليا': 'ʿAli', 'ارقم': 'Zaid b. Arqam',
    'جحيفه': 'Abu Juhaifa', 'جرير': 'Jarir', 'اوفي': 'Ibn Abi Awfa', 'بشير': 'an-Nuʿman', 'امامه': 'Abu Umama',
    'وقاص': 'Saʿd', 'خباب': 'Khabbab', 'الدرداء': 'Abu d-Dardaʾ', 'خديج': 'Rafiʿ', 'هانئ': 'Umm Haniʾ',
    'الاشعري': 'Abu Musa', 'موسي': 'Abu Musa', 'مسعود': 'Ibn Masʿud', 'سهل': 'Sahl', 'كعب': 'Kaʿb', 'حاتم': 'ʿAdi',
    'ايوب': 'Abu Ayyub', 'عوف': 'ʿAbd ar-Rahman b. ʿAuf', 'سلمان': 'Salman', 'بلال': 'Bilal', 'زينب': 'Zainab',
    'المسور': 'al-Miswar', 'مخرمه': 'al-Miswar', 'سمره': 'Samura', 'حصين': 'ʿImran', 'عمران': 'ʿImran',
    'الزبير': 'az-Zubair', 'عقبه': 'ʿUqba', 'صفيه': 'Safiyya', 'سوده': 'Sauda', 'رافع': 'Abu Rafiʿ',
    'الاكوع': 'Salama b. al-Akwaʿ', 'المغيره': 'al-Mughira', 'طلحه': 'Talha', 'حكيم': 'Hakim', 'حزام': 'Hakim',
    'عمرو': 'ʿAbdullah b. ʿAmr', 'رومان': 'Umm Ruman', 'عباده': 'ʿUbada'}
# Namen, die meist Überlieferer (nicht Gefährten) bezeichnen, wenn „بن“ + anderer Vatername folgt
_TRANSMITTER_FIRST = {'عثمان', 'سهل', 'جرير', 'بلال', 'عمر', 'عمرو', 'كعب', 'ايوب', 'طلحه', 'رافع', 'حكيم', 'عوف',
                      'سلمان', 'المغيره', 'عقبه', 'زينب', 'حاتم'}
_COMPANION_FATHER = {'الخطاب', 'عفان', 'سعد', 'عبد', 'مالك', 'عباده', 'عامر', 'شعبه', 'حزام', 'حنيف', 'العاص', 'عوف',
                     'الحارث'}
EN_STOP = {'bin', 'ibn', 'abu', 'abi', 'al', 'the', 'and', 'of', 'narrated', 'that', 'from', 'his', 'her', 'father',
           'reported', 'it', 'is', 'on', 'authority', 'was', 'bint', 'mother', 'faithful', 'believers', 'wife', 'prophet',
           'ra', 'ummul', 'as', 'heard', 'by', 'a', 'man', 'to', 'with', 'who', 'umm', 'son', 'has', 'been', 'this',
           'tradition', 'hadith', 'narrates', 'transmitted', 'messenger', 'allah', 'allahs', 'apostle', 'when', 'while',
           'used', 'were', 'went', 'came', 'asked', 'told', 'peace', 'upon', 'him', 'pbuh', 'saying', 'once', 'there',
           'one', 'day', 'have', 'had', 'they', 'them', 'for', 'not', 'which', 'what', 'will', 'you', 'your', 'are',
           'but', 'then', 'should', 'would', 'any', 'all', 'some', 'people', 'person', 'during', 'time', 'about', 'be'}


def _companions(e):
    w = e['t'].split()
    k = len(w) - len(e['_mw'])
    out = set()
    for i in range(max(0, k - 12), min(len(w), k + 25)):
        x = w[i]
        x2 = x[1:] if x.startswith('و') and x[1:] in COMPANION else x
        if x2 not in COMPANION:
            continue
        prev = w[i - 1] if i else ''
        nxt = w[i + 1] if i + 1 < len(w) else ''
        if x2 == 'موسي' and prev not in ('ابي', 'ابا', 'ابو'):
            continue
        if (x2 in _TRANSMITTER_FIRST and nxt == 'بن' and i + 2 < len(w) and w[i + 2] not in _COMPANION_FATHER
                and not (x2 == 'عمر' and prev in ('بن', 'ابن'))):
            continue
        out.add(COMPANION[x2])
    return out


def _primary_companion(e):
    """Erster eindeutiger Gefährtenname am Isnad-Ende bzw. Matn-Anfang (Erzähler, z. B. Umm Rūmān)."""
    w = e['t'].split()
    k = len(w) - len(e['_mw'])
    for i in range(max(0, k - 6), min(len(w), k + 8)):
        x = w[i]
        x2 = x[1:] if x.startswith('و') and x[1:] in COMPANION else x
        if x2 not in COMPANION:
            continue
        prev = w[i - 1] if i else ''
        nxt = w[i + 1] if i + 1 < len(w) else ''
        if x2 == 'موسي' and prev not in ('ابي', 'ابا', 'ابو'):
            continue
        if (x2 in _TRANSMITTER_FIRST and nxt == 'بن' and i + 2 < len(w) and w[i + 2] not in _COMPANION_FATHER
                and not (x2 == 'عمر' and prev in ('بن', 'ابن'))):
            continue
        return COMPANION[x2]
    return None


EN_HEAD_NAMES = {'huraira': 'Abu Huraira', 'hurairah': 'Abu Huraira', "a'isha": 'ʿAisha', 'aisha': 'ʿAisha',
                 'anas': 'Anas', "ibn 'umar": 'ʿUmar/Ibn ʿUmar', 'ibn umar': 'ʿUmar/Ibn ʿUmar',
                 "abdullah b. 'umar": 'ʿUmar/Ibn ʿUmar', "ibn 'abbas": 'Ibn ʿAbbas', 'ibn abbas': 'Ibn ʿAbbas',
                 'jabir': 'Jabir', "abu sa'id": 'Abu Saʿid', 'abu musa': 'Abu Musa', "ibn mas'ud": 'Ibn Masʿud',
                 'abdullah b. mas': 'Ibn Masʿud', 'abu dharr': 'Abu Dharr', 'hudhaifa': 'Hudhaifa',
                 'umm salama': 'Umm Salama', 'maimuna': 'Maimuna', 'al-bara': 'al-Baraʾ', 'sahl b. sa': 'Sahl',
                 'abu qatada': 'Abu Qatada', "abdullah b. 'amr": 'ʿAbdullah b. ʿAmr', 'zaid b. khalid': 'Zaid b. Khalid',
                 'abu ayyub': 'Abu Ayyub', "mu'adh": 'Muʿadh', 'abu bakra': 'Abu Bakra', 'samura': 'Samura',
                 "nu'man": 'an-Nuʿman', 'abu talha': 'Abu Talha', 'usama': 'Usama', 'asid': 'Hudhaifa b. Asid',
                 'um ruman': 'Umm Ruman', 'umm ruman': 'Umm Ruman', "'ubada": 'ʿUbada', 'ubada': 'ʿUbada'}


def _en_head(e):
    """Gefährtennamen in den ersten 160 Zeichen des Englischen (Kopf)."""
    t = (e.get('en') or '')[:160].lower().replace('`', "'").replace('’', "'")
    return {v for k, v in EN_HEAD_NAMES.items() if k in t}


def _en_names(e):
    en = e.get('en') or ''
    m = (re.match(r"\s*(?:And narrated|Narrated|Narrates)\s+([^:]{1,90}):", en)
         or re.match(r"\s*([^:]{1,90}?)\s+(?:reported|narrated)", en))
    head = (m.group(1) + ' ' if m else '') + ' '.join(en.split()[:25])   # Kopf + Anfang (Rahmenerzählung)
    toks = {re.sub(r'[^a-z]', '', t.lower()) for t in re.split(r'[\s\-]+', head.replace('`', '').replace("'", ''))}
    fix = {'hurayra': 'huraira', 'hurayrah': 'huraira', 'aishah': 'aisha'}
    return {fix.get(t, t) for t in toks if len(t) > 2 and t not in EN_STOP}


def content_info(colls):
    df = collections.Counter()
    allents = [e for c in colls for e in colls[c]]
    for e in allents:
        df.update(set(e['_mw']))
    stop = {w for w, k in df.items() if k > 0.03 * len(allents)}
    for e in allents:
        e['_cw'] = {w for w in e['_mw'] if w not in stop and w not in FORMULA_WORDS and len(w) > 2}
        e['_formula'] = bool(FORMULA_WORDS & set(e['_mw'][:12]))
        e['_cs'] = _companions(e)
        e['_en'] = _en_names(e)
        e['_cp'] = _primary_companion(e)
        e['_eh'] = _en_head(e)


# Befunde der Zweitprüfung (hadith_review2.md): falsche bzw. fragliche Verknüpfungen (anderer Gefährte/anderer Inhalt)
_KB_REP = ('b1059-b1044 b1137-b462 b1161-b380 b1214-b684 b1365-b1269 b1483-b397 b1514-b484 b2128-b1889 b2402-b2127 '
           'b2585-b2115 b2778-b2737 b2939-b46 b2998-b1481 b3256-b1897 b3342-b3206 b3794-b2371 b5073-b4615 b5140-b2458 '
           'b5147-b2310 b5160-b3631 b5268-b2217 b5463-b673 b6158-b279 b6272-b3612 b6351-b5467 b6412-b780 b6820-b526 '
           'b7131-b3338 b7308-b125 b7486-b53 b755-b378 b4125-b2910 b876-b238 b2956-b238 b6626-b238 b6887-b238 '
           'b622-b617 b1180-b618 b1191-b589 b2345-b2327 b2505-b1557 b2733-b1694 b2984-b1784 b4182-b1694 b4226-b3155 '
           'b4524-b3389 b7412-b4812 b6833-b2314 b3388-b2593')
_KB_AGREED = ('m373-b304 m1791-b4068 m673a-b117 m766-b2801 m2657a-b6243 m2658a-b1358 m2769a-b1375 m694a-b1081 '
              'm1254-b1022 m1691a-b5270 m912-b1044 m453-b378 m1559a-b2127 m2680a-b5467 m1402a-b4615 m1397a-b1188 '
              'm79a-b304 m558-b671 m563-b856 m1957a-b5514 m2514a-b3514 '
              # Drittprüfung (hadith_review3.md)
              'm47a-b3331 m586a-b1044 m1231-b1558 m1232a-b1558 m1257a-b1532 m1211a-b328 m1947-b5569 m2069a-b5828')
_KB_REP += (' b6018-b3331 b6136-b3331 b6138-b3331 b6475-b3331 b1432-b481 b4143-b2593 b4691-b2593 b4751-b2593'
            ' b6987-b6983 b6366-b1044'
            # Viertprüfung (hadith_review4.md)
            ' b38-b35 b4353-b1558 b2924-b2788 m793a-b5048 b7071-b6874')
KNOWN_BAD = {tuple(x.split('-')) for x in (_KB_REP + ' ' + _KB_AGREED).split()}
# Muslim-Nebenketten mit Nummernverschiebung bei sunnah.com: nicht unter das Haupt der Grundnummer
OF_REJECT = {'m715k', 'm715l', 'm1254b', 'm2658b', 'm2658c', 'm2658d', 'm2658e', 'm2658f', 'm2658g',
             # Drittprüfung: Nummernverschiebung / anderer Gefährte
             'm1691c', 'm1691d', 'm1691e', 'm1691f', 'm2558b', 'm2625b', 'm2625c', 'm1252c', 'm1255b',
             'm21c', 'm1092b', 'm1092d', 'm2061b', 'm2062b', 'm2286d', 'm1596b', 'm1596c', 'm2645c', 'm347b',
             'm2468b', 'm927f', 'm927g', 'm1109b', 'm1109c', 'm1109d', 'm1109e', 'm380b', 'm688b', 'm2653b', 'm14b',
             # Viertprüfung: Nummernverschiebung
             'm1977c', 'm1977d', 'm1977e', 'm1977f', 'm1977g', 'm1977h', 'm1977i', 'm793d'}
# Haupt einer Grundnummer abweichend von „a“: 189a enthält nur Ketten, der Hadith steht in 189b
OF_MAIN = {'189': 'm189b'}
# feste Neugruppierung abgelehnter Nebenketten (Eintrag -> neues Haupt)
OF_FORCE = {**{f'm1977{c}': 'm1977c' for c in 'defghi'},          # Umm Salama, Opfernder in den zehn Tagen
            **{f'm2658{c}': 'm2658b' for c in 'cdefg'},           # Fiṭra
            'm1691e': 'm1691d', 'm1691f': 'm1691d'}               # Jābir, Steinigung Māʿiz
OF_NO_REGROUP = {'m715k', 'm715l', 'm1254b', 'm2558b', 'm1252c', 'm1255b', 'm793d'}


def companion_differs(a, b):
    """Erzähler am Isnad-Ende/Matn-Anfang verschieden (arabisch) UND englische Kopfnamen ohne Überschneidung."""
    if a['_eh'] and b['_eh']:
        if a['_eh'] & b['_eh']:
            return False
        if a['_cp'] and b['_cp']:
            return a['_cp'] != b['_cp']
        return not (a['_cs'] & b['_cs']) if (a['_cs'] and b['_cs']) else False
    return bool(a['_cp'] and b['_cp'] and a['_cp'] != b['_cp'] and not (a['_en'] & b['_en']))


def plausible(a, b):
    """(ok, grund). grund 'grenzfall' bei ok=True: gleicher/unklarer Gefährte, aber keine gemeinsamen Inhaltswörter."""
    if (a['id'], b['id']) in KNOWN_BAD or (b['id'], a['id']) in KNOWN_BAD:
        return False, 'pruefbericht'
    if not (a['_en'] & b['_en']) and a['_cs'] and b['_cs'] and not (a['_cs'] & b['_cs']):
        return False, 'anderer_gefaehrte'
    if companion_differs(a, b):
        return False, 'anderer_gefaehrte_erzaehler'
    common = len(a['_cw'] & b['_cw'])
    if common == 0 and (a['_formula'] or b['_formula']):
        return False, 'nur_einleitungsformel'
    if common == 0 and min(len(a['_cw']), len(b['_cw'])) >= 5:
        return True, 'grenzfall'
    return True, ''


def key_base(key):
    m = re.match(r'^(\d+(?:/\d+)?)([A-Za-z]*)', key)
    return (m.group(1), m.group(2)) if m else (key, '')


def mark_side_chains(entries, report_list, rejected):
    """Gleiche Abdul-Baqi- bzw. Bukhari-Grundnummer mit Unterzählung (b, c …) → "of" = Haupt (erste Unterzählung)."""
    groups = collections.OrderedDict()
    for e in entries:
        if e['key'].startswith(('0-', 'x')):     # Muqaddima / nur Hauptquelle: keine Grundnummer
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

    def side_ok(e, m):
        # Nebenkette muss zum Haupt passen: keine Nummernverschiebung (715k/l, 1254b, 2658b–g …) und gleicher Gefährte
        # (gleicher Inhalt von einem anderen Gefährten = eigener Hadith, nur „see“)
        if e['id'] in OF_REJECT:
            return False, 'Prüfbericht (Nummernverschiebung/anderer Gefährte)'
        # Gefährte nur über die Namen im englischen Kopf (Nebenketten bestehen oft nur aus einer Kette)
        if e['_eh'] and m['_eh'] and not (e['_eh'] & m['_eh']):
            return False, 'anderer Gefährte'
        return True, ''
    for b, lst in groups.items():
        if len(lst) < 2:
            continue
        main = next((e for s, e in lst if s.lower() == 'a'), None) or next((e for s, e in lst if s == ''), None) or lst[0][1]
        if OF_MAIN.get(b):
            main = next((e for s, e in lst if e['id'] == OF_MAIN[b]), main)
        failed = []
        for s, e in lst:
            if e is main:
                continue
            ok, why = side_ok(e, main)
            if not ok:
                failed.append(e)
                rejected.append({'eintrag': e['n'], 'haupt': main['n'], 'grund': why})
                e.setdefault('see', [])
                if main['id'] not in e['see']:
                    e['see'].append(main['id'])
                continue
            e['of'] = main['id']
            main.setdefault('alt', []).append(e['n'])
            n += 1
            report_list.append((e, main))
        # abgelehnte untereinander neu gruppieren: unter dem ersten mit gleichem Gefährten und gemeinsamem Inhalt
        mains2 = []
        for e in failed:
            m2 = None
            if e['id'] not in OF_NO_REGROUP:
                m2 = next((x for x in mains2 if len(e['_cw'] & x['_cw']) >= 2 and e['_eh'] & x['_eh']), None)
            if m2 is None:
                mains2.append(e)
                continue
            e['of'] = m2['id']
            e['see'] = [i for i in e.get('see', []) if i != m2['id']] or None
            if not e['see']:
                e.pop('see')
            m2.setdefault('alt', []).append(e['n'])
            n += 1
            report_list.append((e, m2))
    # feste Neugruppierung
    byid = {e['id']: e for e in entries}
    for eid, tid in OF_FORCE.items():
        e, t = byid.get(eid), byid.get(tid)
        if not e or not t:
            continue
        if e.get('of') == tid:
            e.pop('see', None)
            continue
        if e.get('of'):
            old_m = byid[e['of']]
            old_m['alt'] = [x for x in old_m.get('alt', []) if x != e['n']]
            if not old_m['alt']:
                old_m.pop('alt')
        else:
            n += 1
        e['of'] = tid
        e.pop('see', None)
        t.setdefault('alt', []).append(e['n'])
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
        if e.get('of') or e.get('rep') or len(e['_mw']) < MIN_MATN:
            continue
        if e.get('_bugha'):      # durch die Atraf erfasst: nicht per Textvergleich zusammenfassen
            for s in e['_sh']:
                mains_inv[s].append(k)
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
            e['rep_src'] = 'text'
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


# Formeln, die bei der Ähnlichkeit nicht zählen („مَن … إيمانًا واحتسابًا غُفر له ما تقدَّم من ذنبه“, Segensformeln)
PROMO_FORMULA = {'ايمانا', 'واحتسابا', 'غفر', 'له', 'ما', 'تقدم', 'من', 'ذنبه', 'صلي', 'الله', 'عليه', 'وسلم',
                 'قال', 'رسول', 'النبي', 'نحن', 'الاخرون', 'السابقون'}


def promote_see(entries, extra_pairs, report_list, stat):
    """Echte Doppelungen, die nur als „see“ verknüpft sind (oder per „وانظر“ bei al-Bugha): rep setzen, wenn gleicher
    Gefährte, gemeinsame Inhaltswörter und Matn-Ähnlichkeit auf Wortebene ≥ 0,6."""
    byid = {e['id']: e for e in entries}
    pos = {e['id']: k for k, e in enumerate(entries)}
    pairs = set()
    for e in entries:
        for t in e.get('see', []) or []:
            if t in byid:
                pairs.add(tuple(sorted((e['id'], t), key=lambda i: pos[i])))
    for a, b in extra_pairs:
        if a in byid and b in byid and a != b:
            pairs.add(tuple(sorted((a, b), key=lambda i: pos[i])))
    cand = collections.defaultdict(list)
    for a, b in pairs:
        m, e = byid[a], byid[b]          # m früher, e später
        if e.get('rep') or e.get('of') or e.get('reps') or m.get('rep') or m.get('of'):
            continue
        if len(e['_mw']) < 5 or len(m['_mw']) < 5:
            continue
        ok, why = plausible(e, m)
        if not ok or why:
            continue
        sim = difflib.SequenceMatcher(None, [w for w in e['_mw'] if w not in PROMO_FORMULA],
                                      [w for w in m['_mw'] if w not in PROMO_FORMULA], autojunk=False).ratio()
        if sim >= 0.6:
            cand[e['id']].append((sim, m['id']))
    n = 0
    for eid in sorted(cand, key=lambda i: pos[i]):
        e = byid[eid]
        if e.get('reps'):
            continue
        sim, mid = max(cand[eid])
        m = byid[mid]
        if m.get('rep'):
            continue
        e['rep'], e['rep_src'] = m['id'], 'text'
        m.setdefault('reps', []).append(e['n'])
        if e.get('see'):
            e['see'] = [i for i in e['see'] if i != mid]
            if not e['see']:
                e.pop('see')
        if m.get('see'):
            m['see'] = [i for i in m['see'] if i != eid]
            if not m['see']:
                m.pop('see')
        report_list.append((e, m, sim))
        n += 1
    stat['see_zu_rep'] = n
    return n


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


DE_ISN = {'حدثنا', 'حدثني', 'اخبرنا', 'اخبرني', 'انبانا', 'عن', 'ح', 'حدثناه', 'حدثنيه', 'اخبرناه'}
DE_TAILSTOP = {'تابعه', 'وتابعه', 'حدثنا', 'وحدثنا', 'حدثني', 'وحدثني', 'حدثناه', 'وحدثناه', 'حدثنيه', 'وحدثنيه', 'ح',
               'رواه', 'ورواه', 'اخبرنا', 'واخبرنا', 'وقال', 'قال', 'وعن', 'وزاد', 'زاد', 'وفي', 'غير', 'بمثل', 'بهذا',
               'نحوه', 'مثله'}
DE_FORMULA = BRIDGE | {'رضي', 'الله', 'عنه', 'عنها', 'عنهما', 'صلي', 'عليه', 'وسلم', 'يقول', 'قال', 'قالت'}


def de_partial(hw, mw, fw):
    """hw: Hadith (Wörter), mw: HadeethEnc-Matn («…»), fw: HadeethEnc-Text komplett (mit Einleitung).
    Bereich = vom Ende der Kette (letztes Kettenwort vor dem ersten Matn-Treffer) bis zum letzten Treffer bzw. bis zur
    nächsten Ketten-/Anmerkungsformel. Gezählt werden Wörter dieses Bereichs, die HadeethEnc nicht wiedergibt
    (ohne Gefährtenname, Segensformeln und Namen, die schon in der Kette stehen)."""
    sm = difflib.SequenceMatcher(None, hw, mw, autojunk=False)
    bl = [b for b in sm.get_matching_blocks() if b.size >= 3] or [b for b in sm.get_matching_blocks() if b.size >= 1]
    if not bl:
        return True, -1
    p0 = bl[0].a
    last = -1
    for i in range(p0):
        w = hw[i]
        if w in DE_ISN or (w.startswith('و') and w[1:] in DE_ISN):
            last = i
    start = last + 1
    cov = [False] * len(hw)
    for b in difflib.SequenceMatcher(None, hw, fw, autojunk=False).get_matching_blocks():
        if b.size >= 2:
            for k in range(b.a, b.a + b.size):
                cov[k] = True
    end = max([k for k in range(len(hw)) if cov[k]], default=start) + 1
    while end < len(hw) and hw[end] not in DE_TAILSTOP:
        end += 1
    isn = set(hw[:start]) | {'رده', 'يبلغ', 'به', 'حديث', 'وفي', 'روايه', 'روايته'}
    unc = [hw[k] for k in range(start + 5, end) if not cov[k] and hw[k] not in DE_FORMULA and hw[k] not in isn]
    return len(unc) > max(6, 0.12 * (end - start)), len(unc)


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
        e['de'] = BIDI.sub('', (h.get('hadeeth') or '')).strip()
        e['de_src'] = 'HadeethEnc'
        e['de_id'] = int(hid)
        # Gibt HadeethEnc nur einen Teil des Eintrags wieder? (Erzähltext/Matn außerhalb der Kette, der fehlt)
        part, unc = de_partial(e['t'].split(), mw, norm(h.get('hadeeth_ar') or '').split())
        if part:
            e['de_part'] = True
            st['zugeordnet_teilfassung'] += 1
        log.append({'he_id': hid, 'zugeordnet': e['id'], 'n': e['n'], 'abdeckung': round(cov, 3),
                    'teilfassung': part, 'nicht_abgedeckt': unc, 'quelle_he': h.get('attribution')})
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
    12: 'Das Furchtgebet (Salat al-Khauf)', 13: 'Die beiden Feste (Eid)', 14: 'Das Witr-Gebet',
    15: 'Das Gebet um Regen (Istisqa)', 16: 'Die Sonnen- und Mondfinsternis', 17: 'Die Niederwerfung bei der Koranrezitation',
    18: 'Das Verkürzen des Gebets', 19: 'Das Nachtgebet (Tahajjud)',
    20: 'Der Vorzug des Gebets in den Moscheen von Mekka und Medina', 21: 'Handlungen während des Gebets',
    22: 'Das Vergessen im Gebet (Sahw)', 23: 'Die Begräbnisse', 24: 'Die Zakat', 25: 'Die Pilgerfahrt (Hajj)',
    26: 'Die Umra', 27: 'Der an der Pilgerfahrt Gehinderte', 28: 'Die Sühne für das Jagen im Weihezustand',
    29: 'Die Vorzüge Medinas', 30: 'Das Fasten', 31: 'Das Tarawih-Gebet', 32: 'Der Vorzug der Nacht der Bestimmung',
    33: 'Der Rückzug in die Moschee (I’tikaf)', 34: 'Die Kaufgeschäfte', 35: 'Der Vorauszahlungskauf (Salam)',
    36: 'Das Vorkaufsrecht (Schuf’a)', 37: 'Miete und Lohnarbeit', 38: 'Die Schuldübertragung (Hawala)',
    39: 'Die Bürgschaft (Kafala)', 40: 'Die Bevollmächtigung (Wakala)', 41: 'Die Feldpacht (Muzara’a)',
    42: 'Die Bewässerung und Wasserrechte (Musaqat)', 43: 'Darlehen, Schuldentilgung, Vermögenssperre und Zahlungsunfähigkeit',
    44: 'Die Rechtsstreitigkeiten', 45: 'Die Fundsachen (Luqata)', 46: 'Das Unrecht', 47: 'Die Teilhaberschaft',
    48: 'Das Pfand', 49: 'Die Freilassung von Sklaven', 50: 'Der Freikaufvertrag (Mukataba)',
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
    88: 'Die Aufforderung der Abtrünnigen und Widerspenstigen zur Reue und der Kampf gegen sie', 89: 'Der Zwang', 90: 'Die Rechtskniffe (Hiyal)',
    91: 'Die Traumdeutung', 92: 'Die Prüfungen und Wirren (Fitan)', 93: 'Herrschaft und Rechtsprechung (Ahkam)',
    94: 'Die Wünsche', 95: 'Die Einzelüberlieferungen', 96: 'Das Festhalten an Koran und Sunna',
    97: 'Die Einheit Allahs (Tauhid)',
}
DE_MUSLIM = {
    0: 'Die Einleitung (Muqaddima)', 1: 'Der Glaube', 2: 'Die Reinheit', 3: 'Die Menstruation', 4: 'Das Gebet',
    5: 'Die Moscheen und Gebetsstätten', 6: 'Das Gebet der Reisenden und seine Verkürzung', 7: 'Das Freitagsgebet',
    8: 'Das Gebet der beiden Feste', 9: 'Das Gebet um Regen', 10: 'Die Sonnen- und Mondfinsternis',
    11: 'Die Begräbnisse', 12: 'Die Zakat', 13: 'Das Fasten', 14: 'Der Rückzug in die Moschee (I’tikaf)',
    15: 'Die Pilgerfahrt (Hajj)', 16: 'Die Ehe', 17: 'Das Stillen (Milchverwandtschaft)', 18: 'Die Scheidung',
    19: 'Der Verfluchungseid (Li’an)', 20: 'Die Freilassung von Sklaven', 21: 'Die Kaufgeschäfte',
    22: 'Die Bewässerungspacht (Musaqat)', 23: 'Das Erbrecht', 24: 'Die Schenkungen', 25: 'Das Testament',
    26: 'Das Gelübde', 27: 'Die Eide', 28: 'Qasama-Eid, Wegelagerer, Wiedervergeltung und Blutgeld',
    29: 'Die festgesetzten Strafen (Hudud)', 30: 'Die Gerichtsurteile', 31: 'Die Fundsachen',
    32: 'Der Dschihad und die Feldzüge', 33: 'Die Herrschaft (Imara)',
    34: 'Jagd, Schlachten und erlaubte Tiere', 35: 'Die Opfertiere', 36: 'Die Getränke',
    37: 'Kleidung und Schmuck', 38: 'Die Umgangsformen', 39: 'Der Friedensgruß (Salam)',
    40: 'Die Wortwahl und weiteres gutes Benehmen', 41: 'Die Dichtung', 42: 'Die Träume', 43: 'Die Vorzüge (des Propheten ﷺ und anderer Propheten)',
    44: 'Die Vorzüge der Gefährten', 45: 'Güte, Verwandtschaftspflege und gutes Benehmen', 46: 'Die Vorherbestimmung (Qadar)',
    47: 'Das Wissen', 48: 'Gedenken, Bittgebet, Reue und Bitte um Vergebung', 49: 'Das Erweichen der Herzen (Riqaq)',
    50: 'Die Reue', 51: 'Die Eigenschaften der Heuchler und die Bestimmungen über sie', 52: 'Die Beschreibung des Jüngsten Tages, des Paradieses und der Hölle',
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


BIDI = re.compile('[\u200e\u200f\u202a-\u202e\u2066-\u2069]')
EN_TITLE_FIX = {
    ('muslim', 28): 'The Book of Oaths, Muharibin, Qasas (Retaliation), and Diyat (Blood Money)',
    ('muslim', 32): 'The Book of Jihad and Expeditions',
    ('muslim', 55): 'The Book of Zuhd and Softening of Hearts',
}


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
                    chapters.append({'c': cnum, 'en': BIDI.sub('', bab[1]).strip(), 'ar': BIDI.sub('', bab[0]).strip()})
                    ckey = bab
                h['c'] = cnum
            h['ar'] = e['ar']
            h['en'] = e['en']
            h['de'] = e.get('de', '')
            h['de_src'] = e.get('de_src', '')
            if e.get('de_id'):
                h['de_id'] = e['de_id']
            for k in ('de_part', 'fix', 'en_fix', 'en_src', 'en_note', 'n_note', 'of', 'of_b', 'alt', 'rep', 'rep_b',
                      'rep_n', 'rep_src', 'reps', 'see', 'agreed', 'agreed_b', 'agreed_n', 'agreed_src', 'agreed_more',
                      'agreed_see',
                      'src'):
                if e.get(k):
                    h[k] = e[k]
            hs.append(h)
        nch_all += len(chapters)
        en_t, ar_t = titles.get(b, ('', ''))
        en_t = EN_TITLE_FIX.get((coll, b), en_t)
        en_t, ar_t = BIDI.sub('', en_t).strip(), BIDI.sub('', ar_t).strip()
        # Bereich: kleinste bis größte Grundnummer des Buchs, ohne Rückverweise in andere Bücher (of_b ≠ b);
        # angezeigt mit der zitierten Nummer des ersten Eintrags mit der kleinsten bzw. letzten mit der größten Nummer
        own = [e for e in lst if not (e.get('of_b') is not None and e['of_b'] != b)] or lst
        lo = min(own, key=lambda e: first_num(e['n']))
        hi = max(reversed(own), key=lambda e: last_num(e['n']))
        rng = lo['n'] if lo is hi else f"{lo['n']}–{hi['n']}"
        data = {'b': b, 'chapters': chapters, 'h': hs}
        path = os.path.join(outdir, coll, f'{b}.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
        sizes[b] = os.path.getsize(path)
        ib = {'b': b, 'en': en_t, 'ar': ar_t, 'de': de_t.get(b, ''), 'count': len(hs), 'chapters': len(chapters),
              'range': rng}
        ib['first'], ib['last'] = first_num(lo['n']), last_num(hi['n'])
        ib['unique'] = sum(1 for e in lst if not e.get('of') and not e.get('rep'))
        idx_books.append(ib)
    return idx_books, sizes, nch_all


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src1'); ap.add_argument('--src2'); ap.add_argument('--he'); ap.add_argument('--out')
    ap.add_argument('--report'); ap.add_argument('--fetch-he', metavar='DIR')
    ap.add_argument('--src3', help='Ordner mit 706_pages.jsonl (Sahih al-Bukhari, Ausgabe al-Bugha, Shamela)')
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
        'deutsch': 'HadeethEnc API v1 (language=de)',
        'atraf_takhrij': 'Sahih al-Bukhari, Ausgabe M. D. al-Bugha (Dar Ibn Kathir 1993), Shamela-Fassung '
                         '(HF AuthenticIlm/Shamela4_Full_DB, Buch 706)',
        'muqaddima': 'AhmedBaset/hadith-json (sunnah.com-Scrape), geprüft gegen M-AI-C'},
        'hinweise': {
        'muslim_1824': 'Die Nummer 1824 ist bei Abdul-Baqi nicht vergeben: an dieser Stelle (Buch 33) stehen nur '
                       'Wiederholungen früherer Hadithe, die ihre alten Nummern (1652, 1733) behalten. So auch in '
                       'Hauptquelle und sunnah.com-Fassung.',
        'muslim_2483': 'sunnah.com führt 2483 als „2383“ (Tippfehler); korrigiert, siehe n_note.',
        'bukhari_896': 'Der Satz „حق على كل مسلم أن يغتسل …“ steht im Eintrag „896, 897“ doppelt (nach einem '
                       'Tabulator). Die sunnah.com-Fassung hat ihn ebenfalls doppelt; 896 und 897 sind dort '
                       'zusammengefasst. Unverändert gelassen.',
        'fix_druckausgabe': 'Abgebrochene/verderbte Texte, die in allen sunnah.com-Kopien gleich sind, kommen aus der '
                            'Druckausgabe (fix: druck-abdulbaqi / druck-bugha), siehe korrekturen_druckausgabe.',
        'muqaddima_englisch': 'Bei Muqaddima 36, 76, 81, 84, 92 ist das Englisch in der Quelle unvollständig; leer '
                              'gelassen, en_note gesetzt.'}}
    maic = load_maic(os.path.join(a.src2, 'allhadith_bm.json'))
    colls, rowsd, metas = {}, {}, {}
    for coll in ('bukhari', 'muslim'):
        ents, rows = build_collection(coll, a.src1, a.src2, maic, report)
        colls[coll], rowsd[coll] = ents, rows
    if a.src3:
        apply_print_fixes(colls, a.src3, report)
    # Beziehungen
    samples = {'of': [], 'rep': [], 'rep_text': [], 'agreed': []}
    for coll in ('bukhari', 'muslim'):
        matn_info(colls[coll])
    # Steuerzeichen (U+200E/U+200F u. a.) aus allen Textfeldern entfernen
    for c in colls:
        for e in colls[c]:
            for k in ('ar', 'en', 'n'):
                e[k] = BIDI.sub('', e[k])
    content_info(colls)
    rej = report.setdefault('verworfen_plausibilitaet', {'of': [], 'rep': [], 'agreed': []})
    grenz = []
    n_of = {c: mark_side_chains(colls[c], samples['of'], rej['of']) for c in colls}
    bst = collections.Counter()
    n_atraf = n_agr = 0
    if a.src3:
        units = load_bugha(os.path.join(a.src3, '706_pages.jsonl'))
        emap, by_n = map_bugha(colls['bukhari'], units)
        bst['bugha_einheiten'] = len(units)
        bst['bukhari_eintraege_zugeordnet'] = len(emap)
        report['bugha_nicht_zugeordnet'] = [e['n'] for e in colls['bukhari'] if e['id'] not in emap]
        n_atraf = apply_atraf(colls['bukhari'], units, by_n, samples['rep'], bst, rej['rep'], grenz)
    n_rep, n_see = mark_repeats(colls['bukhari'], samples['rep_text'])
    extra = []
    if a.src3:
        for x in units:
            if x['see'] and by_n.get(x['n']):
                for mm in x['see']:
                    if by_n.get(mm):
                        extra.append((by_n[x['n']][0], by_n[mm][0]))
    n_promo = promote_see(colls['bukhari'], extra, samples['rep_text'], bst)
    if a.src3:
        n_agr = apply_takhrij(colls['bukhari'], colls['muslim'], units, by_n, samples['agreed'], bst, rej['agreed'], grenz)
    report['atraf_takhrij'] = dict(bst)
    report['grenzfall'] = [{'eintrag': a['id'], 'n': a['n'], 'ziel': b['id'], 'ziel_n': b['n'],
                            'gefaehrte': sorted(a['_cs'] | b['_cs']),
                            'ausschnitt_eintrag': ' '.join(a['_mw'][:20]), 'ausschnitt_ziel': ' '.join(b['_mw'][:20]),
                            'en_eintrag': (a['en'] or '')[:120], 'en_ziel': (b['en'] or '')[:120]}
                           for a, b in grenz if (a.get('rep') == b['id'] or a.get('agreed') == b['id']
                                                 or b.get('agreed') == a['id'])]
    # Hinweise zum Englischen (falscher Überlieferer)
    notes = []
    for c in colls:
        for e in colls[c]:
            t = EN_NOTES.get(c, {}).get(e['n'])
            if t:
                e['en_note'] = t
                notes.append({'sammlung': c, 'n': e['n'], 'hinweis': t})
    report['englisch_hinweise_ueberlieferer'] = notes
    # Verweise in andere Bücher auflösbar machen
    byid = {e['id']: e for c in colls for e in colls[c]}
    for c in colls:
        for e in colls[c]:
            if e.get('of'):
                e['of_b'] = byid[e['of']]['book']
            if e.get('rep'):
                e['rep_b'], e['rep_n'] = byid[e['rep']]['book'], byid[e['rep']]['n']
            if e.get('agreed'):
                e['agreed_b'], e['agreed_n'] = byid[e['agreed']]['book'], byid[e['agreed']]['n']
    # Deutsch
    n_de = 0
    if a.he and os.path.exists(a.he):
        n_de = assign_german(load_json(a.he), colls, report)
    # Build-Checks
    errs = []
    for c in colls:
        for e in colls[c]:
            for k in ('id', 'n', 'ar'):
                if not (e.get(k) or '').strip():
                    errs.append(f'{c} {e.get("n")}: Feld {k} leer')
            if not e['en'].strip() and (c, e['n']) not in EN_EMPTY_OK:
                errs.append(f'{c} {e["n"]}: Englisch leer')
            for k in ('ar', 'en', 'de', 'n', 'en_note', 'n_note'):
                if '\ufffd' in (e.get(k) or ''):
                    errs.append(f'{c} {e["n"]}: U+FFFD in {k}')
                if BIDI.search(e.get(k) or ''):
                    errs.append(f'{c} {e["n"]}: Richtungssteuerzeichen in {k}')
    for c in rowsd:
        for r in rowsd[c]:
            if '\ufffd' in r['book_en'] + r['book_ar'] + r['bab_ar'] + r['bab_en']:
                errs.append(f'{c}: U+FFFD in Titel')
    if errs:
        sys.exit('Build-Check fehlgeschlagen:\n' + '\n'.join(errs[:50]))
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
    for c in ('bukhari', 'muslim'):
        for bk in index[c]['books']:
            for k in ('en', 'ar', 'de'):
                if not bk[k] or BIDI.search(bk[k]) or '\ufffd' in bk[k]:
                    sys.exit(f'Build-Check: Titel {c} {bk["b"]} {k} leer oder mit Steuerzeichen')
    with open(os.path.join(a.out, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(index, f, ensure_ascii=False, separators=(',', ':'))
    stats['bukhari'].update(wiederholungen_rep_atraf=n_atraf, wiederholungen_rep_textvergleich=n_rep + n_promo,
                            querverweise_see=sum(1 for e in colls['bukhari'] if e.get('see')))
    stats['muslim']['querverweise_see'] = sum(1 for e in colls['muslim'] if e.get('see'))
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
    for kind in ('rep', 'rep_text', 'of', 'agreed'):
        lst = samples[kind]
        pick = rnd.sample(lst, min(30 if kind in ('rep', 'agreed') else 20, len(lst)))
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
