"""Translate Dutch event titles and descriptions into English, once per text.

Only events that a parser marks with "tl": 1 are touched. That is the protest and activism sources, where the
language of the source should not keep people away. Results are saved in translations.json, so every text uses
DeepL's free quota once. Without a DEEPL_API_KEY (GitHub repository secret) the open Opus-MT Dutch-to-English model
(Helsinki-NLP/opus-mt-nl-en, run inside the refresh, no account needed) is used instead. If neither works, the original
text simply stays and nothing else breaks.

The original title is kept in "to" whenever it was translated.

Titles are cut at their dashes and bars (pieces). Places, texts that are English already and the phrases in KNOWN skip
the model; the rest is checked afterwards (mend, sound). The cache keeps the model's own words, so a better rule here
counts from the next refresh on, also for old texts. A new mistake: add a phrase to KNOWN or a line to MENDS.
"""
import datetime, json, os, re, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "translations.json")
MAX_CHARS = int(os.environ.get("TRANSLATE_MAX_CHARS", "30000"))   # per run, far below the free 500,000 a month
BATCH = 40
UA = "amsterdamlive-agenda (non-commercial hobby site; amsterdamlive.github.io)"


FORGET_DAYS = 30        # a text that has not been on the agenda for this long is forgotten
# the local model does not know these characters and answers with rows of dots
PLAIN = str.maketrans({"‘": "'", "’": "'", "`": "'", "“": '"', "”": '"', "„": '"', "–": "-", "—": "-", "…": "...", "•": "-", "\u00a0": " "})


def plain(text):
    """The text in characters the local model knows."""
    t = re.sub(r"\s+[|·]\s+", ", ", text.translate(PLAIN))
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2190-\u2BFF\u200d\ufe0f]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def broken(text):
    """A row of loose dots: the model got stuck."""
    return bool(re.search(r"(?:\s\.){2,}", text))


# ---- what the model gets wrong by itself. It sees one part of a title at a time; places, English and known phrases never reach it ----
_PLACE = re.compile(r"""Plein\s?['‘’]?40(?:\s?[/–-]\s?['‘’]?45)?\b|Anton\ de\ Komplein|\b[A-Z][\w'’]*(?:plein|straat|gracht|kade|laan|weg|park|burgwal|singel|dijk|steeg|terrein)\b
    |\b(?:Spui|Dam|Schiphol|Lieverdje|Rokin|Damrak|Amsterdam|Centrum|Noord|Oost|Zuid|West|Zuidoost|Nieuw-West|Weesp|Centraal\ Station)\b""", re.X)
