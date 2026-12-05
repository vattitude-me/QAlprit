from ext import *
import pickle,math; L,D,res=pickle.load(open('m.pkl','rb'))
# allowed flows per deck (by flow-name regex); None = never
AL={'Account closure':None,'Account home':'Login|Accounts|Spaces|Help|Open|Gap run: (transactions|open)','Additional copy':'Login|Onb|Business onb','Alias registration':'Autodep','ATF and hold policy':'Cheque|Notif|Accounts','ATT and Bill 64':'Onb|Notif','Bill payment':'ill payment|Transfer checks|Recip|move money','Business onboarding':'Business onb','Cheque and draft acceptance':'Cheque','Community':None,'Customer service':'Help|chat|help and support','Dashboard and app additions':'Login|Accounts|Send|Spaces|Open|Notif|Gap run','E-Transfer outbound Autodeposit':'Autodep|Send|Scheduled|Recip|move money','E-Transfer Q&A':'Send|Scheduled|move money','External account linking (Plaid)':'External','External transfer and manual review':'Transfer|Bill|Send|External','IDV':'Onb|Business onb','IDV – Quebec':'Onb','Internal transfer':'ransfer|move money|Gap run: Spaces','Lending origination':'FlexiDraft','Manage card':'Cards','Migration - Cohort 1':None,'Migration - Waitlist':'Onb','Mobile wallet':'Cards','Notifications':'Notif|Profile|profile and settings|help and support','Overdraft':'FlexiDraft|Accounts|Statements|Notif|Gap run: (transactions|statements)','Password reset and re-access':'Login|Profile|profile and settings','Payee creation':'Send|Recip|move money','Personal onboarding – Chequing':'Onb','Secondary account opening':'Open|Gap run: open','SMS, email and push notifications':'Onb|Autodep|Profile','Spaces':'Spaces','Spending insights':'Accounts|spending insights','Statements and documents':'Statements|statements','Transactions':'Accounts|ill|ransfer|Spaces|Gap run: transactions','User and business settings':'Profile|Notif|profile and settings','Void cheque':'Accounts','Updated Business Pre-Application Screens: Overdraft':'Business onb|FlexiDraft'}
LS={}
for lg in L:
    M=defaultdict(dict)
    for sid,a,v,n,k,h,t in res[lg]:
        for ij in h:
            q={'exact':1,'case':.95,'dyn':.9,'near':.7}.get(k,0)
            M[sid][ij]=max(q,M[sid].get(ij,0))
    LS[lg]=M
out={}
for i,r in enumerate(D):
    for lg in L:
        els=[(j,norm(e[lg],1)) for j,e in enumerate(r['elements']) if e.get(lg)]
        df=lambda x:DF[lg].get(x,1)
        if 'DF' not in globals():
            DF={g:Counter(x for rr in D for x in {norm(e.get(g) or '',1) for e in rr['elements']}) for g in L}
        els=[(j,x,(1/df(x)**.5)*min(3,1+len(x)/40)) for j,x in els if len(re.sub(r'[\W\d]','',x))>2]
        tot=sum(w for *_,w in els) or 1
        al=AL[r['deck']]; best=(0,None,0,0)
        if al:
            for s in L[lg]:
                if not re.search(al,s['flow']): continue
                m=LS[lg][s['id']]
                hit=[(j,w,m[(i,j)]) for j,x,w in els if (i,j) in m]
                sc=sum(w*q for _,w,q in hit)/tot
                if sc>best[0]: best=(sc,s['id'],len(hit),len(els), sum(DF[lg][norm(r['elements'][j][lg],1)]<=2 for j,*_ in hit))
        out[(i,lg)]=best
pickle.dump((out,LS,DF,AL),open('cov.pkl','wb'))
NM={lg:{s['id']:s['name'] for s in L[lg]} for lg in L}
for i,r in enumerate(D):
    if AL[r['deck']] is None: continue
    a,b=out[(i,'en')],out[(i,'fr')]
    f=lambda x,lg:'%.2f %s(%d/%d)'%(x[0],(x[1] or '-')[:26]+':'+NM[lg].get(x[1],'')[:24],x[2],x[3])
    print(r['screenId'].replace('personal-onboarding-chequing','POB')[:70],'|',(r['section'] or '')[:20],'|',f(a,'en'),'|',f(b,'fr') )
