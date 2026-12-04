"""Compare a new build's captured screens with the build 418 baseline and the copy deck.
usage: python3 compare.py NEW_RESULTS_DIR [--out FILE.html]
NEW_RESULTS_DIR holds tng-screen-catalog[-fr] and tng-exploration[-fr], like results/.
A newer CopyDeck folder there is used for the deck check, else the baseline deck."""
import sys,os,re,json,html,argparse
H=os.path.dirname(os.path.abspath(__file__)); KIT=os.environ.get('TNG_KIT',os.path.join(H,'..','..','results','tng-copy-compare')); BASE=os.path.join(KIT,'baseline-418')
sys.path.insert(0,H)
import ext
from collections import Counter,defaultdict
a=argparse.ArgumentParser();a.add_argument('new');a.add_argument('--out',default=os.path.join(KIT,'out','compare.html'));A=a.parse_args()
def load(p):
    ext.B=os.path.join(os.path.abspath(p),'')
    return ext.live()
old=load(BASE);new=load(A.new)
def rd(p): ext.B=os.path.join(os.path.abspath(p),''); return ext.deck()
dk0=rd(BASE);dk1=rd(A.new) if os.path.exists(os.path.join(A.new,'CopyDeck/screens.jsonl')) else dk0
def index(D,lg):
    ex,lo,rr=set(),set(),[]
    for r in D:
        for e in r['elements']:
            v=e.get(lg)
            if not v: continue
            for p in {v,*v.split('\n')}:
                n=ext.norm(p)
                if len(re.sub(r'\W','',n))<2: continue
                ex.add(n);l=ext.norm(p,1);lo.add(l);q=ext.rx(l)
                if q: rr.append(q)
    return ex,lo,rr
def check(t,ix):
    ex,lo,rr=ix;l=ext.norm(t,1)
    return 'Same as deck' if t in ex else 'Differs in capitals or punctuation' if l in lo else 'Matches a deck text with blanks' if any(q.match(l) for q in rr) else 'Not in deck'
def texts(s): return {n for _,v,*_ in s['txt'] for n in [ext.norm(v)] if len(re.sub(r'[\W\d]','',n))>=3}
blob=lambda s:' '.join(ext.norm(v,1) for _,v,*_ in s['txt'])
e=html.escape;rows=[];cnt=Counter();miss=[];extra=[]
def nm(s): return re.sub(r'^\d+\. ','',s['flow'])+'|'+s['name']
for lg in('en','fr'):
    ix=index(dk1,lg);oi={s['id']:s for s in old[lg]};used=set()
    byname=defaultdict(list)
    for s in old[lg]: byname[nm(s)].append(s)
    for s in new[lg]:
        o=oi.get(s['id'])
        # screen ids are reused across captures, so check the name too
        if o and o['name']!=s['name'] and byname.get(nm(s)): o=None
        o=o or next((x for x in byname.get(nm(s),[]) if x['id'] not in used),None)
        if not o: extra.append((lg,s));continue
        used.add(o['id'])
        if not s['txt'] or not o['txt']: cnt['no text to compare']+=1;continue
        x,y=texts(o),texts(s);gone,add=sorted(x-y),sorted(y-x)
        cnt['changed' if gone or add else 'same text']+=1
        if gone or add: rows.append((lg,s,gone,[(t,check(t,ix)) for t in add]))
    miss+=[(lg,s) for s in old[lg] if s['id'] not in used]
def concerns(d,lg):
    p=os.path.join(BASE,d,'concerns.md');o=[]
    for ln in open(p):
        m=re.match(r'(L?\d+)\. (.*)',ln)
        if m: o.append((lg.upper()+' '+m[1],lg,m[2]))
    return o
F=[]
allold={lg:'\n'.join(blob(s) for s in old[lg]) for lg in old};allnew={lg:'\n'.join(blob(s) for s in new[lg]) for lg in new}
for n,lg,t in concerns('tng-screen-catalog','en')+concerns('tng-screen-catalog-fr','fr'):
    # only quoted words that build 418 really showed can be tracked
    qs=[q for q in re.findall(r'"([^"]{4,})"',t) if ext.norm(q,1) and ext.norm(q,1) in allold[lg]]
    st='Check by hand' if not qs else 'Still there' if all(ext.norm(q,1) in allnew[lg] for q in qs) else 'Partly gone' if any(ext.norm(q,1) in allnew[lg] for q in qs) else 'Text gone, confirm by hand'
    F.append((n,t,st))
DC=[]
def flat(D): return {(r['screenId'],lg,i):ext.norm(x.get(lg) or '') for r in D for i,x in enumerate(r['elements']) for lg in('en','fr')}
f0,f1=flat(dk0),flat(dk1)
for k in sorted(set(f0)|set(f1)):
    if f0.get(k,'')!=f1.get(k,''): DC.append((k[0],k[1],f0.get(k,''),f1.get(k,'')))
mask=lambda t:re.sub(r'\S+@\S+','[email]',re.sub(os.environ.get('TNG_MASK_NAMES') or r'(?!x)x','[name]',t))
tb=lambda h,R:'<table><tr>'+''.join('<th>'+x for x in h)+'</tr>'+''.join('<tr>'+''.join('<td>'+mask(c) for c in r) for r in R)+'</table>'
fc=Counter(x[2] for x in F);nd=Counter(c for r in rows for _,c in r[3])
out='<!doctype html><meta charset=utf-8><title>Build comparison</title><style>body{font:15px system-ui;margin:24px;max-width:1300px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:6px 9px;text-align:left;vertical-align:top;overflow-wrap:anywhere}</style><h1>New build compared with build 418</h1>'
out+=tb(['Result','Count'],[[k,str(v)] for k,v in [('Screens with the same text',cnt['same text']),('Screens with changed text',cnt['changed']),('Screens with no text to compare',cnt['no text to compare']),('Screens captured before but not now',len(miss)),('Screens that are new',len(extra)),('Deck text changes',len(DC))]+[('Old findings: '+k,v) for k,v in fc.items()]+[('New text: '+k,v) for k,v in nd.items()]])
out+='<h2>Changed screens</h2>'+tb(['Language','Screen','Text removed','Text added, and deck check'],[[lg,e(s['id']+' '+s['name']),'<br>'.join(map(e,g)),'<br>'.join(e(t)+' <i>('+c+')</i>' for t,c in d)] for lg,s,g,d in rows])
out+='<h2>Old findings</h2>'+tb(['Number','Finding in build 418','Now'],[[n,e(t),s] for n,t,s in F])
out+='<h2>Captured before but not now</h2>'+tb(['Language','Screen'],[[l,e(s['id']+' '+s['name'])] for l,s in miss])+'<h2>New screens</h2>'+tb(['Language','Screen'],[[l,e(s['id']+' '+s['name'])] for l,s in extra])
out+='<h2>Deck text changes</h2>'+tb(['Deck screen','Language','Before','Now'],[[e(x) for x in r] for r in DC])
os.makedirs(os.path.dirname(os.path.abspath(A.out)),exist_ok=True);open(A.out,'w').write(out)
print(dict(cnt),'missing',len(miss),'new',len(extra),'deck changes',len(DC),dict(fc));print('Wrote',A.out)
