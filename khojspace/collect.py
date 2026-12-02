"""Public listing discovery. Conservative extraction; no invented listing details.
Run only against sources whose terms permit your intended use. Images disabled until permission verified.
"""
import os,json,re,time,datetime,ipaddress,socket,hashlib,urllib.robotparser
from pathlib import Path
from urllib.parse import urlsplit,urljoin
from datetime import date,timedelta
import requests
from bs4 import BeautifulSoup
from quality import canonical_url,posting_window,eligible,distance_km,today
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'public/data.json'; STATE=ROOT/'state.json'; UA='KaryalayaWantedBot/2.5'
AREAS={'Satdobato':r'sat\s*dobato|सातदोबाटो','Talchhikhel':r'talch+h?ikhel|ताल्छिखेल','Khumaltar':r'khumaltar|खुमलटार','Mahalaxmisthan':r'maha\s*la[xk]shmi\s*sthan|महालक्ष्मीस्थान','Lagankhel':r'lagankhel|लगनखेल','Hattiban':r'hattiban|हात्तीवन','Gwarko':r'gwarko|ग्वार्को','Kumaripati':r'kumaripati|कुमारीपाटी','Sinchahiti':r'sinchahiti|sinchahity|सिँचाहिटी','Tutepani':r'tutepani|टुटेपानी','Ekantakuna':r'ekantakuna|एकान्तकुना','Lalitpur':r'lalitpur|patan|ललितपुर|पाटन'}
RENT=r'\brent(?:al)?\b|\blease\b|भाडा|bhada'; OFFICE=r'\boffice\b|\bcommercial\b|अफिस|कार्यालय'; HOME=r'\bflat\b|\bapartment\b|\bhouse\b|फ्ल्याट|घर|कोठा'; EXCLUDE=r'\bfor sale\b|\bsold\b|\brented out\b|\bwarehouse\b|\bgodown\b|\bshutter\b|\bshop\b|\bland for\b|\bhostel\b|\broommate\b'
SESSION=requests.Session(); SESSION.headers.update({'User-Agent':UA}); ROBOTS={}; LAST={}

def load(path,default):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return default

def write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)

