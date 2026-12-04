from ext import *
L=live(); D=deck()
for lg in L: print(lg,len(L[lg]),sum(len(s['txt']) for s in L[lg]),Counter(a for s in L[lg] for a,*_ in s['txt']))
GEN=set()
res={}
for lg in ('en','fr'):
    ex=defaultdict(set);lo=defaultdict(set);rr=[]
    E=[]
    for i,r in enumerate(D):
        for j,e in enumerate(r['elements']):
            v=e.get(lg)
            if not v: continue
            # deck cells may hold alternatives by newline
            for piece in {v,*v.split('\n')}:
                n=norm(piece)
                if len(re.sub(r'\W','',n))<2: continue
                ex[n].add((i,j)); lo[norm(piece,1)].add((i,j))
                q=rx(norm(piece,1))
                if q: rr.append((q,(i,j)))
    lk=list(lo)
    out=[]; cache={}
    for s in L[lg]:
        for a,v,b,c in s['txt']:
            n=norm(v); l=norm(v,1)
            if len(re.sub(r'[\W\d]','',n))<3: continue
            if n not in cache:
                if n in ex: cache[n]=('exact',ex[n],n)
                elif l in lo:
                    k=next(x for x in ex if norm(x,1)==l); cache[n]=('case',lo[l],k)
                else:
                    h={ij for q,ij in rr if q.match(l)}
                    if h:
                        cache[n]=('dyn',h,'')
                    else:
                        best=difflib.get_close_matches(l,lk,1,0.8) if 6<len(l)<400 else []
                        cache[n]=('near',lo[best[0]],best[0]) if best else ('none',set(),'')
            out.append((s['id'],a,v,n)+cache[n])
    res[lg]=out
    print(lg,Counter(o[4] for o in out)); u={o[3]:o[4] for o in out}; print(' uniq',Counter(u.values()))
import pickle; pickle.dump((L,D,res),open('m.pkl','wb'))