_AROUND = re.compile(r"\b(?:de|het|bij|op|van|in|aan|hoek|NL)\b|['‘’]t\b|[\W\d_]+", re.I)
_DUTCH = set("de het een en van voor met tegen bij naar niet geen om ons onze wij je jij jullie zijn wordt worden aan op uit over ook dat dit deze die door als maar nog samen kom doe mee tot".split())
_ENGLISH = set("the of and for to with from by at our your you we are no not this that these how why what who an as against join about demonstration march flags solidarity freedom emergency climate resistance".split())
_TIME = re.compile(r"\b([01]?\d|2[0-3])(?:[.:]([0-5]\d))?\s?(?:u(?:ur)?\b\.?|h\b)", re.I)       # 13.45u, 16u, 20:00 uur
_SPLIT = re.compile(r"\s+(?:[|·—–-])\s+(?=(?:[Dd]e |[Hh]et )?[\"“‘'(]?[A-Z0-9À-Þ])")
KNOWN = {     # a whole part of a title, without capitals and accents on the quotes
    "vlaggen voor palestina": "Flags for Palestine", "vlaggen4palestina": "Flags4Palestine", "wake voor palestina": "Vigil for Palestine", "wake voor gaza": "Vigil for Gaza",
    "wake van vrouwen in het zwart": "Women in Black vigil", "vrouwen in het zwart": "Women in Black", "stilteprotest": "Silent protest", "stil protest": "Silent protest",
    "wekelijks stil protest": "Weekly silent protest", "klimaatmars": "Climate march", "klimaatalarm": "Climate Alarm", "gemeentehuis": "City Hall", "stadhuis": "City Hall",
    "palestina demonstratie": "Demonstration for Palestine", "nakba herdenking": "Nakba commemoration", "nakba herdenkingsbijeenkomst": "Nakba commemoration", "mars": "March",
    "volkskeuken": "People's kitchen", "benefietconcert": "Benefit concert", "benefietavond": "Benefit night", "stille tocht": "Silent march", "dodenherdenking": "Remembrance Day ceremony",
    "inloop": "Drop-in", "borrel": "Drinks", "rondleiding": "Guided tour", "sit-in": "Sit-in", "open dag": "Open day", "buurtbijeenkomst": "Neighbourhood meeting",
}
# (in the Dutch text, wrong English for it, right English)
MENDS = [(re.compile(a, re.I), re.compile(b, re.I), c) for a, b, c in (
    (r"\bwaken?\b", r"\bwake\b", "vigil"), (r"\bstil(?:te)?[ -]?protest", r"\bsilence protests?\b", "silent protest"),
    (r"\bstille (?:tocht|mars)", r"\b(?:silent (?:journey|tour|trip|mars|march)|quiet (?:journey|march|walk))\b", "silent march"), (r"\bbenefiet", r"\bbeneficiet ?|\bbenefit ?(?=concert|night|evening|party)", "benefit "),
    (r"\bverzamelen\b", r"\b(?:collect(?:ing)?|gathering)\b", "gather"), (r"\bvoor het (?:stadhuis|gemeentehuis)\b", r"\bfor the (?:city|town) hall\b", "in front of the city hall"),
    (r"\bvoor het (?:monument|station)\b", r"\bfor the (monument|station)\b", r"in front of the \1"), (r"\bverzamelen\b", r"\b(\d\d:\d\d) gather\b", r"gather at \1"), (r"\bverzamelen\b", r"\bgather (\d\d:\d\d)", r"gather at \1"),
    (r"\bdemonstratie voor\b", r"\bdemonstration of\b", "demonstration for"), (r"\bwoningen\b", r"\bproperties\b", "homes"), (r"\bzwijgen maakt medeplichtig", r"\bmakes complicit\b", "makes you complicit"),
    (r"\bbord(?:en)?\b", r"\bplate(s?)\b", r"sign\1"), (r"\bmars\b", r"\bmars\b", "march"), (r"vrijplaats", r"\b(?:free ?space|freeplace|free place)\b", "free haven"),
    (r"wooncoöperatie", r"\bresidential co-?operative", "housing cooperative"), (r"\bdemonstratie", r"\bdemonstrategy\b", "demonstration"), (r"kleinkunst", r"\bsmall art\b", "cabaret"),
    (r"\bMuseumplein\b", r"\b(?:the )?Museum Square\b", "Museumplein"), (r"\bin Noord\b", r"\bin (?:the )?North\b", "in Noord"), (r"\bin Oost\b", r"\bin (?:the )?East\b", "in Oost"),
    (r"\bin Zuid\b", r"\bin (?:the )?South\b", "in Zuid"), (r"\bin Zuidoost\b", r"\bin (?:the )?South-?east\b", "in Zuidoost"), (r"\bin het centrum\b", r"\bin the cent(?:er|re)\b", "in the city centre"),
    (r"", r"\bneighbor", "neighbour"), (r"", r"\bcenter\b", "centre"),                    # the site is in British English
)]
_WORDS = [(re.compile(a), b) for a, b in ((r"\bPalestijnse gevangenen\b", "Palestinian prisoners"), (r"\bPalestijnse\b", "Palestinian"), (r"\bgevangenen\b", "prisoners"), (r"\bbij (?=['‘’]t )", "near "))]   # Dutch words inside an English title


def clock(text):
    """Hours and loose hyphens the way the model reads them: 13.45u, 16u and 20:00 uur as 13:45, 16:00 and 20:00: the model makes 1 AM or '16h' of them."""
    text = re.sub(r"\b(staakt|sit|Plein ['‘’]?40)\s[–-]\s(het|in\b|['‘’]?45)(?:-$|\s[–-]\s(vuren))?", lambda m: "-".join(x for x in m.groups() if x), text, flags=re.I)     # one source writes every hyphen as a loose dash
    return _TIME.sub(lambda m: f"{int(m[1]):02d}:{m[2] or '00'}", text)


