"""Public listing discovery. Conservative extraction; no invented listing details.
Run only against sources whose terms permit your intended use. Images disabled until permission verified.
"""
import os,json,re,time,datetime,ipaddress,socket,hashlib,urllib.robotparser
from collections import Counter, deque
from pathlib import Path
from urllib.parse import urlsplit,urljoin
from datetime import date,timedelta,datetime as DT
from quality import TZ
import requests
from bs4 import BeautifulSoup
from quality import canonical_url,posting_window,eligible,distance_km,today
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'public/data.json'; STATE=ROOT/'state.json'; UA='KaryalayaWantedBot/2.6'
AREAS={'Satdobato':r'sat\s*a?dobato|सातदोबाटो','Talchhikhel':r'talch+h?ikhel|ताल्छिखेल','Khumaltar':r'khumaltar|खुमलटार','Mahalaxmisthan':r'maha\s*la[xk]shmi\s*sthan|महालक्ष्मीस्थान','Lagankhel':r'lagankhel|लगनखेल','Hattiban':r'hattiban|हात्तीवन','Gwarko':r'gwarko|ग्वार्को','Kumaripati':r'kumaripati|कुमारीपाटी','Sinchahiti':r'sinchahiti|sinchahity|सिँचाहिटी','Tutepani':r'tutepani|टुटेपानी','Ekantakuna':r'ekantakuna|एकान्तकुना','Dhapakhel':r'dhapakhel|धापाखेल','Dholahiti':r'dholahiti|ढोलाहिटी','Bhanimandal':r'bhani\s*mandal|भनिमण्डल','Lalitpur':r'lalitpur|patan|ललितपुर|पाटन'}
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