def host(u):return (urlsplit(u).hostname or '').lower().removeprefix('www.')
def public_url(u):
    p=urlsplit(u)
    if p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in (None,443):raise ValueError('unsafe URL')
    for addr in socket.getaddrinfo(p.hostname,443,type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(addr[4][0]).is_global:raise ValueError('non-public IP')

def fetch_raw(u,allowed,limit=2_500_000):
    for _ in range(4):
        if host(u) not in allowed:raise ValueError('unapproved domain')
        public_url(u)
        h=host(u);time.sleep(max(0,1.2-(time.monotonic()-LAST.get(h,0))));LAST[h]=time.monotonic()
        with SESSION.get(u,timeout=(5,12),allow_redirects=False,stream=True) as r:
            if r.is_redirect:
                u=urljoin(u,r.headers['Location']);continue
            if r.status_code in (404,410):return r.status_code,'',u
            r.raise_for_status();chunks=[];size=0
            for chunk in r.iter_content(32768):
                size+=len(chunk)
                if size>limit:raise ValueError('response too large')
                chunks.append(chunk)
            return r.status_code,b''.join(chunks).decode(r.encoding or 'utf-8',errors='replace'),u
    raise ValueError('redirect limit')

def get(u,allowed):
    p=urlsplit(u); origin=f'{p.scheme}://{p.netloc}'
    if origin not in ROBOTS:
        try:
            status,body,_=fetch_raw(origin+'/robots.txt',allowed,500_000)
            rp=urllib.robotparser.RobotFileParser();rp.parse(body.splitlines() if status==200 else ['User-agent: *','Disallow:'])
            ROBOTS[origin]=rp if status in (200,404,410) else None
        except Exception:ROBOTS[origin]=None
    rp=ROBOTS[origin]
    if rp is None or not rp.can_fetch(UA,u):raise ValueError('robots unavailable/disallowed')
    status,text,final=fetch_raw(u,allowed)
    if status in (404,410):return None,final
    # Cross-origin redirect is not accepted for detail extraction.
    if urlsplit(final).netloc!=p.netloc and host(final)!=host(u):raise ValueError('cross-site redirect')
    return BeautifulSoup(text,'html.parser'),final

def area_of(text):
    for name,pat in AREAS.items():
        if re.search(pat,text,re.I):return name
    return None

def detail_hint(u,text=''):
    path=urlsplit(u).path
    return bool(path.strip('/') and not re.search(r'/category/|/search|/area/|/tag/|/author/|/login|/contact|/about|/blog/|/privacy|/terms',path,re.I) and re.search(RENT,text+' '+path,re.I) and re.search(OFFICE+'|'+HOME,text+' '+path,re.I) and area_of(text+' '+path))

def nodes(o):
    if isinstance(o,dict):
        yield o
        for k in ('@graph','mainEntity','itemOffered','about','itemListElement'):
            if k in o:yield from nodes(o[k])
    elif isinstance(o,list):
        for x in o:yield from nodes(x)

def schema(soup):
    result=[]
    for el in soup.select('script[type="application/ld+json"]'):
        try:result.extend(nodes(json.loads(el.get_text())))
        except (ValueError,TypeError):pass
    return result

def kind(n):
    t=n.get('@type',[]);return {t} if isinstance(t,str) else set(x for x in t if isinstance(x,str)) if isinstance(t,list) else set()

def attr(soup,selector,field='content'):
    x=soup.select_one(selector);return x.get(field) if x else None

def text_of(x):return x.get_text(' ',strip=True) if x else ''
def num(v):
    try:
        n=float(str(v).replace(',','').replace(' ','').strip());return int(n) if n.is_integer() and 0<n<100_000_000 else None
    except (ValueError,TypeError,OverflowError):return None

def phones_from(text):
    return list(dict.fromkeys(re.sub(r'\D','',m) for m in re.findall(r'(?:\+?977[ -]?)?((?:9[678]\d)[ -]?\d{3}[ -]?\d{4})\b',text or '')))[:3]

def extract(soup,u,source,observed):
    h1=text_of(soup.find('h1')); path=urlsplit(u).path
    if not h1 or not detail_hint(u,h1) and not (re.search(RENT,h1,re.I) and re.search(OFFICE+'|'+HOME,h1,re.I)):return None
    if re.search(EXCLUDE,h1,re.I) or re.search(r'\b(properties|listings|results)\b',h1,re.I):return None
    allnodes=schema(soup)
    prop=next((n for n in allnodes if kind(n)&{'RealEstateListing','Residence','Apartment','House','SingleFamilyResidence','Accommodation','Product','Place'} and (n.get('address') or n.get('offers') or n.get('description'))),{})
    listing=next((n for n in allnodes if 'RealEstateListing' in kind(n)),{})
    # Only property/detail descriptions; never entire webpage/footer text.
    desc=prop.get('description') or listing.get('description') or ''
    if not isinstance(desc,str):desc=''
    section=soup.select_one('.property-description,.listing-description,.description-content,[itemprop="description"],.property-detail,.property-details,.listing-detail,.listing-details,article .description')
    if section:
        sec=BeautifulSoup(str(section),'html.parser')
        for tag in sec.select('nav,header,footer,aside,script,style,.related,.similar,.agent,.agency,.contact'):tag.decompose()
        desc+=' '+text_of(sec)
    desc=BeautifulSoup(desc,'html.parser').get_text(' ',strip=True)[:12000]
    address=prop.get('address') or listing.get('address') or ''
    if isinstance(address,dict):address=' '.join(str(address.get(k,'')) for k in ('streetAddress','addressLocality','addressRegion'))
    if not isinstance(address,str):address=''
    loc_el=soup.select_one('[itemprop="address"],.property-address,.listing-address,.property-location,.listing-location')
    loc=' '.join([h1,address,text_of(loc_el)])
    area=area_of(loc) or area_of(desc[:1000])
    if not area:return None
    # Office-suitable flats/houses require explicit office-use evidence.
    if not re.search(OFFICE,h1+' '+desc,re.I):return None
    if re.search(r'\b(rented out|no longer available|already rented)\b',desc,re.I):return None
    # Publication date only, not modified/crawled/date of discovery.
    posted=listing.get('datePosted') or listing.get('datePublished') or prop.get('datePosted') or prop.get('datePublished') or attr(soup,'meta[property="article:published_time"]') or attr(soup,'meta[itemprop="datePublished"]')
    if not posted:
        date_el=soup.select_one('[itemprop="datePosted"], [itemprop="datePublished"], .posted-date,.listing-date,.date-posted,.published-date')
        if date_el:posted=date_el.get('datetime') or date_el.get('content') or text_of(date_el)
    if not posted:
        # Explicit Posted labels in scoped main/article only; exclude recommendations.
        main=soup.select_one('main,article')
        if main:
            for el in main.find_all(string=re.compile(r'^\s*(?:Posted(?: on)?|Published(?: on)?)\s*[:\-]?\s*(?:\d|today|yesterday|just now)',re.I)):
                m=re.search(r'(?:Posted(?: on)?|Published(?: on)?)\s*[:\-]?\s*(\d{4}-\d\d-\d\d|\d+\s+(?:minute|hour|day|week|month|year)s?\s+ago|today|yesterday|just now)',str(el),re.I)
                if m:posted=m.group(1);break
    window=posting_window(posted,observed)
    if not eligible(window,observed):return None
    offers=prop.get('offers') or listing.get('offers') or {};offers=offers[0] if isinstance(offers,list) and offers else offers
    if not isinstance(offers,dict):offers={}
    price=None
    if str(offers.get('priceCurrency','')).upper()=='NPR' and not re.search(r'per\s*(?:sq|square|day|week|year)|/\s*(?:sq|day|week|year)',str(offers),re.I):price=num(offers.get('price'))
    if not price:
        m=re.search(r'(?:NPR|Rs\.?|रु\.?)\s*([\d,]+)\s*(?:/\s*mo(?:nth)?|per\s+month|monthly|प्रति महिना)',desc,re.I)
        if m:price=num(m[1])
    rooms=num(prop.get('numberOfRooms'))
    if not rooms:
        m=re.search(r'\b(\d{1,2})\s*(?:rooms?|कोठा)\b',h1+' '+desc,re.I);rooms=num(m[1]) if m else None
    if rooms and rooms>100:rooms=None
    geo=prop.get('geo') or {};distance=distance_km(geo.get('latitude'),geo.get('longitude')) if isinstance(geo,dict) else None
    if distance is not None and distance>5:return None
    if area=='Lalitpur' and distance is None:return None
    # Only advertiser-marked contact in property description. Never page-wide tel links.
    phones=[]
    for m in re.finditer(r'(?:contact|call|phone|whatsapp|viber|सम्पर्क|मोबाइल)\s*[:\-]?\s*([^\n]{0,65})',desc,re.I):phones+=phones_from(m[1])
    phones=list(dict.fromkeys(phones))[:3]
    images=[]
    if source.get('photo_reuse'):
        raw=prop.get('image') or listing.get('image') or []
        if isinstance(raw,(str,dict)):raw=[raw]
        if isinstance(raw,list):
            for img in raw:
                if isinstance(img,dict):img=img.get('contentUrl') or img.get('url')
                if isinstance(img,str):
                    img=urljoin(u,img)
                    if urlsplit(img).scheme=='https' and not re.search(r'logo|avatar|icon|banner|placeholder|default',img,re.I):images.append(img)
    url=canonical_url(u)
    if not url:return None
    return dict(id=hashlib.sha256(url.encode()).hexdigest()[:20],url=url,title='Office space in '+area,area=area,source=source['name'],rent=price,rooms=rooms,distance=round(distance,2) if distance is not None else None,phones=phones,images=list(dict.fromkeys(images))[:8],posted_earliest=window[0].isoformat(),posted_latest=window[1].isoformat(),date_reported=str(posted),date_observed=observed.isoformat())

def main():
    observed=today();stamp=datetime.datetime.now(datetime.timezone.utc).isoformat();state=load(STATE,{});previous=load(OUT,{'properties':[],'history':[]});sources=load(ROOT/'sources.json',[])
    allowed={host(s['url']):s for s in sources if s.get('fetch_enabled')};old={x['url']:x for x in previous.get('properties',[]) if x.get('posted_earliest') and x.get('posted_latest') and x.get('url')}
    # Ignore legacy data lacking publication evidence.
    props={u:x for u,x in old.items() if eligible((date.fromisoformat(x['posted_earliest']),date.fromisoformat(x['posted_latest'])),observed)}
    candidates={};statuses=[]
    # Direct crawling only enabled sources, with bounded detail-page budget.
    deadline=time.monotonic()+420
    for h,source in allowed.items():
        if time.monotonic()>deadline:break
        count=0
        try:
            soup,final=get(source['url'],allowed)
            if soup:
                for a in soup.select('a[href]'):
                    u=canonical_url(urljoin(final,a['href']))
                    if u and host(u)==h and u.startswith('https://') and detail_hint(u,text_of(a)):
                        candidates.setdefault(u,source);count+=1
                        if count>=6:break
            statuses.append({'source':source['name'],'status':f'{count} candidate links'})
        except Exception as e:statuses.append({'source':source['name'],'status':type(e).__name__})
    for u in list(props):
        if host(u) in allowed:candidates.setdefault(u,allowed[host(u)])
    alerts=[];checked=0;accepted=0
    for u,source in list(candidates.items())[:55]:
        if time.monotonic()>deadline:break
        try:
            soup,final=get(u,allowed);checked+=1
            if soup is None:props.pop(u,None);continue
            item=extract(soup,final,source,observed)
            if not item:
                # A previously accepted listing that now fails validation is withdrawn.
                props.pop(u,None)
                continue
            key=item['url'];prev=old.get(key) or old.get(u)
            if prev:
                # Never rejuvenate an old date merely by a repeated relative date label.
                item['posted_earliest']=min(prev['posted_earliest'],item['posted_earliest']);item['posted_latest']=min(prev['posted_latest'],item['posted_latest'])
            if not eligible((date.fromisoformat(item['posted_earliest']),date.fromisoformat(item['posted_latest'])),observed):props.pop(key,None);continue
            item['firstSeen']=prev.get('firstSeen',stamp) if prev else stamp;item['lastSeen']=stamp
            prices=list(prev.get('prices',[])) if prev else []
            if item['rent'] is not None and (not prices or prices[-1]['rent']!=item['rent']):prices.append({'date':stamp,'rent':item['rent']})
            item['prices']=prices[-30:];props[key]=item;accepted+=1
            if not prev:alerts.append(item)
        except Exception as e:print('Detail skipped:',type(e).__name__)
    # Deduplicate identical known price/area/rooms/advertiser, only if all are known.
    seen=set();clean=[]
    for x in sorted(props.values(),key=lambda x:x['posted_latest'],reverse=True):
        sig=(x['area'],x['rent'],x['rooms'],tuple(x['phones']),tuple(x.get('images',[])))
        if all(sig) and sig in seen:continue
        if all(sig):seen.add(sig)
        clean.append(x)
    history=([{'date':stamp,'checked':checked,'accepted':accepted,'new':len(alerts),'sources':statuses}]+previous.get('history',[]))[:40]
    write(OUT,{'properties':clean,'history':history,'updated_at':stamp});write(STATE,{})
    print(f'Checked {checked}; accepted {accepted}; published {len(clean)}')
    token=os.getenv('TELEGRAM_TOKEN');chat=os.getenv('TELEGRAM_CHAT_ID')
    if token and chat:
        for x in alerts[:15]:
            if x['distance'] is not None and x['distance']>2:continue
            if x['rooms'] is not None and x['rooms']<3:continue
            msg=f"{x['title']}\nRent: {x['rent'] or 'On request'}\nRooms: {x['rooms'] or 'Not specified'}\nDistance: {str(x['distance'])+' km' if x['distance'] is not None else 'Not verified'}\nContact: {', '.join(x['phones']) or 'Original listing'}\n{x['url']}"
            try:requests.post('https://api.telegram.org/bot'+token+'/sendMessage',json={'chat_id':chat,'text':msg},timeout=10).raise_for_status()
            except Exception:print('Telegram delivery failed')
if __name__=='__main__':main()
