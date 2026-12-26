# Amsterdam Live

A free, non-commercial agenda that puts events from Amsterdam venues and agendas in one place.
Every event links back to its original listing. No ads, no tickets, no tracking.

## How it works

GitHub runs `.github/workflows/refresh.yml` twice a day for a full refresh, plus an hourly quick refresh
(see below):

1. `fetch.py` downloads each source page into `_data/` (headless Chromium, the radar.squat.net API and I amsterdam's listing pages).
2. `build.py` runs one small parser per source (`parsers/<source>.py`), removes duplicates across sources, flags Dutch-language events, adds locations and districts (`geo.py`), and writes `public/index.html` + `public/events.json`.
3. The `public/` folder is published with GitHub Pages.

If a source fails or is blocked on a run, the site keeps that source's events from the previous run.

Sources are read side by side on a thread pool (each source is a different site, so each site still gets one request
at a time). The log prints every source as it finishes, with how long it took, and the slowest ones at the end.

**Hourly quick refresh:** from morning to past midnight, `fetch.py --quick` reads only the sources that change during
the day (Resident Advisor, radar, the protest agendas, City of Amsterdam, Luma; `QUICK` in `fetch.py`). Every other
source keeps the events of the last full refresh. The quick run skips film info and page prices.

Some agenda pages list no start time. `pagetimes.py` opens those events' own pages once (Tolhuistuin, Cinetol,
I amsterdam), reads the time and remembers it in `times.json`, so later runs only visit new events. At most 300
pages per run, one per second. Events whose page has no time stay as "Time to be confirmed".

## Maintaining it

- **A source stopped working** (the build log says "nothing parsed" or "kept previous data"): the venue changed its website. Adjust `parsers/<source>.py`.
- **Add a source:** add its URL to `PAGES` in `fetch.py`, write `parsers/<key>.py` with `parse(text, today) -> list[event]`, and add it to `MD_KEYS` and `SOURCES` in `build.py`.
- **A venue is in the wrong place on the map:** add it under `venues` in `fixes.json` (lat, lon, area). That file always wins. Unknown venues are looked up automatically with Photon (OpenStreetMap data).
- **A film got the facts of a namesake:** add it under `films` in `fixes.json`.
- **A venue description:** `static/venues_info.json`, one or two plain English sentences with facts only. The build log names busy venues without one. One entry covers every spelling of a name (`venueinfo.key`).
- **Museum opening hours:** `static/venue_hours.json` for the ones checked by hand, which always win. Other museums, galleries and libraries get theirs from I amsterdam by themselves; the build log says where the two differ.
- **Contact address on the site:** set a repository variable `CONTACT_EMAIL` (Settings → Secrets and variables → Actions → Variables).
- **Manual refresh:** Actions → Refresh agenda → Run workflow.

## Saved data

A refresh remembers what it read: event texts, prices, start times, film info, pins and translations. Those files change
every time, so they are not in the code. `saved.py` keeps only their latest copies on the branch `data` (one commit that is
replaced on every refresh) and the ones before that on `data-previous`. Entries that nothing on the agenda has used for 30 days are dropped.

- Working on your own machine or on a branch: run `python3 saved.py load` once to get them.
- A new cache file needs no setup: any `.json` file in the main folder that a refresh makes or changes is saved.
- A file that is unreadable or suddenly half empty is not saved; the last good copy stays.

## Tests

`python3 -m unittest discover tests` runs everything, and GitHub does the same on every push. `tests/samples` holds a few saved
pages per source with the events our reader found in them, so a change that breaks a reader fails the test.

- New or changed source: run the workflow "Dump source data" on your branch with `samples` = `now` and `samples_for` = the source. It makes the sample and commits it.
- The reader finds something else on purpose: `python3 tests/samples.py accept <source>`.

## Health

- **`HEALTH.md`** (off until launch, see `PRELAUNCH` in `refresh.yml`) is rewritten by every full refresh (`health.py`): which sources need a fix, which went quiet or stopped
  changing, and whether the site as a whole looks normal. The history is in `health.json`. The same text is on the run's
  page under Actions. Nothing is sent to anyone.
- One bad day is not a broken source: GitHub's machines come from Azure or Amazon and some sites refuse one of the two.
  The site bridges such days with the last good events, so a source counts as broken after 4 days in a row.
- **The site is never replaced by a bad one.** A refresh stops, and the old site stays online, when the published
  `events.json` cannot be read, when more than half of the events would disappear, or when the built page does not open
  or shows no events (`smoke.py`). For a big drop on purpose or a new address, set the repository variable `ALLOW_DROP` to `1` for one run.
- **Tool versions are fixed** in `requirements.txt` and `requirements-translate.txt`. To update them, change the numbers on
  a branch and run "Dump source data" there with `check_tools`; it visits no source and publishes nothing.
- GitHub's own schedule is only a backup clock: it runs when cron-job.org has been silent for 14 hours or its last run failed.

## Protest and activism sources

