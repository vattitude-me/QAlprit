import re,os,json,html,difflib,unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict,Counter
B=(os.environ.get('TNG_RESULTS') or 'results').rstrip('/')+'/'
APP='ca.tangerine.mobile.banking.app.nonProd'
def norm(s,loose=False):
    s=unicodedata.normalize('NFC',s or '')
    s=re.sub(r'(?i)MP-t-[0-9a-z]{6,10}[\s:\-–|]*','',s)
    s=s.replace('\u202f',' ').replace('\u00a0',' ').replace('\u2011','-').replace('\u200b','')
    s=re.sub(r'\*\*|\\','',s)
    s=re.sub(r'\s+',' ',s).strip()
    s=s.replace('’',"'").replace('‘',"'").replace('“','"').replace('”','"').replace('…','...')
    if loose:
        s=s.lower().replace('®','').replace('™','').replace('mc','') if False else s.lower().replace('®','').replace('™','')
        s=re.sub(r'[–—]','-',s)
        s=re.sub(r'\s+([:?!;»])',r'\1',s); s=re.sub(r'«\s+','«',s)
        s=re.sub(r'[\s.,:;!?]+$','',s)
    return s
def live():
    out={}
    for lg,d,x in (('en','tng-screen-catalog','tng-exploration'),('fr','tng-screen-catalog-fr','tng-exploration-fr')):
        t=open(B+d+'/index.html').read(); L=[]
        for s in re.findall(r'<section.*?</section>',t,re.S):
            m=re.search(r'<h2>(.*?)</h2><p>(.*?)</p>',s)
            if not m: continue
            fl=html.unescape(m[1])
            for c in re.finditer(r'<div class="card (\w+)"><img[^>]*src="img/([^"]+)\.(?:jpg|png)"[^>]*>.*?<span class="num">([\d.]+)</span>.*?<div class="n">(.*?)</div>(?:<div class="note">(.*?)</div>)?',s):
                kind,st,num,nm,note=c.groups()
                txt=[]
                p=B+x+'/'+st+'.xml'
                if os.path.exists(p):
                    for n in ET.parse(p).iter():
                        if n.get('package') not in (None,APP) or n.get('displayed')=='false': continue
                        for a in ('text','content-desc'):
                            v=(n.get(a) or '').strip()
                            if v: txt.append((a,v,n.get('bounds'),n.get('class').split('.')[-1] if n.get('class') else ''))
                L.append(dict(id=st,flow=fl,kind=kind,num=num,name=html.unescape(nm),note=html.unescape(note or ''),txt=txt))
        out[lg]=L
    return out
def deck():
    RR=[r for r in (json.loads(l) for l in open(B+'CopyDeck/screens.jsonl')) if not r['deprecated']]
    for r in RR: r['deck']=norm(r['deck']); r['section']=norm(r['section'] or ''); r['screen']=norm(r['screen'] or '')
    return RR
PH=re.compile(r'<[^<>]{1,60}>|\[[^\[\]]{1,40}\]|\$?[#]+(?:[,.\s#]*#)*|\{[^{}]{1,40}\}')
def rx(s):
    parts=PH.split(s)
    if len(parts)==1: return None
    if sum(len(re.sub(r'\W','',p)) for p in parts)<4: return None
    return re.compile('.{1,80}?'.join(re.escape(p) for p in parts)+r'\Z',re.S)
