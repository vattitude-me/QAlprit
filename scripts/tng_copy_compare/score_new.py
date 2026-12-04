"""Score new capture screens (results/<capdir>/<flow>/*.xml) against deck screens not yet run.
Run inside a build work folder after m.py and cov.py: python -X utf8 score_new.py <capdir> [min]"""
import sys,glob,os
sys.path.insert(0,'.')
exec(open('core.py').read())
cap=B+sys.argv[1]; MIN=float(sys.argv[2]) if len(sys.argv)>2 else .4
new=[]
for p in sorted(glob.glob(cap+'/*/*.xml')):
    b=os.path.basename(p)
    if b.startswith(('PII_','z_wrong_')) or 'MISSING' in b or 'after_back' in b: continue
    t=set()
    for n in ET.parse(p).iter():
        if n.get('package') not in (None,APP): continue
        for a in ('text','content-desc'):
            v=(n.get(a) or '').strip()
            if v: t.add(norm(v,1))
    new.append((os.path.relpath(p,cap),t))
DFe=Counter(x for rr in D for x in {norm(e.get('en') or '',1) for e in rr['elements']})
def score(r,t):
    els=[(x,(1/DFe.get(x,1)**.5)*min(3,1+len(x)/40)) for x in {norm(e.get('en') or '',1) for e in r['elements'] if e.get('en')} if len(re.sub(r'[\W\d]','',x))>2]
    tot=sum(w for _,w in els) or 1; hit=0
    for x,w in els:
        if x in t: hit+=w
        else:
            q=rx(x)
            if q and any(q.match(y) for y in t): hit+=w*.9
            elif 6<len(x)<400 and difflib.get_close_matches(x,list(t),1,.8): hit+=w*.7
    return hit/tot
got=[]
for s in I:
    if s['ex']: continue
    r=D[s['i']]; best=max(((score(r,t),f) for f,t in new),default=(0,''))
    if best[0]>=MIN: got.append((s['deck'],s['k'],best[0],best[1]))
from collections import Counter as C
print('new deck screens >= %.2f:'%MIN,len(got)); print(C(g[0] for g in got).most_common())
for g in sorted(got): print('%s | %s | %.2f | %s'%g)
