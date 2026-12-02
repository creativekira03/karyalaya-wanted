"""Data-quality rules for कार्यालय Wanted. No network access required."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from math import radians, sin, cos, sqrt, asin, isfinite
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import re

CENTER = (27.65870, 85.32474)
TZ = ZoneInfo('Asia/Kathmandu')

def today():
    return datetime.now(TZ).date()

def distance_km(lat, lon):
    if lat is None or lon is None: return None
    try: lat, lon = float(lat), float(lon)
    except (ValueError, TypeError): return None
    if not (isfinite(lat) and isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180): return None
    a,b=map(radians,CENTER); c,d=map(radians,(lat,lon))
    h=sin((c-a)/2)**2+cos(a)*cos(c)*sin((d-b)/2)**2
    return 6371.0088*2*asin(sqrt(max(0,min(1,h))))

def canonical_url(url):
    try:
        p=urlsplit(url)
        if p.scheme not in ('http','https') or not p.hostname or p.username or p.password: return None
        q=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in ('fbclid','gclid')]
        return urlunsplit((p.scheme,p.netloc.lower(),p.path.rstrip('/') or '/',urlencode(sorted(q)),''))
    except (TypeError,ValueError,AttributeError): return None

def posting_window(value, observed=None):
    """Return earliest and latest plausible publication dates. Only call on explicitly published/posted fields, never last-updated or first-seen fields."""
    observed=observed or today()
    if isinstance(value,date):
        d=value.date() if isinstance(value,datetime) else value
        return (d,d) if d<=observed else None
    if not isinstance(value,str): return None
    s=value.strip().lower()
    try:
        parsed=datetime.fromisoformat(s.replace('z','+00:00'))
        d=(parsed.astimezone(TZ) if parsed.tzinfo else parsed).date()
        return (d,d) if d<=observed else None
    except ValueError: pass
    s=re.sub(r'^(?:posted|published)(?: on)?\s*[:–-]?\s*','',s)
    s=re.sub(r'^(?:a|an)\s+(minute|hour|day|week|month|year)\s+ago$',r'1 \1 ago',s)
    s=re.sub(r'(?<=\d)(st|nd|rd|th)\b','',s)
    for fmt in ('%Y/%m/%d','%d/%m/%Y','%d-%m-%Y','%b %d %Y','%B %d %Y','%b %d, %Y','%B %d, %Y','%d %b %Y','%d %B %Y'):
        try:
            d=datetime.strptime(s,fmt).date()
            return (d,d) if d<=observed else None
        except ValueError:pass
    if s in ('today','just now'): return observed,observed
    if s=='yesterday': return observed-timedelta(days=1), observed-timedelta(days=1)
    m=re.fullmatch(r'(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago',s)
    if not m: return None
    n=int(m[1]); unit=m[2]
    if n>36500: return None
    if unit=='minute': lo,hi=n//1440,(n+1+1439)//1440
    elif unit=='hour': lo,hi=n//24,(n+1+23)//24
    elif unit=='day': lo,hi=n,n+1
    elif unit=='week': lo,hi=7*n,7*(n+1)
    elif unit=='month': lo,hi=28*n,31*(n+1)
    else: lo,hi=365*n,366*(n+1)
    if hi>date.max.toordinal() or hi>=observed.toordinal(): return None
    return observed-timedelta(days=hi),observed-timedelta(days=lo)

def eligible(window, as_of=None):
    """Conservative rolling window: uncertain dates must fit entirely within 90 days."""
    as_of=as_of or today()
    return bool(window and as_of-timedelta(days=90)<=window[0]<=window[1]<=as_of)

def matches(item, *, budget=None, rooms=None, radius=None, area=None, as_of=None):
    """Unknown values remain unknown; they cannot pass an explicit filter."""
    try:
        w=tuple(date.fromisoformat(item[k]) for k in ('posted_earliest','posted_latest'))
    except (ValueError,TypeError,KeyError): return False
    if not eligible(w,as_of): return False
    if area and item.get('area')!=area: return False
    for key,limit,upper in [('rent',budget,True),('rooms',rooms,False),('distance',radius,True)]:
        if limit is None: continue
        v=item.get(key)
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not isfinite(v): return False
        if (upper and v>limit) or (not upper and v<limit): return False
    return True
