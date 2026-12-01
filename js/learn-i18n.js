// Texte des Tabs „Lernen“ je Sprache. Deutsch ist vollständig; fehlt ein Text, wird Deutsch gezeigt.
// Inhalte (Koran-Übersetzung, Dua-Bedeutungen, Hadith-Übersetzungen) bleiben in ihrer Quellsprache.
let lang = "de";
export function setLearnLang(code) { lang = code === "std" ? "de" : code || "de"; }
export function learnLang() { return lang; }

export const LT = {
  de: {
    segToday: "Heute", segQuran: "Koran", segHadith: "Hadithe", segDuas: "Duas", segWunder: "Wunder",
    // Heute
    todayGoals: "Tagesziele", streak: "Serie", streakDays: "{n} Tage in Folge", streakOne: "1 Tag", streakNone: "Noch keine Serie – heute anfangen",
    streakHint: "Ein Tag zählt, wenn du mindestens ein Tagesziel erreichst.",
    goalQh: "Koran-Verse gehört", goalQl: "Verse gelernt", goalH: "Hadithe gelesen", goalD: "Duas geübt",
    goalOf: "{n} von {g}", goalEdit: "Ziel ändern", goalOff: "aus", week: "Diese Woche",
    continue: "Weitermachen", cListen: "Koran hören", cLearn: "Koran lernen", cPage: "Lesestand (Buch)", cHadith: "Hadithe lesen",
    cDuas: "Duas", cWunder: "Wunder des Korans", go: "Öffnen", pageOf: "Seite {p} von {t}",
    duasLearned: "{n} von {t} auswendig", wunderRead: "{n} von {t} gelesen", hadithRead: "{n} von {t} gelesen",
    hadithNone: "Noch nicht begonnen",
    // Hadithe
    hSearch: "Hadith suchen", hSearchPh: "Suchen, z. B. Absicht, Eltern, Gebet, 1907 …", hResume: "Weiterlesen", hBooks: "Bücher",
    hBack: "‹ Alle Bücher", hShowAr: "Arabisch", hShowDe: "Deutsch", hShowEn: "Englisch", hAll: "Alle Überlieferungen",
    hRead: "Gelesen", hMarkRead: "Als gelesen abhaken", hMore: "Weitere laden", hHits: "{n} Treffer", hNoHits: "Nichts gefunden – anderes Wort versuchen",
    hLoading: "Lädt …", hLoadErr: "Hadithe konnten nicht geladen werden", hAgreed: "Muttafaqun ʿalaih – auch bei {c} {n}",
    hAlt: "Weitere Überlieferungsketten: {list}", hRep: "Wiederholung von Nr. {n}", hRepAlso: "Wiederholt bei Nr. {list}", hSee: "Ähnliche Fassung: {list}",
    hDeSrcHe: "Deutsch: HadeethEnc.com", hDeSrcOwn: "Deutsch: eigene Übersetzung aus dem Arabischen, mit dem Englischen abgeglichen",
    hDeMissing: "Deutsche Übersetzung folgt – englische Fassung:", hCount: "{n} Hadithe", hChapter: "Kapitel",
    hSearchAll: "in beiden Sammlungen", hSearchLoading: "Suche wird vorbereitet …", hCredits: "Arabisch und Englisch nach sunnah.com (über fawazahmed0/hadith-api, abgeglichen). Deutsch: HadeethEnc.com, sonst eigene Übersetzung (gekennzeichnet).",
    // Wunder
    wIntroT: "Wunder des Korans", wAll: "Alle", wStatus_klassisch: "klassisch anerkannt", wStatus_verbreitet: "verbreitete Deutung", wStatus_umstritten: "umstritten",
    wBack: "‹ Alle Einträge", wWhy: "Einordnung", wSources: "Quellen", wVerses: "Verse", wRead: "Gelesen", wMarkRead: "Als gelesen abhaken",
    wKat_Sprache: "Sprache", wKat_Prophezeiung: "Prophezeiung", wKat_Bewahrung: "Bewahrung", wKat_Natur: "Natur", wKat_Zahlen: "Zahlen",
    wLoadErr: "Inhalte konnten nicht geladen werden"
  }
};

export function lt(key, vars = {}) {
  const s = LT[lang]?.[key] ?? LT.de[key] ?? key;
  return s.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? ""));
}
