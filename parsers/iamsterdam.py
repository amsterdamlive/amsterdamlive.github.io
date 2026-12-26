"""I amsterdam Uitagenda: server-rendered listing pages (?page=N), 16 cards each.
Keeps dated events inside Amsterdam; drops the wider metro area (tags 'ama*'), restaurants/shops,
and non-exhibition items that only show an end date ('t/m'). A run of more than a week with a first and last day
gets the mark "rn": runs.py reads its real dates. So does a short one, with "sr": the days to use when its page does not answer."""
import datetime, re
from bs4 import BeautifulSoup
MON={'jan':1,'feb':2,'mrt':3,'apr':4,'mei':5,'jun':6,'jul':7,'aug':8,'sep':9,'okt':10,'nov':11,'dec':12}
SKIPT={'restaurant','accommodation','hotels','shops','shopping'}
NO_RUN={'online','guidedtours','excursions'}      # open most days, for visitors: not worth a page each
def cat(tags):
    T=set(tags)
    for keys,c in [({'clubbing','djs','dancemusic','housemusic','electro','techno'},'club'),({'comedy'},'comedy'),({'filmevent','film','cinema','filmfestival','documentaryfilm'},'film'),({'reading','debate'},'talk'),({'workshop'},'workshop'),({'exhibition','historicalexhibition','museum'},'exhibition'),({'theatreproduction','performingarts','dance','musical','opera'},'theatre'),({'music','livemusic','classicalmusic','poprock','musicevent','jazz'},'music'),({'kids'},'kids')]:
        if T&keys: return c
    return 'other'
def cards(html):
    s=BeautifulSoup(html,'html.parser'); out=[]
    for a in s.select('a > article'):
        for sv in a.select('svg'): sv.decompose()
        tags=a.select_one('[data-testid=card-tags]')
        out.append((a.parent.get('href'), list(a.stripped_strings), tags.get_text() if tags else ''))
    return out
def set_times(p, e):
    if 'Datum en/of tijd' in p:
        mm=re.match(r'(\d\d:\d\d)\s*-\s*(\d\d:\d\d)',p[p.index('Datum en/of tijd')+1])
        if mm and mm.groups()!=('00:00','23:59'):
            e['h']=mm.group(1)
            if mm.group(2)!=mm.group(1): e['eh']=mm.group(2)
WEEKDAYS=[re.compile(r'\b(?:%s)'%x,re.I) for x in ('monday|maandag','tuesday|dinsdag','wednesday|woensdag','thursday|donderdag','friday|vrijdag','saturday|zaterdag','sunday|zondag')]
def on_its_day(title, days):
    """'Latin Wednesday' in a run of dates: only the Wednesdays. A title that names no day, or a day that is not in the run, keeps them all."""
    named=[n for n,rx in enumerate(WEEKDAYS) if rx.search(title)]
    return [d for d in days if d.weekday() in named] or days if len(named)==1 else days
def parse_pages(pages, today):
    seen=set(); out=[]; end=today+datetime.timedelta(days=120)
    for html in pages:
        for href,p,t in cards(html):
            if not href or href in seen: continue
            seen.add(href)
            tags=[x.strip() for x in t.split(',') if x.strip()]
            if any(x.startswith('ama') for x in tags): continue
            i=0; until=False
            if p and p[0]=='t/m': until=True; i=1
            if len(p)<i+3 or not re.fullmatch(r'\d{1,2}',p[i]): continue
            m=re.fullmatch(r"(\w+) '(\d\d)",p[i+1])
            if not m or m.group(1) not in MON: continue
            try: d=datetime.date(2000+int(m.group(2)),MON[m.group(1)],int(p[i]))
            except ValueError: continue
            # date ranges look like: 11 | okt '26 | - | 12 | okt '26 | Title
            d2=None; ti=i+2
            if not until and len(p)>=i+6 and p[i+2] in ('-','–') and re.fullmatch(r'\d{1,2}',p[i+3]):
                m2=re.fullmatch(r"(\w+) '(\d\d)",p[i+4])
                if m2 and m2.group(1) in MON:
                    try: d2=datetime.date(2000+int(m2.group(2)),MON[m2.group(1)],int(p[i+3])); ti=i+5
                    except ValueError: pass
            title=p[ti].strip() if ti<len(p) else ''
            if not re.search(r'\w',title): continue   # never publish an event without a real title
            c=cat(tags)
            if set(tags)&SKIPT and c=='other': continue
            e={'t':title,'v':p[p.index('Locatie')+1] if 'Locatie' in p else '','s':'iamsterdam','u':'https://www.iamsterdam.com'+href,'c':c}
            e['tags']=tags
            if 'dutchlanguage' in tags: e['nl']=1
            if 'Gratis toegang' in p: e['p']='Free'
            if 'Uitverkocht' in p: e['p']='Sold out'
            if until:
                if c!='exhibition' and 'festivals' not in tags: continue
                if d<today: continue
                e['d']=today.isoformat(); e['ed']=d.isoformat()
            elif d2 and d2>d:
                if c=='exhibition' or 'festivals' in tags:
                    if d2<today or d>end: continue
                    e['d']=d.isoformat(); e['ed']=d2.isoformat()
                elif (d2-d).days<=7:
                    # a short run (camp, theatre run, film): the days in between are often not on, so its page is asked
                    set_times(p,e)
                    sr=[x.isoformat() for x in on_its_day(title,[d+datetime.timedelta(n) for n in range((d2-d).days+1)]) if today<=x<=end]
                    if not sr: continue
                    e.update(d=sr[0],ed=d2.isoformat(),rn=1,sr=sr)
                elif c!='film' and d2>=today and d<=end and not set(tags)&NO_RUN:
                    # weekly or monthly: the listing gives only the first and last day. "rn" = runs.py must find the dates on the event's page, else it goes
                    e['d']=max(d,today).isoformat(); e['ed']=d2.isoformat(); e['rn']=1
                else: continue
            else:
                if d<today or d>end: continue
                e['d']=d.isoformat()
                set_times(p,e)
            out.append(e)
    return out
