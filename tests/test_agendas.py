"""The agendas that list many venues (parsers/agendas.py): one small sample per reader, and what settle() takes out."""
import datetime, json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "parsers"))
import agendas, nachtpas, nightskate, jamr, qmeet, queerkalender, wearepublic, amsterdamart, concertgebouw, museumnl, offbeat, weeknights

TODAY = datetime.date(2026, 12, 23)
same = lambda a, b: a["v"].lower() == b["v"].lower()
rank = lambda s: 2 if s in agendas.AGENDAS and s not in agendas.LAST else 3.5 if s in agendas.LAST else 3 if s == "iamsterdam" else 0


def fill(keep, copy):
    for k in ("h", "p", "b"):
        if copy.get(k) and not keep.get(k): keep[k] = copy[k]
    keep.setdefault("a", []).append(copy["s"])


def ev(s, t, d="2027-01-10", h="20:00", v="Zaal", **more): return {"s": s, "t": t, "d": d, "h": h, "v": v, "c": "live", "u": "x", **more}


class Readers(unittest.TestCase):
    def test_jamr(self):
        html = ('<a href="/event/a">Gilla Band - 2027-01-23 - 20:30 - Tolhuistuin - Amsterdam</a>'
                '<a href="/event/b">Duo - One - 2027-01-24 - De KHL - Amsterdam</a>')
        got = jamr.parse(json.dumps(list(jamr.rows(html))), TODAY)
        self.assertEqual([(e["t"], e["d"], e.get("h"), e["v"]) for e in got],
                         [("Gilla Band", "2027-01-23", "20:30", "Tolhuistuin"), ("Duo - One", "2027-01-24", None, "De KHL")])

    def test_museumnl(self):
        tile = '<a class="tmpl-tile" href="/en/x"><p class="tile_label">{k}</p><h3>{t}</h3><p class="tile_attribute">{w}</p></a>'
        tiles = [tile.format(k="Exhibition", t="Now", w="Until 3 January 2027 from 10:00 to 15:00"), tile.format(k="Exhibition", t="Next", w="From 10:00 to 19:00 from 20 February 2027 until 22 August 2027"),
                 tile.format(k="Exhibition", t="Always", w="Until 31 December 2028"), tile.format(k="Permanent collections", t="Old", w="")]
        got = museumnl.parse(json.dumps({"museum-van-loon": tiles}), TODAY)
        self.assertEqual([(e["t"], e["d"], e["ed"], e["v"]) for e in got], [("Now", "2026-12-23", "2027-01-03", "Museum Van Loon"), ("Next", "2027-02-20", "2027-08-22", "Museum Van Loon")])

    def test_museumnl_only_where_nothing_else_lists_a_show(self):
        show = lambda s, t, v: {"s": s, "t": t, "d": "2026-12-23", "ed": "2027-07-04", "v": v, "c": "exhibition", "u": "x"}
        per = {"allardpierson": [show("allardpierson", "Wit speelt zwart", "Allard Pierson")], "museumnl": [show("museumnl", "White Plays Black", "Allard Pierson"), show("museumnl", "Studio", "Groote Museum")]}
        agendas.settle(per, set(), rank, same, fill)
        self.assertEqual([e["t"] for e in per["museumnl"]], ["Studio"])

    def test_qmeet(self):
        art = ('<article class="post" data-tags="{tags}"><h4><a href="/in/amsterdam/1/x">{t}</a></h4>'
               '<a><i class="icon-calendar icons"></i> <i>Thursday, 07-01-2027, 20:30, {v}, {city}</i></a><p class="card-text">{b}</p></article>')
        page = (art.format(tags="music,dance", t="Jett Rebel", v="Paradiso", city="Amsterdam", b="A singer.")
                + art.format(tags="social", t="Queer Board Gayming", v="PRIK", city="Amsterdam", b="Games.")
                + art.format(tags="film", t="A film", v="Eye", city="Amsterdam", b="") + art.format(tags="party", t="Elsewhere", v="Hall", city="Utrecht", b=""))
        a, b = qmeet.parse(json.dumps([page]), TODAY)
        self.assertEqual((a["t"], a["d"], a["h"], a["v"], a["c"], a.get("qr")), ("Jett Rebel", "2027-01-07", "20:30", "Paradiso", "live", None))
        self.assertEqual((b["t"], b["qr"]), ("Queer Board Gayming", 1))

    def test_queerkalender(self):
        html = ('<article class="c-calendar-item"><h3 class="c-calendar-item__title"><a href="https://x.nl/run">Run</a></h3><time datetime="2027-01-06T18:45:00+01:00">'
                '<span class="c-calendar-item__date__time">18:45</span><span class="c-calendar-item__date__time">20:00</span></time>'
                '<address><a href="#">Klup</a>, Tweede Schinkelstraat 26h, Amsterdam</address></article>')
        e, = queerkalender.parse(html, TODAY)
        self.assertEqual((e["t"], e["d"], e["h"], e["eh"], e["v"], e["qr"], e["u"]), ("Run", "2027-01-06", "18:45", "20:00", "Klup", 1, "https://x.nl/run"))

    def test_wearepublic(self):
        row = {"t": "Siddharta", "d": "2027-01-23", "h": "20:00", "v": "ITA", "u": "u", "k": ["Theater"], "city": "Amsterdam", "by": ""}
        got = wearepublic.parse(json.dumps([row, {**row, "city": "Utrecht"}, {**row, "k": ["Film"]}]), TODAY)
        self.assertEqual([(e["t"], e["h"], e["pa"]) for e in got], [("Siddharta", "20:00", ["wap"])])


    def test_nachtpas(self):
        rows = ["Homohop\nZaterdag 9 januari\n23:59 – 05:00\nAnnie", "KIN\nDonderdag 24 december\n21:00 – 03:00\nRadio Radio", "Filter\nClubs"]
        a, b = nachtpas.parse(json.dumps(rows), TODAY)
        self.assertEqual((a["t"], a["d"], a["h"], a["eh"], a["v"], a["pa"]), ("Homohop", "2027-01-09", "23:59", "05:00", "Club Annie", ["nachtpas"]))
        self.assertEqual((b["d"], b["v"]), ("2026-12-24", "Radio Radio"))

    def test_nightskate(self):
        def item(day, status="Scheduled", name="Friday Night Skate Amsterdam #819"):
            return {"item": {"@type": "SportsEvent", "name": name, "startDate": day + "T20:30:00+00:00", "endDate": day + "T23:30:00+00:00", "eventStatus": "https://schema.org/Event" + status,
                             "isAccessibleForFree": True, "url": "https://x.nl/1", "location": {"geo": {"latitude": 52.36, "longitude": 4.87}}}}
        items = [item("2027-01-08"), item("2027-01-15", "Cancelled"), item("2026-12-18"), item("2027-01-22", name="Fright Night Skate")]
        got = nightskate.parse('<script type="application/ld+json">' + json.dumps({"itemListElement": items}) + "</script>", TODAY)
        self.assertEqual([(e["t"], e["d"], e["h"], e["p"], e["c"]) for e in got],
                         [("Friday Night Skate", "2027-01-08", "20:30", "Free", "sport"), ("Fright Night Skate", "2027-01-22", "20:30", "Free", "sport")])

    def test_offbeat(self):
        def x(title, start, end=None, place="MKZ", tags=(), **more):
            at = lambda s: int(datetime.datetime.fromisoformat(s + "+01:00").timestamp())
            return {"title": title, "slug": "a-1", "start_datetime": at(start), "end_datetime": at(end) if end else None, "place": {"name": place}, "tags": list(tags), **more}
        rows = [x("🎶 MKZ Eetcafé", "2027-01-14T19:00", tags=["Food", "free"]), x("A rave", "2027-01-16T23:00", "2027-01-17T06:00", "Bret", ["party"]),
                x("Expo", "2026-11-01T12:00", "2027-01-10T18:00", "W139", ["exhibition"]), x("KABRA", "2027-01-15T00:00", place="NieuwLand"), x("Gone", "2026-12-20T20:00")]
        a, b, c, d = offbeat.parse(json.dumps(rows), TODAY)
        self.assertEqual((a["t"], a["d"], a["h"], a["v"], a["p"], a["c"], a["u"]), ("MKZ Eetcafé", "2027-01-14", "19:00", "MKZ (Binnenpret)", "Free", "food", "https://offbeat.amsterdam/event/a-1"))
        self.assertEqual((b["d"], b["h"], b["eh"], b.get("ed"), b["c"]), ("2027-01-16", "23:00", "06:00", None, "club"))
        self.assertEqual((c["d"], c["ed"], c["c"], c.get("h")), ("2026-11-01", "2027-01-10", "exhibition", None))
        self.assertNotIn("h", d)

    def test_weeknights(self):
        def x(place, city="Amsterdam", status="Scheduled", price=0):
            return {"@type": "Event", "name": "Origami | Paper Club", "url": "https://x.nl/1", "startDate": "2027-01-10T11:00:00+01:00", "endDate": "2027-01-10T12:30:00+01:00",
                    "eventStatus": "https://schema.org/Event" + status, "isAccessibleForFree": not price, "organizer": {"name": "Paper Club Amsterdam"}, "description": "Fold a crane.",
                    "offers": {"price": price, "priceCurrency": "EUR", "availability": "https://schema.org/SoldOut"},
                    "location": {"name": place, "address": {"streetAddress": "KNSM-Laan 115, Amsterdam, Netherlands", "addressLocality": city}, "geo": {"latitude": 52.37, "longitude": 4.93}}}
        a, = weeknights.parse(json.dumps([x("Loods 6, KNSM-Laan, Amsterdam, Netherlands", price=61.47), x("Hall", "Rotterdam"), x("Hall", status="Cancelled")]), TODAY)
        self.assertEqual((a["t"], a["d"], a["h"], a["eh"], a["v"], a["addr"], a["p"], a["so"], a["c"]),
                         ("Origami", "2027-01-10", "11:00", "12:30", "Loods 6", "KNSM-Laan 115", "€61,47", 1, "workshop"))
        b, = weeknights.parse(json.dumps([x("coming soon")]), TODAY)
        self.assertEqual((b["v"], b["p"], "la" in b, b["b"]), ("Amsterdam", "Free", False, "By Paper Club Amsterdam. Fold a crane."))