def extract(soup,u,source,observed,diagnostics=None):
    def reject(reason):
        if diagnostics is not None: diagnostics.append(reason)
        return None
    h1=text_of(soup.find('h1')); path=urlsplit(u).path
    if not h1:return reject('missing_title')
    if re.search(EXCLUDE,h1,re.I) or re.search(r'\b(properties|listings|results)\b',h1,re.I):return reject('excluded_or_index')
    allnodes=schema(soup)
    prop=next((n for n in allnodes if kind(n)&{'RealEstateListing','Residence','Apartment','House','SingleFamilyResidence','Accommodation','Product','Place'} and (n.get('address') or n.get('offers') or n.get('description'))),{})
    listing=next((n for n in allnodes if 'RealEstateListing' in kind(n)),{})
    # Only property/detail descriptions; never entire webpage/footer text.
    desc=prop.get('description') or listing.get('description') or ''
    if not isinstance(desc,str):desc=''
    section=soup.select_one('.property-description,.listing-description,.description-content,[itemprop="description"],.property-detail,.property-details,.listing-detail,.listing-details,article .description,.property_description,.property-content,.property-overview,.property-info,.ad-description,.product-description,.detail-description,.wpestate_property_description,.property_detail')
    if section:
        sec=BeautifulSoup(str(section),'html.parser')
        for tag in sec.select('nav,header,footer,aside,script,style,.related,.similar,.agent,.agency,.contact'):tag.decompose()
        desc+=' '+text_of(sec)
    if not desc:desc=attr(soup,'meta[property="og:description"]') or ''
    desc=BeautifulSoup(desc,'html.parser').get_text(' ',strip=True)[:12000]
    address=prop.get('address') or listing.get('address') or ''
    if isinstance(address,dict):address=' '.join(str(address.get(k,'')) for k in ('streetAddress','addressLocality','addressRegion'))
    if not isinstance(address,str):address=''
    loc_el=soup.select_one('[itemprop="address"],.property-address,.listing-address,.property-location,.listing-location,.property_address,.property-location-address,.property_address_detail,h1 + h4')
    loc=' '.join([h1,address,text_of(loc_el),path.replace('-',' ')])
    area=area_of(loc) or area_of(desc[:1000])
    if not area:return reject('location_unknown')
    # Office-suitable flats/houses require explicit office-use evidence.
    if not re.search(RENT,h1+' '+desc+' '+path.replace('-',' '),re.I):return reject('rental_unconfirmed')
    if not re.search(OFFICE+r'|\bworkspace\b|\bprofessional space\b|\bconsultancy\b|\boffices\b',h1+' '+desc+' '+path.replace('-',' '),re.I):return reject('office_use_unconfirmed')
    if re.search(r'\b(rented out|no longer available|already rented|marked rented)\b',desc,re.I):return reject('unavailable')
    # Publication date only, not modified/crawled/date of discovery.
    posted=listing.get('datePosted') or listing.get('datePublished') or prop.get('datePosted') or prop.get('datePublished') or attr(soup,'meta[property="article:published_time"]') or attr(soup,'meta[itemprop="datePublished"]')
    if not posted:
        date_el=soup.select_one('[itemprop="datePosted"], [itemprop="datePublished"], .posted-date,.listing-date,.date-posted,.published-date')
        if date_el:posted=date_el.get('datetime') or date_el.get('content') or text_of(date_el)
    if not posted:
        # Date labels can be split over sibling elements. Exclude unrelated sections.
        main=soup.select_one('main,article,.property-detail,.listing-detail,.product-detail') or soup.body or soup
        scoped=BeautifulSoup(str(main),'html.parser')
        for tag in scoped.select('nav,header,footer,aside,script,style,.related,.similar,.recommendations,.comments'):tag.decompose()
        text=text_of(scoped)
        m=re.search(r'\b(?:Posted(?: on| at)?|Published(?: on| at)?|Listed on|Date posted|Date added)\s*[:–-]?\s*(.{1,55})',text,re.I)
        if m:
            tail=m[1]; match=re.match(r'(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|[A-Za-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th)?[,]?\s+\d{4}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}[,]?\s+\d{4}|(?:\d+|an?)\s+(?:minute|hour|day|week|month|year)s?\s+ago|today|yesterday|just now)',tail,re.I)
            if match:posted=match[0]
    window=posting_window(posted,observed)
    if not window:return reject('publication_date_unknown')
    if not eligible(window,observed):return reject('outside_90_days')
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
    if distance is not None and distance>5:return reject('outside_5km')
    # Broad Lalitpur-only matches remain unverified and cannot pass a radius filter.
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
    if not url:return reject('invalid_url')
    posted_time=None
    try:
        if 'T' in str(posted):
            dt=DT.fromisoformat(str(posted).replace('Z','+00:00')); posted_time=(dt if dt.tzinfo else dt.replace(tzinfo=TZ)).isoformat()
            if DT.fromisoformat(posted_time)>DT.now(TZ): posted_time=None
    except ValueError: pass
    return dict(posted_time=posted_time,id=hashlib.sha256(url.encode()).hexdigest()[:20],url=url,title='Office space in '+area,area=area,source=source['name'],rent=price,rooms=rooms,distance=round(distance,2) if distance is not None else None,phones=phones,images=list(dict.fromkeys(images))[:8],posted_earliest=window[0].isoformat(),posted_latest=window[1].isoformat(),date_reported=str(posted),date_observed=observed.isoformat())

