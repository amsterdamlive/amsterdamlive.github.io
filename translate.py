"""Translate Dutch event titles and descriptions into English, once per text.

Only events that a parser marks with "tl": 1 are touched. That is the protest and activism sources, where the
language of the source should not keep people away. Results are saved in translations.json, so every text uses
DeepL's free quota once. Without a DEEPL_API_KEY (GitHub repository secret) the open Opus-MT Dutch-to-English model
(Helsinki-NLP/opus-mt-nl-en, run inside the refresh, no account needed) is used instead. If neither works, the original
text simply stays and nothing else breaks.

The original title is kept in "to" whenever it was translated.
"""
import datetime, json, os, re, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "translations.json")
MAX_CHARS = int(os.environ.get("TRANSLATE_MAX_CHARS", "30000"))   # per run, far below the free 500,000 a month
BATCH = 40
UA = "amsterdamlive-agenda (non-commercial hobby site; github.com/amsterdamlive/amsterdamlive)"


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
    flagged = [e for e in events if e.pop("tl", None)]
    if not flagged:
        return 0
    cache = _load()
    key = os.environ.get("DEEPL_API_KEY", "").strip()
    need = []
    for e in flagged:
        for f in ("t", "b"):
            s = e.get(f)
            if s and s not in cache and s not in need:
                need.append(s)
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
    used, texts = cache.pop("_used", {}), {e.get(f) for e in flagged for f in ("t", "b")}
    used = {s: now if s in texts else used.get(s, now) for s in cache}
    cache = {s: t for s, t in cache.items() if used[s] >= old}
    _save({**cache, "_used": {s: d for s, d in used.items() if s in cache}})
    for e in flagged:
        for f in ("t", "b"):
            s = e.get(f)
            t = cache.get(s) if s else None
            if t and t != s:
                if f == "t":
                    e["to"] = s
                    e.pop("nl", None)    # the title is English now
                e[f] = t
    return done
