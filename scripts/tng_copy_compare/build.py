exec(open('data.py').read())
name={lg:{l['id']:l['name'] for l in L[lg]} for lg in L}
for c in C:
    if c['ck'] and all(k[1]=='same' for k in c['ck']): c['owner']='Copy deck'
ids=lambda lg,x:[[i,name[lg].get(i,'')] for i in x]
AV=[s for s in I if s['ex'] or s['why'] in('No known blocker','Short-lived screen')]
def cnt(f): 
    c=Counter(f(s) for s in I); return {k:c.get(k,0) for k in('pass','minor','fail','blocked','missed')}
tot=cnt(lambda s:s['any'])
def one(lg):
    def f(s):
        x=s['st'][lg][0]
        return x if x!='no' else ('blocked' if not s['ex'] and s['why'].startswith('Blocked') else 'missed')
    return cnt(f)
decks=[]
for d in dict.fromkeys(s['deck'] for s in I):
    x=[s for s in I if s['deck']==d]; c=Counter(s['any'] for s in x)
    decks.append(dict(d=d,n=len(x),**{k:c.get(k,0) for k in('pass','minor','fail','blocked','missed')}))
flows=[]
for d,sec in dict.fromkeys((s['deck'],s['sec']) for s in I):
    x=[s for s in I if (s['deck'],s['sec'])==(d,sec)];e=sum(1 for s in x if s['ex']);c=Counter(s['any'] for s in x)
    st='Complete' if e==len(x) else 'Partly run' if e else 'Blocked' if c['blocked']==len(x) else 'Not run'
    y=Counter(s['why'] for s in x if not s['ex'])
    flows.append(dict(d=d,s=sec or '(no section name)',n=len(x),e=e,p=c['pass']+c['minor'],f=c['fail'],st=st,why=', '.join('%s (%d)'%k for k in y.most_common())))
APPF=[('Login','Completed',''),('Accounts and transactions','Completed',''),('Statements and documents','Completed',''),('Send money','Completed',''),('Manage recipients','Completed',''),
('Autodeposit','Partly','The email verification step was not finished. French also showed a duplicate and a "try again later" message.'),('External accounts','Blocked','It needs a login at another bank.'),('Transfer between own accounts','Completed',''),('Transfer checks','Completed',''),('Scheduled transfer','Completed',''),('Bill payment','Completed',''),
('Scheduled bill payment','Partly','Create, lower and cancel worked. The app refused to raise the amount.'),('Deposit a cheque','Blocked','It needs a real cheque. The app rejected the test photos.'),('Spaces','Completed',''),('Profile settings','Partly','The screens and errors were captured. Saving new details was not run.'),('Notifications, theme and privacy','Completed',''),('Open another account','Partly','Stopped at the product page. In French, tapping Compte d\'épargne did nothing.'),('Help and Support','Completed',''),('Live chat','Partly','The chat opened but no agent answered.'),('Cards','Blocked','The Cards tab never loads.'),('Onboarding for a new customer','Blocked','The ID check failed twice in English and once in French, so the rest could not be reached.'),('Gap run: statements','Completed',''),('Gap run: transactions','Completed',''),('Gap run: spending insights','Completed',''),('Gap run: profile and settings','Partly','Nothing was saved. The phone country list never loaded.'),('Gap run: Spaces','Completed',''),('Gap run: move money','Partly','Stopped before sending or saving.'),('Gap run: help and support','Completed',''),('Gap run: open an account','Partly','Stopped before Submit.'),('Business onboarding','Partly','English only, Business Spending Account. The ID matched, but the screens after it were not captured. French was not run.')]
flow_cat=[f for f in dict.fromkeys(l['flow'] for l in L['en'])]
cc={lg:{f:(sum(1 for l in L[lg] if l['flow']==f and l['kind']=='happy'),sum(1 for l in L[lg] if l['flow']==f and l['kind']!='happy')) for f in dict.fromkeys(l['flow'] for l in L[lg])} for lg in L}
def num(f): return int(re.match(r'(\d+)',f)[1]) if re.match(r'\d',f) else 99
def key2(f): return f
print(flow_cat); print(list(cc['fr']))
MISSED=[('Request money','The app shows no such option.'),('Save a new email, phone or address','The agent safety check stopped the Save tap on the profile email.'),('Close an account','It would close the test account.'),('Wrong passcode in settings','Not tried, to avoid locking the account.'),('Log out','Not captured as a screen.'),('Link another bank (Plaid)','It needs a login at another bank.'),('Log in with fingerprint or face','Not set up on the test phone.'),('Onboarding: Get Notified, SIN entry, foreign tax, "I can\'t find my address"','Not run in this capture.'),('Onboarding: passport or another ID','Only the driver\'s licence was tried.'),('Onboarding: everything after the ID check','The ID check failed.'),('Remaining legal documents and CDIC links','Not opened.'),('Send a chat message','Not captured on build 418.'),('Business onboarding after the ID check, other business products, and French','The capture was stopped after the ID matched.')]
els=[e for r in D for e in r['elements']]
cs=Counter((e.get('copyStatus') or e.get('status') or 'none') for e in els)
print(cs, list(els[0]))
mfr=sum(1 for e in els if e.get('en') and not e.get('fr')); nen=sum(1 for e in els if e.get('en'))
dq=[]
P=dict(tot=tot,en=one('en'),fr=one('fr'),n=len(I),act=len(S),ptr=len(S)-len(I),av=len(AV),ex=sum(1 for s in I if s['ex']),
 avx=sum(1 for s in AV if s['ex']),decks=decks,flows=flows,why=Counter(s['why'] for s in I if not s['ex']).most_common(),
 ptrs=[[s['id'],s['deck'],s['scr'],s['why']] for s in S if not s['scope']],
 scr=[[s['k'],s['deck'],s['sec'],s['scr'],s['any'],s['st']['en'][0],s['st']['fr'][0],s.get('why',''),s['st']['en'][1],s['st']['fr'][1],(s['live'].get('en',(0,''))[1] if s['ex'] and s['live'].get('en',(0,))[0]>=.5 else '') or '',(s['live'].get('fr',(0,''))[1] if s['ex'] and s['live'].get('fr',(0,))[0]>=.5 else '') or ''] for s in I],
 C=[[c['n'],c['lg'],c['sev'],c['text'],ids(c['lg'],c['ids']),c['owner'],c['ck'],c['ob']] for c in C],
 W=[[w['n'],w['lg'],w['sev'],w['app'],w['deck'],w['k'],ids(w['lg'],w['ids']),w['note']] for w in WD],
 appf=[[a,b,n] for a,b,n in APPF],missed=MISSED,
 cat={lg:[[l['id'],re.sub(r'^\d+\. ','',l['flow']),l['kind'],l['num'],l['name'],l['note']] for l in L[lg]] for lg in L},
 mfr=mfr,nen=nen,cs=dict(cs))
# counts by flow number
for i,a in enumerate(P['appf']):
    for lg in('en','fr'):
        a.append(list(cc[lg].values())[0:0] or [0,0])
N2={lg:{num(f):v for f,v in cc[lg].items()} for lg in cc}
import json
json.dump(P,open('p.json','w'),ensure_ascii=False)
print(P['n'],P['ex'],P['av'],P['avx'],tot,P['en'],P['fr'],mfr,nen,Counter(f['st'] for f in flows),Counter((c['lg'],c['owner']) for c in C))
print(N2)
