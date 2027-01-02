# How the code works

## A refresh

`.github/workflows/refresh.yml` runs it. An outside clock starts it on time; GitHub's own schedule is the backup.

1. `fetch.py` downloads the source pages into `_data/`. Each site gets one request at a time, and the slowest sites start first.
2. `build.py` runs one small reader per source (`parsers/`), merges events that several sources list, adds pins, districts, prices, start times, languages and pictures, and writes the site into `public/`.
3. `smoke.py` opens the built page in Chrome. Only when it works is it published with GitHub Pages.

A source that fails keeps its last good events for 14 days.

There are two kinds of refresh:

- **Full**: every source.
- **Quick** (`fetch.py --quick`): only the sources that change during the day (`QUICK` in `fetch.py`). Everything else stays exactly as the last full refresh left it (`quick.py`), and no event pages are opened.

A push that only changes `template.html`, the pages in `static/` or the texts on GitHub reuses the events of the last refresh and takes about a minute. Any other push runs a full refresh.

**Plain list** (`plainlist.py`): the first three days also stand in `index.html` as plain text in a `<noscript>`, for assistants and robots that run no scripts.

**Six refreshes a day** (`rhythm.py`): in the morning every source; after that short ones that read only the agendas that change during the day. Mid-morning the sources that gave no answer are tried once more, late in the afternoon the pages of tonight's events are checked for sold out. So each venue is visited once a day. `SHORT_REFRESHES: "false"` in `refresh.yml` leaves only the morning one. `PRELAUNCH: "false"` switches on the health report and the same-day ticket deals.

## Good manners

- New readers use `parsers/_net.py`: it says who is asking, keeps its distance between requests, follows robots.txt, and gives a site that refuses us longer and longer rests. Older readers still have their own download code; move them over when you touch them.
- Nothing is done to get past a refusal.
- A page is opened once and remembered. `reading.py` sets the time limit per step; what doesn't fit waits for the next day.

## Changing things

- **A source stopped working:** its website changed. Adjust its reader in `parsers/`.
- **A new source:** most venues are one line in the table of `parsers/venues.py`. Otherwise write `parsers/<key>.py` with `parse(text, today)`, and add it to `fetch.py` and `build.py`.
- **A wrong pin, film or museum name:** `fixes.json`. It always wins.
- **Venue descriptions:** `static/venues_info.json`. **Opening hours checked by hand:** `static/venue_hours.json`.
- **Same-day ticket deals:** `deals.py`. The price is read from the venue's own page, or the deal isn't shown.
- **Dutch texts of the site itself:** `static/nl.js`.
- **By hand:** Actions, Refresh agenda, Run workflow, `full-now`.

## What the pages download

`pagedata.py` cuts `events.json` into the files the pages load, so today shows quickly on a slow connection: `soon.json` (yesterday to the day after tomorrow), `agenda.json` (all but films), `cinema.json` and `exhibitions.json`. The front page draws from one small part first, then again from everything (`fromData` and `allIn` in `template.html`): anything worked out from all listings belongs inside `fromData(...)`. `events.json` itself is read only by the next refresh and the check scripts.

## What it remembers

Texts, prices, times, film info, pins and translations are kept between refreshes on the branch `data`, one commit that is replaced every time (`saved.py`). The copy before it is on `data-previous`. On another machine or branch: `python3 saved.py load`.
Any `.json` file in the main folder that a refresh makes or changes is kept. A broken file is not: the last good copy stays. From a file that is suddenly half empty, what it lost stays and what is new is added.

## Tests

`python3 -m unittest discover -s tests`. GitHub runs them on every push.

`tests/samples` has a few saved pages per source, without anybody's e-mail address or mobile number, and the events our reader found in them. A change that breaks a reader fails the test.

- New or changed source: run the workflow "Dump source data" on your branch with `samples` = `now` and `samples_for` = the source.
- The reader finds something else on purpose: `python3 tests/samples.py accept <source>`.

## Health

- After launch every full refresh writes `HEALTH.md` (`health.py`): which sources need a fix, which went quiet, and whether the site as a whole looks normal. A source counts as broken after 4 bad days in a row, because some sites refuse some of GitHub's machines.
- `sound.py`: every event passes it twice, as it comes from a source and just before publishing. An hour as 9:30 becomes 09:30, an odd field is left out, links are web addresses only. "odd:" in the log.
- A source with 20 or more events ahead that suddenly has less than 30% of them keeps the missing ones for at most 3 days, then it is believed ("the missing ones stay for now" in the log). After a fix that takes many wrong events off on purpose: `ALLOW_DROP` = `1` for one run.
- A reader that gets pages 1 to 3 and then no answer calls `_net.cut(key)`: the events that are missing stay as well, also at most 3 days. Do this in every new reader that reads more than one page.
- The download stops after 30 minutes (normally 6). Sources that were not finished keep their old events. Reading one source's pages stops after 90 seconds, a build that hangs after 35 minutes, with the place in the log.
- The old site stays online when the new list can't be read, when more than half of the events would vanish, or when the page doesn't open. For a big drop on purpose: repository variable `ALLOW_DROP` = `1` for one run.
- Tool versions are fixed in `requirements.txt` and `requirements-translate.txt`. To update them, change the numbers on a branch and run "Dump source data" there with `check_tools`.

## Field names in events.json

| | |
|---|---|
| `t` `to` | title, original title when translated |
| `d` `ed` `h` `eh` | date, last date, start, end |
| `nd` | after midnight: belongs to the night before |
| `v` `la` `lo` `ar` | venue, pin, district |
| `u` `s` `a` | link, source, also listed on |
| `c` | type |
| `p` `pd` `dl` `so` | price, price with a pass, same-day deal, sold out |
| `b` `x` | text from the listing, text from the event's own page |
| `sl` `nl` | language it is in, looks Dutch |
| `dj` `g` | line-up, sound |
| `im` | picture |
| `lg` `sb` `dub` `ef` | film: spoken, subtitles, dubbed into Dutch, English friendly |
| `yr` `du` `dr` `gn` `rt` `sy` | film: year, minutes, director, genres, TMDB score, short text |
