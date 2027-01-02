"""Small corrections of an event's type, from its title: dinners get the Food label, sport events get the type Sport."""
import re

NO_EVENT = re.compile(r"^\W*(?:no event|geen (?:event|evenement|voorstelling)|closed|gesloten)\W*$", re.I)

FOOD = re.compile(r"\b(?:\w*dinners?|\w*diner|voku|volkskeuken|eetcaf[eé]|\w*lunch|brunch|potluck|\w*buffet|high tea|aan tafel|samen eten|"
                  r"community kitchen|buurtkeuken|kookcaf[eé]|soup|soep|wine tasting|wijnproeverij|proeverij)\b", re.I)
NOT_FOOD = re.compile(r"concert|\bshow\b|live muziek|live music|\bdj'?s?\b|\bparty\b|\bwalk\b", re.I)
FOOD_FROM = {"community", "other", "workshop", "class", "kids"}
FOOD_FEST = re.compile(r"\b(?:wine|coffee|beer|food|chocolate|chocolade|bier|wijn)\s*festival\b", re.I)     # these come in as music

SPORT = re.compile(r"\b(?:jumping amsterdam|\w*parkloop|bosloop|parkrun|run ?club|running club|hardloop\w*|hardlopen|(?:halve |half )?marathon van|"
                   r"amsterdam marathon|\d+ ?km run|friday night skate|roller ?skat\w+|skate ?(?:contest|cup|jam|session)|vondelcup|"
                   r"(?:kick)?box(?:ing|en)|martial arts|vechtsport\w*|self.?defen[cs]e|zelfverdediging|bootcamp|hiit|boulder\w*|klimmen|climbing|"
                   r"voetbal(?:toernooi|wedstrijd|training)|football (?:tournament|training)|futsal|basketba?l\w*|volleyba?l\w*|badminton|tafeltennis|table tennis|ping ?pong|"
                   r"hockey|korfbal|padel|tennis(?:toernooi)?|darts?(?: ?masters)?|wielr\w+|nieuwjaarsduik|new year.?s (?:day )?dive|zwemles\w*|zwemmen|"
                   r"schaatsen|schaatsbaan|ice skating|ijshockey|ice hockey|roei\w+|rowing|urban sports)\b", re.I)
SPORT_TRAIN = re.compile(r"\b(?:q?/?knoccii|\w*nocci+)\b", re.I)
NOT_SPORT = re.compile(r"\bfilm|movie|disco|book|boek|lezing|lecture|\btalk\b|expo|kunst van|concert|art of", re.I)
WALK = re.compile(r"\w*wandeling\b|\bwalking tour\b|\blight festival\b|^rondleiding\b", re.I)         # I amsterdam files walks and light art under music
# (types it may come from, title says, title does not say, type it is). The first that fits counts.
STAGE = {"music", "live", "classical"}
RETYPE = [
    (STAGE | {"club", "other"}, r"\bgive ?-?away shop\b|\bweggeefwinkel\b", None, "community"),
    (STAGE | {"club", "other"}, r"\breading (?:rave|party)\b|\bpublieke tribune\b", None, "talk"),
    (STAGE | {"club", "other"}, r"\bpencil parlou?r\b|\b(?:life|model) ?drawing\b|\bmodeltekenen\b", r"concert", "workshop"),
    (STAGE | {"club", "community", "theatre"}, r"\bworkshop\b|\bcursus\b", r"concert\b|presentati|toonmoment|\+", "workshop"),
    (STAGE | {"other"}, r"^(?:rondleiding|guided tour)\b", None, "community"),
    (STAGE | {"community"}, r"\b(?:kinder|baby|peuter|kleuter)concert\w*|\bkinder(?:kerstfeest|voorstelling|disco)\b", None, "kids"),
    (STAGE | {"other"}, r"\bcomedy\b|\bstand-?up\b", r"musical|band\b", "comedy"),
    (STAGE, r"\bart exhibition\b|\bexpositie\b", r"concert|live", "community"),
    (STAGE | {"other", "theatre", "community"}, r"\b(?:new year.?s eve|nye|oud (?:en|&) nieuw|oudejaars\w*)\b.*\b(?:party|disco|feest)\b|\b(?:party|disco|feest)\b.*\b(?:new year.?s eve|nye|oud (?:en|&) nieuw)\b", r"kids|kinder|concert", "club"),
    ({"other"}, r"\bbingo\b|\w*beurs(?:zen)?\b|kunstrai|\w*markt\b|\binfo ?caf[eé]\b|\bhangout\b", None, "community"),
    ({"other"}, r"\bherdenking\b", None, "community"),
    (STAGE, r"^symposium\b|\bsymposium$|\blezing\b|\blecture\b|\bboekpresentatie\b|\bbook launch\b", r"concert|muzikale", "talk"),
    ({"other", "community"}, r"\bsymposium\b", None, "talk"),
    ({"other"}, r"\bbook ?club\b|\bboekenclub\b|\breading group\b|\bleesclub\b|\bleeskring\b", None, "talk"),
    ({"other"}, r"\bmasterclass\b|\blife drawing\b|\b(?:jewell?ery|candle|zine) making\b", None, "workshop"),
    ({"theatre", "other"}, r"^jazz\b|\bjazz (?:thursday|friday|saturday|sunday|night|avond|sessi?ons?)s?\b|\blive ?(?:muziek|music)\b|\bjam ?session\b|\b(?:EP|album) release\b", r"theater|theatre|musical|dans|dance", "music"),
    ({"other", "theatre"}, r"\b\w*(?:orkest|philharmoni\w+|strijkkwartet)\b.*(?:bach|beethoven|mozart|strauss|brahms|mahler|prokofj?i?ev|prokofjev|rachmanino\w+|tsjaikovski|tchaikovsky|schubert|vivaldi|dvo[rř][aá]k|ravel|debussy|symfonie|symphony)|\bstring quartet\b", None, "classical"),
    (STAGE | {"other", "community"}, r"\(\s*(?:[0-8](?:[.,]5)?\s*\+|\d{1,2}(?:[.,]5)?\s*[-–]\s*1?\d\s*(?:jr|jaar)\.?)\s*\)", None, "kids"),
]
RETYPE = [(a, re.compile(rx, re.I), re.compile(no, re.I) if no else None, c) for a, rx, no, c in RETYPE]
SPORT_FROM = {"community", "other", "workshop", "class", "kids"}


def apply(events):
    """Drop entries that say there is nothing on, and correct the types. Returns (events, dinners, sport events)."""
    out, food, sport, fixed = [], 0, 0, 0
    for e in events:
        t, c = e["t"], e.get("c")
        if NO_EVENT.match(t): continue
        if c in SPORT_FROM and (SPORT.search(t) or SPORT_TRAIN.search(t)) and not NOT_SPORT.search(t): e["c"] = "sport"; sport += 1
        elif (c in FOOD_FROM and FOOD.search(t) and not NOT_FOOD.search(t)) or (c in ("music", "other") and FOOD_FEST.search(t)): e["c"] = "food"; food += 1
        elif c == "music" and WALK.search(t) and "concert" not in t.lower(): e["c"] = "other"
        else:
            to = next((c2 for a, rx, no, c2 in RETYPE if c in a and not e.get("ed") and rx.search(t) and not (no and no.search(t))), None)
            if to and to != c: e["c"] = to; fixed += 1
        out.append(e)
    if fixed: print(f"  types: {fixed} put right by what the title says")
    return out, food, sport