Four national agendas are read for Amsterdam entries only: Wat kan ik doen? (its public JSON API), The Rights Forum,
Extinction Rebellion NL and socialisme.nu. All of them show under the Protest category and are never hidden by the
English-friendly filter. When the same protest comes from several agendas, `merge_protests` in `build.py` keeps one
(same day, two shared title words, start times within an hour).

Their Dutch text is translated by `translate.py` with the DeepL API. Add the key as a repository secret named
`DEEPL_API_KEY` (Settings → Secrets and variables → Actions → Secrets). Translations are saved in `translations.json`
so each text is translated once. Without a key the original text stays. The Dutch title is kept in field `to`.
Watkanikdoen has a small `PLACE_OVERRIDES` list in `parsers/watkanikdoen.py` for actions whose place is announced
elsewhere but not filled in on the site yet.

Event field names in `events.json`: t title, d date, ed end date, h/eh start/end time, v venue, u link, c category,
p price, b short description, s source, nl looks Dutch-language, to original title when translated, la/lo coordinates,
ar district, a also listed on.
Film screenings also carry: lg spoken languages, sb subtitle languages, dub dubbed into Dutch, ef English-friendly
(English spoken or English subtitles), yr/du/dr/gn/rt/sy year, minutes, director, genres, TMDB score, short synopsis.

## What the pages download

`pagedata.py` cuts `events.json` into the files the pages load, so today shows quickly on a slow connection: `soon.json`
(yesterday to the day after tomorrow), `agenda.json` (all but film screenings), `cinema.json` (film screenings) and
`exhibitions.json`. The front page draws from one small part first, then again from everything (`fromData` and `allIn` in
`template.html`): anything worked out from all listings belongs inside `fromData(...)`. `events.json` itself is read only
by the next refresh and the check scripts.

## Film language, pictures and film pages (2 Dec 2026)

- `parsers/cinevillelang.py` reads Cineville's public screenings API for the 21 Amsterdam member cinemas (one request a
  second, full refresh only). Each of our screenings at those cinemas is matched to Cineville's (same cinema, start within
  10 minutes, same film) and gets the exact spoken languages and the subtitles shown that night. Some cinemas never fill
  in subtitles at Cineville, so an empty list counts as "not listed", never as "no subtitles".
- Pathé and Vue (Filmladder): Dutch practice is the original language with Dutch subtitles; `(NL)` in the title means
  dubbed into Dutch (`dub`), `(OV)` the original version of a dubbed film.
- `films.py` writes `films.json`, one entry per film keyed like the Cinema tab groups films: still and poster (Cineville
  first, else TMDB), trailer, cast, Cineville page, IMDb and TMDB ids, full synopsis. These facts are moved out of
  `events.json` so they are not repeated on every screening. Quick and design-only refreshes carry them over from the
  previous `films.json`.
- `filmmeta.py` also saves TMDB's poster, backdrop, IMDb id, cast and full synopsis (`tm7`), at most 120 older titles per
  full refresh, and only from a TMDB film whose year matches (give or take one), so a remake never lends its poster.
- `static/film.html#<film key>` is the film page. The Cinema tab (Zine wall, posters, drawer, pass filter) and the vector map live in `template.html`; the hidden preview page was removed on 7 Dec
  (not linked from the site until approved).

## Luma

`parsers/luma.py` reads Luma's public Amsterdam discover list (the endpoint luma.com/amsterdam itself uses, first 6 pages,
about 40 events). Events from The Offline Club's calendar are skipped because that source already has them. Tech and startup
meetups go under Talk; everything else is sorted by `classify_other` in `build.py`. If Luma changes or blocks the endpoint
the source keeps its previous events.

## Added 2 Dec 2026

- **Jazzin' Amsterdam** (`parsers/jazzin.py`): the jazz calendar's front page carries about four weeks of gigs as data.
  Venues we read from their own site are skipped there, so their own listing wins.
- **Plantage Dok**: through The Events Calendar API in `parsers/tribe.py` (add a WordPress venue there with one line).
- **Pluk de Liefde** (`parsers/plukdeliefde.py`), Amsterdam entries only; **KNIT** (`parsers/knit.py`); **Play Partners**
  (`parsers/playpartners.py`, its Squarespace events page answers as JSON), Amsterdam events only.
- **Opera**: opera nights come from the
  same I amsterdam event pages as ballet (`parsers/iamsterdamballet.py`).
- **Museum admission** (`parsers/museumprices.py`): exhibitions without a price get the museum's adult ticket price
  from its museum.nl page.
- **Melkweg**: when plain requests are refused, the agenda and event pages are read in Chromium. When it is unreachable
  anyway, shows announced since the last good run still come in through I amsterdam and Resident Advisor.

## Agenda filters

With only the Protest type ticked, the day strip is replaced by one list of the next 4 weeks grouped by date (button
"Pick a day" brings the strip back). Double click, double tap or long press on a type chip shows only that type; doing it
again on the only one brings all types back.

Map © OpenStreetMap contributors. District borders: Gemeente Amsterdam open data.