def is_english(text):
    w = re.findall(r"[a-zà-ÿ]+", text.lower())
    en, nl = sum(x in _ENGLISH for x in w), sum(x in _DUTCH for x in w)
    return en > nl


def is_place(text):
    """Only names of places: 'Dam, Amsterdam NL', 'Plein ‘40/’45'."""
    return bool(_PLACE.search(text)) and not _AROUND.sub("", _PLACE.sub("", text))


def pieces(title):
    """A title cut into [(text, what stands before it)]. Never inside quotation marks; places at the end stand alone."""
    out, at, sep = [], 0, ""
    for m in _SPLIT.finditer(title):
        before = title[:m.start()]
        if before.count("“") + before.count("„") > before.count("”") or before.count('"') % 2: continue
        out.append((title[at:m.start()], sep)); at, sep = m.end(), " – "
    done = []
    for text, sep in out + [(title[at:], sep)]:
        bits, tail = text.strip().split(", "), []
        while len(bits) > 1 and is_place(bits[-1]): tail.insert(0, bits.pop())
        done += [(", ".join(bits), sep)] + [(t, ", ") for t in tail]
    return [(t, ", " if s and is_place(t) else s) for t, s in done if t]


def ready(part):
    """The English for this part without the model, or None."""
    if re.fullmatch(r"(?:de )?Dam", part, re.I): return "Dam Square"
    if is_place(part) or not re.search(r"[a-z]{2}", part, re.I) or re.fullmatch(r"[\d:. ]+", part): return re.sub(r"\s+NL$", "", part)
    k = re.sub(r"[‘’`]", "'", part.lower()).strip(" .!")
    if k in KNOWN: return KNOWN[k]
    for dutch in KNOWN:                                  # 'Vlaggen voor Palestina Lineausstraat 112'
        if k.startswith(dutch + " ") and is_place(part[len(dutch):]): return KNOWN[dutch] + ", " + part[len(dutch):].strip()
    if is_english(part):
        for a, b in _WORDS: part = a.sub(b, part)
        return part
    return None


def mend(dutch, english):
    """The model's English with its known mistakes put right."""
    def day(m):                                          # 4:30 p.m. back to 16:30
        h, mi = int(m[1]), m[2] or "00"
        if h > 12 or f"{h:02d}:{mi}" in dutch: return f"{h:02d}:{mi}"
        return f"{h % 12 + (12 if m[3].lower() == 'p' else 0):02d}:{mi}"
    t = re.sub(r"\b(\d{1,2})(?::(\d\d))?\s?([ap])\.?m\b\.?", day, english, flags=re.I)
    for has, wrong, right in MENDS:
        if has.search(dutch): t = wrong.sub(lambda m: (lambda r: r[0].upper() + r[1:] if m[0][0].isupper() else r)(m.expand(right)), t)
    t = re.sub(r"\s*(?<!\.)\.\.(?!\.)", ".", t)
    return re.sub(r"\s+", " ", t).strip()


def sound(dutch, english):
    """The names of places and the numbers are all still there."""
    nums = lambda s: sorted(int(x) for x in re.findall(r"\d+", s))
    flat = lambda s: re.sub(r"[^\w]", "", s.lower()).replace("centraalstation", "centralstation")
    return nums(dutch) == nums(english) and all(flat(p) in flat(english) for p in _PLACE.findall(dutch))


def texts_of(s, field):
    """What the model has to translate for this text."""
    if field == "t": return [clock(p) for p, _ in pieces(clock(s)) if ready(p) is None]
    return [] if is_english(s) else [clock(s)]


def english(s, field, cache):
    """The text in English, or None when a piece is not translated yet. A title piece that came out wrong stays Dutch."""
    if field != "t":
        if is_english(s): return s
        t = cache.get(clock(s))
        return mend(clock(s), t) if t else None
    out = ""
    for p, sep in pieces(clock(s)):
        t = ready(p)
        if t is None:
            raw = cache.get(p)
            if raw is None: return None
            t = mend(p, raw)
            if not sound(p, t): t = p
        out += sep + (t[:1].upper() + t[1:] if sep != ", " else t)
    return out


