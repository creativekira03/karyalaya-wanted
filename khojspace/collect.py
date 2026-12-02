import json,re,os,datetime,urllib.parse,urllib.robotparser,time
from pathlib import Path
import requests
from bs4 import BeautifulSoup
ROOT=Path(__file__).parent; out=ROOT/'public/data.json'; now=datetime.datetime.now(datetime.timezone.utc).isoformat(); old=json.loads(out.read_text()) if out.exists() else {'properties':[],'history':[]}; props={p['url']:p for p in old['properties']}; added=[]; statuses=[]
UA='KhojSpacePersonalBot/1.0'; session=requests.Session(); session.headers['User-Agent']=UA
areas=r'satdobato|satdobato|satdobato|talchhikhel|talchikhel|khumaltar|mahalaxmisthan|mahalaxmi sthan|lagankhel|hattiban|gwarko|सातदोबाटो|ललितपुर|lalitpur'
robots={}
def get(url):
    root=urllib.parse.urljoin(url,'/');
    if root not in robots:
        r=session.get(root+'robots.txt',timeout=15); rp=urllib.robotparser.RobotFileParser(); rp.parse(r.text.splitlines() if r.status_code==200 else []); robots[root]=(rp,r.status_code in (200,404))
    rp,ok=robots[root]
    if not ok or not rp.can_fetch(UA,url): raise ValueError('robots policy unavailable or disallows')
    time.sleep(1); r=session.get(url,timeout=20); r.raise_for_status(); return BeautifulSoup(r.text,'html.parser')
def extract(url,soup,source):
    title=(soup.find('h1') or soup.title); title=title.get_text(' ',strip=True) if title else ''
    for tag in soup.select('script,style,nav,footer,header'): tag.decompose()
    main=soup.find('main') or soup.body or soup; body=main.get_text(' ',strip=True); text=title+' '+body[:18000]
    if not re.search(areas,text,re.I) or not re.search(r'rent|भाडा',title+' '+url,re.I) or not re.search(r'office|commercial|flat|apartment|अफिस|कोठा',title+' '+url,re.I) or re.search(r'for sale|on sale|business.*sale',title,re.I): return
    if not title or re.search(r'^(search results|properties for rent|offices for rent)',title,re.I): return
    area=re.search(areas,title,re.I) or re.search(areas,body,re.I); price=re.search(r'(?:NPR|Rs\.?|रु\.?)\s*([0-9][0-9,]{3,})',text,re.I); room=re.search(r'\b([1-9])\s*(?:rooms?|bedrooms?|bhk|कोठा)',text,re.I)
    phones=[]
    for m in re.finditer(r'(?:contact|call|phone|whatsapp|viber|सम्पर्क|मोबाइल|☎|📞)[^\d]{0,25}(?:\+?977[ -]?)?((?:9[678]\d)[ -]?\d{3}[ -]?\d{4})',body,re.I):
        p=re.sub(r'\D','',m.group(1));
        if p not in phones: phones.append(p)
    p=props.get(url,{}); rent=int(price.group(1).replace(',','')) if price else None; changes=p.get('prices',[])
    if rent and (not changes or changes[-1]['rent']!=rent): changes.append({'date':now,'rent':rent})
    item={'url':url,'title':title,'source':source,'area':area.group(0),'rent':rent,'rooms':int(room.group(1)) if room else None,'phones':phones,'firstSeen':p.get('firstSeen',now),'lastSeen':now,'prices':changes,'description':body[:700],'distance':None}
    if not p: added.append(item)
    props[url]=item
for source in json.loads((ROOT/'sources.json').read_text()):
    count=0
    try:
        soup=get(source['url']); links=[]
        for a in soup.select('a[href]'):
            url=urllib.parse.urljoin(source['url'],a['href']).split('#')[0]; label=a.get_text(' ',strip=True)+' '+url
            if urllib.parse.urlparse(url).netloc!=urllib.parse.urlparse(source['url']).netloc: continue
            if re.search(areas,label,re.I) and re.search(r'office|commercial|flat|apartment',label,re.I) and re.search(r'rent|bhada',label,re.I) and url not in links and url!=source['url']: links.append(url)
        for url in links[:12]:
            try: extract(url,get(url),source['name']); count+=1
            except Exception as e: print(url,str(e))
        statuses.append({'source':source['name'],'status':f'{count} detail pages checked; {len(links)} candidate links'})
    except Exception as e: statuses.append({'source':source['name'],'status':str(e)[:180]})
old['history']=( [{'date':now,'new':len(added),'sources':statuses}]+old.get('history',[]))[:80]; old['properties']=list(props.values()); out.write_text(json.dumps(old,ensure_ascii=False,indent=2))
if os.getenv('TELEGRAM_TOKEN') and os.getenv('TELEGRAM_CHAT_ID'):
    for p in added:
        msg=f"New rental lead: {p['title']}\nRent: {p['rent'] or 'Unknown'}\nRooms: {p['rooms'] or 'Unknown'}\nContact: {', '.join(p['phones']) or 'Original listing'}\n{p['url']}\nAvailability and radius unverified."
        r=session.post('https://api.telegram.org/bot'+os.environ['TELEGRAM_TOKEN']+'/sendMessage',json={'chat_id':os.environ['TELEGRAM_CHAT_ID'],'text':msg},timeout=15); print('Telegram status',r.status_code)