def main():
    observed=today();stamp=datetime.datetime.now(datetime.timezone.utc).isoformat();state=load(STATE,{});previous=load(OUT,{'properties':[],'history':[]});sources=load(ROOT/'sources.json',[])
    allowed={host(s['url']):s for s in sources if s.get('fetch_enabled')};old={x['url']:x for x in previous.get('properties',[]) if x.get('posted_earliest') and x.get('posted_latest') and x.get('url')}
    # Ignore legacy data lacking publication evidence.
    props={}
    for u,x in old.items():
        try:
            if eligible((date.fromisoformat(x['posted_earliest']),date.fromisoformat(x['posted_latest'])),observed): props[u]=x
        except (ValueError,TypeError,KeyError): continue
    candidates={};statuses=[];groups={}; reasons=Counter(); diagnostics=[]
    # Bounded discovery, per-source queues and round-robin fairness.
    deadline=time.monotonic()+2100
    for h,source in allowed.items():
        group={}; pages=deque([*source.get('search_urls',[]),source['url']]); visited=set(); errors=[]
        while pages and len(visited)<8 and len(group)<50 and time.monotonic()<deadline-300:
            page=pages.popleft()
            if page in visited:continue
            visited.add(page)
            try:
                soup,final=get(page,allowed)
                if not soup:continue
                for a in soup.select('a[href]'):
                    u=canonical_url(urljoin(final,a['href']))
                    if not u or host(u)!=h or not u.startswith('https://'):continue
                    path=urlsplit(u).path; label=text_of(a); joined=(label+' '+path.replace('-',' '))
                    if detail_hint(u,label) or (re.search(r'/(?:property|properties|detail|listing|ad)/[^/]+',path,re.I) and re.search(OFFICE+'|'+HOME,joined,re.I) and not re.search(EXCLUDE,joined,re.I)):
                        if u not in group and len(group)<50:group[u]=source
                    elif (a.get('rel') and 'next' in a.get('rel')) or re.search(r'/page/\d+/?$|[?&]page=\d+',u,re.I):
                        if u not in visited and len(pages)<20:pages.append(u)
            except Exception as e:errors.append(type(e).__name__+': '+str(e)[:120])
        for u in source.get('seed_urls',[]):
            if host(u)==h and u.startswith('https://'): group.setdefault(u,source)
        groups[h]=deque(group.items())
        statuses.append({'source':source['name'],'status':f'{len(group)} candidate links','pages':len(visited),'errors':errors[:8]})
    # Prioritize known listings for revalidation, then rotate source queues.
    for u in list(props):
        if host(u) in allowed:candidates.setdefault(u,allowed[host(u)])
    while any(groups.values()) and len(candidates)<500:
        for q in groups.values():
            if q and len(candidates)<500:
                u,source=q.popleft();candidates.setdefault(u,source)
    alerts=[];checked=0;accepted=0
    for u,source in list(candidates.items())[:500]:
        if time.monotonic()>deadline:break
        try:
            soup,final=get(u,allowed);checked+=1
            if soup is None:props.pop(u,None);continue
            why=[];item=extract(soup,final,source,observed,why)
            if not item:
                reason=why[0] if why else "unclassified";reasons[reason]+=1
                diagnostics.append({"source":source["name"],"url":u,"reason":reason})
                # Keep previously validated records on transient extraction failures.
                if reason in {'unavailable','outside_90_days','outside_5km'}: props.pop(u,None)
                continue
            key=item['url'];prev=old.get(key) or old.get(u)
            if prev:
                # Never rejuvenate an old date merely by a repeated relative date label.
                item['posted_earliest']=min(prev['posted_earliest'],item['posted_earliest']);item['posted_latest']=min(prev['posted_latest'],item['posted_latest'])
            if not eligible((date.fromisoformat(item['posted_earliest']),date.fromisoformat(item['posted_latest'])),observed):props.pop(key,None);continue
            if prev and prev.get('posted_time'): item['posted_time']=prev['posted_time']
            item['firstSeen']=prev.get('firstSeen',stamp) if prev else stamp;item['lastSeen']=stamp
            prices=list(prev.get('prices',[])) if prev else []
            if item['rent'] is not None and (not prices or prices[-1]['rent']!=item['rent']):prices.append({'date':stamp,'rent':item['rent']})
            item['prices']=prices[-30:];props[key]=item;accepted+=1
            if not prev:alerts.append(item)
        except Exception as e:
            reasons['fetch_error']+=1;diagnostics.append({'source':source['name'],'url':u,'reason':'fetch_error','detail':type(e).__name__});print('Detail skipped:',type(e).__name__)
    # Deduplicate identical known price/area/rooms/advertiser, only if all are known.
    seen=set();clean=[]
    for x in sorted(props.values(),key=lambda x:(x['posted_latest'], x.get('posted_time') or '', x['url']),reverse=True):
        sig=(x['area'],x['rent'],x['rooms'],tuple(x['phones']),tuple(x.get('images',[])))
        if all(sig) and sig in seen:continue
        if all(sig):seen.add(sig)
        clean.append(x)
    history=([{'date':stamp,'checked':checked,'accepted':accepted,'new':len(alerts),'sources':statuses,'rejections':dict(reasons),'discovered':len(candidates)}]+previous.get('history',[]))[:40]
    write(OUT,{'properties':clean,'history':history,'updated_at':stamp});write(STATE,{'last_run':stamp,'rejections':dict(reasons),'details':diagnostics[:500],'sources':statuses})
    print(f'Checked {checked}; accepted {accepted}; published {len(clean)}; discovered {len(candidates)}');print('Rejection summary:',dict(reasons))
if __name__=='__main__':main()