def _load():
    try:
        c = json.load(open(CACHE))
    except Exception:
        c = {}
    return {k: v for k, v in c.items() if k == "_used" or not broken(v)}


def _save(cache):
    json.dump(cache, open(CACHE, "w"), ensure_ascii=False, indent=0, sort_keys=True)


def _call(key, texts):
    """One DeepL request. Free keys end in ':fx' and use the api-free host."""
    host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
    req = urllib.request.Request(
        f"https://{host}/v2/translate",
        data=json.dumps({"text": texts, "target_lang": "EN-GB"}).encode(),
        headers={"Authorization": f"DeepL-Auth-Key {key}", "Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return [t["text"] for t in json.load(r)["translations"]]


_MODEL = None


def _call_local(key, texts):
    """Opus-MT on the refresh machine. Loaded once, only when there is something new to translate."""
    global _MODEL
    from transformers import MarianMTModel, MarianTokenizer
    if _MODEL is None:
        name = "Helsinki-NLP/opus-mt-nl-en"
        _MODEL = (MarianTokenizer.from_pretrained(name), MarianMTModel.from_pretrained(name))
    tok, model = _MODEL
    out = []
    for i in range(0, len(texts), 8):
        batch = tok([plain(t) for t in texts[i:i + 8]], return_tensors="pt", padding=True, truncation=True, max_length=400)
        gen = model.generate(**batch, max_new_tokens=400, num_beams=2)
        out += tok.batch_decode(gen, skip_special_tokens=True)
    return out


def enrich(events, call=_call):
    """Replace Dutch title and description with English on events marked tl=1. Returns how many texts were newly translated."""
    only = {id(e) for e in events if e.get("tl") == 2}             # only the title: the text was translated by an earlier refresh
    flagged = [e for e in events if e.pop("tl", None)]
    if not flagged:
        return 0
    cache = _load()
    key = os.environ.get("DEEPL_API_KEY", "").strip()
    need = []
    for e in flagged:
        for f in ("t",) if id(e) in only else ("t", "b"):
            for s in texts_of(e[f], f) if e.get(f) else []:
                if s not in cache and s not in need: need.append(s)
    done = 0
    if need and not key:
        try:
            import transformers  # noqa: F401
            call, key = _call_local, "local"
            print(f"  translating {len(need)} texts with Opus-MT (no DeepL key)")
        except ImportError:
            print(f"  translation skipped: no DEEPL_API_KEY and no local model, {len(need)} texts stay as the source wrote them")
    if need and key:
        budget = MAX_CHARS
        i = 0
        while i < len(need) and budget > 0:
            batch, used = [], 0
            while i < len(need) and len(batch) < BATCH and used + len(need[i]) <= budget:
                batch.append(need[i]); used += len(need[i]); i += 1
            if not batch:
                break
            try:
                out = call(key, batch)
            except Exception as ex:
                print(f"  !! translation stopped ({str(ex)[:80]}); the rest stay as the source wrote them")
                break
            if len(out) != len(batch):
                print("  !! translation returned an unexpected result; skipped")
                break
            for s, t in zip(batch, out):
                if not broken(t): cache[s] = t
            budget -= used
            done += len(batch)
    now, old = datetime.date.today().isoformat(), (datetime.date.today() - datetime.timedelta(days=FORGET_DAYS)).isoformat()
    used, texts = cache.pop("_used", {}), {x for e in flagged for f in ("t", "b") if e.get(f) for x in texts_of(e[f], f)}
    used = {s: now if s in texts else used.get(s, now) for s in cache}
    cache = {s: t for s, t in cache.items() if used[s] >= old}
    _save({**cache, "_used": {s: d for s, d in used.items() if s in cache}})
    for e in flagged:
        for f in ("t",) if id(e) in only else ("t", "b"):
            s = e.get(f)
            t = english(s, f, cache) if s else None
            if t and t != s:
                if f == "t":
                    e["to"] = s
                    e.pop("nl", None)    # the title is English now
                e[f] = t
    return done
