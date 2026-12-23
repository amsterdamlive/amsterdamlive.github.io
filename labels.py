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
SPORT_FROM = {"community", "other", "workshop", "class", "kids"}


def apply(events):
    """Drop entries that say there is nothing on, and correct the types. Returns (events, dinners, sport events)."""
    out, food, sport = [], 0, 0
    for e in events:
        t, c = e["t"], e.get("c")
        if NO_EVENT.match(t): continue
        if c in SPORT_FROM and (SPORT.search(t) or SPORT_TRAIN.search(t)) and not NOT_SPORT.search(t): e["c"] = "sport"; sport += 1
        elif (c in FOOD_FROM and FOOD.search(t) and not NOT_FOOD.search(t)) or (c in ("music", "other") and FOOD_FEST.search(t)): e["c"] = "food"; food += 1
        elif c == "music" and WALK.search(t) and "concert" not in t.lower(): e["c"] = "other"
        out.append(e)
    return out, food, sport