class Settle(unittest.TestCase):
    def run_it(self, per, stale=()): return agendas.settle(per, set(stale), rank, same, fill)

    def test_same_show_at_the_venue_goes_and_fills_gaps(self):
        own = ev("venue", "Gilla Band"); own.pop("h")
        per = self.run_it({"venue": [own], "wearepublic": [ev("wearepublic", "Gilla Band (IE)", pa=["wap"])], "queerkalender": [ev("queerkalender", "Gilla Band", qr=1)]})
        self.assertEqual((per["wearepublic"], per["queerkalender"]), ([], []))
        self.assertEqual((own["h"], own["pa"], own["qr"]), ("20:00", ["wap"], 1))

    def test_two_agendas_with_one_event(self):
        per = self.run_it({"queerkalender": [ev("queerkalender", "Queer Improv Jam", qr=1)], "qmeet": [ev("qmeet", "Queer Improv Jam at Zaal")]})
        self.assertEqual((len(per["queerkalender"]), len(per["qmeet"])), (1, 0))

    def test_full_programme_of_the_venue_wins_unless_stale(self):
        full = lambda: [ev("venue", f"Show number{i}", d=f"2027-01-{i:02d}") for i in range(1, 21)]
        extra = lambda: [ev("qmeet", "Something else", h="15:00")]
        self.assertEqual(self.run_it({"venue": full(), "qmeet": extra()})["qmeet"], [])
        self.assertEqual(len(self.run_it({"venue": full(), "qmeet": extra()}, {"venue"})["qmeet"]), 1)

    def test_jamr_only_where_the_slot_is_free(self):
        per = self.run_it({"venue": [ev("venue", "Album night")], "jamr": [ev("jamr", "Some Artist"), ev("jamr", "Some Artist", d="2027-01-11")]})
        self.assertEqual([e["d"] for e in per["jamr"]], ["2027-01-11"])

    def test_early_and_late_show_stay_two(self):
        per = self.run_it({"venue": [ev("venue", "Gilla Band", h="17:00")], "qmeet": [ev("qmeet", "Gilla Band", h="21:00")]})
        self.assertEqual(len(per["qmeet"]), 1)


if __name__ == "__main__": unittest.main()
