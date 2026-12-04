exec(open('build.py').read())
fr2=lambda i:{17:19,18:17,19:18}.get(i,i)
P['appf']=[[a,b,n,list(N2['en'][i+1]),list(N2['fr'].get(fr2(i+1),(0,0)))] for i,(a,b,n) in enumerate(APPF)]
P['mfr']=sum(1 for e in els if e.get('en') and not e.get('fr') and len(re.findall(r'[A-Za-z]',PH.sub('',e['en'])))>=4)
P['nen']=sum(1 for e in els if e.get('en') and len(re.findall(r'[A-Za-z]',PH.sub('',e['en'])))>=4)
P['ND']=[['en','EN_ERR_EA_2547','A raw code on the Savings Account page.'],['en','Please enter amount','Shown when the amount is zero or empty.'],['en','Please enter payment reference','Shown on a field named Description.'],['en',"Shouldn't be empty",'Spaces.'],['en','Invalid display name.','Shown under Account number.'],['en','Invalid day, Invalid month','Onboarding date of birth.'],['en','Not enough funds','Spaces.'],['en','Set an amount below $100,000, Set an amount above $0','Low balance warning.'],['en','Review transfer, Confirm transfer','Buttons.'],['en','Past transfers','Scheduled transfers.'],['en','Blur present','Photo check in onboarding.'],['en','Chat bot placeholder messages','Live chat.'],['en',"We'd love your feedback.",'Survey banner.'],['en',"We couldn't save your details.",'Onboarding.'],['en','You need to enter 6 digits','Security code.'],['en','Current (CAD)','Spaces transaction.'],['en','This chat has ended.','Live chat.'],['en','Copyright © 20xx','Licences.'],['fr','FR_ERR_EA_2547',"A raw code on the Compte d'épargne page."],['fr','Current (CAD)','English on a French screen.'],['fr','Suspected Activity','English inbox item.'],['fr','Consent to Electronic Delivery of Documents','English document title.'],['fr','TBC','Placeholder on the legal documents page.'],['fr','Chat with ...','English in the chat history.'],['fr','Help topics and articles','English on French screens.']]
P['date']='December 3, 2026'

# ---- screenshots and proof
import base64,io
from PIL import Image
CD={'en':'tng-screen-catalog','fr':'tng-screen-catalog-fr'}
IMG={};SZ={}
for lg in CD:
    for s in L[lg]:
        im=Image.open(B+CD[lg]+'/img/'+s['id']+'.jpg').convert('RGB');SZ[lg,s['id']]=im.size
        w=480 if im.width<im.height else 900
        im=im.resize((w,round(im.height*w/im.width)),Image.LANCZOS);o=io.BytesIO();im.save(o,'WEBP',quality=55,method=6)
        IMG[lg+'/'+s['id']]='data:image/webp;base64,'+base64.b64encode(o.getvalue()).decode()
BY={lg:{s['id']:s for s in L[lg]} for lg in L}
def box(lg,i,b):
    W_,H_=SZ[lg,i];n=list(map(int,re.findall(r'-?\d+',b or '')))
    if len(n)!=4: return None
    x1,y1,x2,y2=max(0,n[0]),max(0,n[1]),min(W_,n[2]),min(H_,n[3])
    return [round(v,4) for v in (x1/W_,y1/H_,(x2-x1)/W_,(y2-y1)/H_)] if x2>x1 and y2>y1 else None
def find(lg,i,q):
    """boxes of the smallest screen elements holding the text q. None means not found, [] found without a position"""
    k=norm(q,True).strip('. ');hit=[]
    if len(k)<2: return None
    pat=re.compile((r'(?<!\w)' if k[0].isalnum() else '')+re.escape(k)+(r'(?!\w)' if k[-1].isalnum() else ''))
    for a,v,b,c in BY[lg][i]['txt']:
        n=norm(v,True)
        if pat.search(n): hit.append((len(n),box(lg,i,b)))
    if not hit: return None
    m=min(h[0] for h in hit);r=[]
    for h in hit:
        if h[0]==m and h[1] and h[1] not in r: r.append(h[1])
    return r[:4]
def proof(lg,qs,idl):
    pr={}
    for i in idl:
        x=[]
        for q in qs:
            f=find(lg,i,q)
            if f is not None: x.append([q,f])
        pr[i]=x
    return pr
QT=lambda t:list(dict.fromkeys(re.findall(r'"([^"]{2,})"',t)))
added=0
FIXID={'EN 83':['ob_046_continue'],'FR L5':['024_legal_docs'],'FR L7':['080_alias_submitted']}
# a person looked at these images, because the saved screen data could not settle them
EYE={'EN 1':'The banner is on the image.','EN 10':'The image shows the chat open at 20:17.','EN 12':'The image shows the HTML tag in the chat message.','EN 69':'The image shows the two lines. The extra space is only in the screen data.','EN 93':'The image shows "Tangerine Business" in the camera prompt.','FR 8':'The image shows "Affaires Tangerine" in the camera prompt.','FR 13':'The image shows the cut off button.','FR L43':'The image shows "Affaires Tangerine" in the password prompt.'}
WRONG={'FR L47':'The image shows "Personnel" and "Professionnel", which is French. This finding is wrong. It does not change any percentage.'}
for row in P['C']:
    lg,qs=row[1],QT(row[3])
    row.append(0)
    if row[0] in FIXID: row[4]=[[i,name[lg][i]] for i in FIXID[row[0]]]
    if not row[4] and qs:
        h=[s['id'] for s in L[lg] if any(find(lg,s['id'],q) is not None for q in qs if len(q)>3)][:8]
        row[4]=[[i,name[lg][i]] for i in h]; row[8]=1 if h else 0; added+=bool(h)
    pr=proof(lg,qs,[i for i,_ in row[4]])
    if row[0] in WRONG: pr={}
    sx='wrong' if row[0] in WRONG else 'eye' if row[0] in EYE else 'text' if any(pr.values()) else 'look' if row[4] else 'none'
    row+=[qs,pr,sx,WRONG.get(row[0]) or EYE.get(row[0],'')]
for row in P['W']:
    lg=row[1];qs=[re.sub(r'\s*\((?:shown in English|screen title|Transfer own accounts review)\)','',row[3])]
    qs=[y.strip(' .') if '...' in y else y for q in qs for y in re.split(r' and (?=Balances|Soldes)|\.\.\.,? (?=É)|, and three more tips|\(facultatif\), |, (?=optional)',q) if y.strip(' .')]
    pr=proof(lg,qs,[i for i,_ in row[6]]); row+=[qs,pr,'text' if any(pr.values()) else 'look',''+'']
print('images',len(IMG),'MB',sum(map(len,IMG.values()))/1e6,'linked by text',added)
print('C proof',Counter(r[11] for r in P['C']),'W proof',Counter(r[10] for r in P['W']))
for r in P['C']:
    if r[11] in('none','wrong'): print(' ',r[0],r[11],r[3][:150],[i for i,_ in r[4]][:3])
for r in P['W']:
    if r[10]!='text': print(' ',r[0],r[8],[i for i,_ in r[6]][:3])

j=re.sub(os.environ.get('TNG_MASK_NAMES') or r'(?!x)x','[name]',json.dumps(P,ensure_ascii=False)).replace('</','<\\/')
open(os.environ.get('TNG_OUT','report-rebuilt.html'),'w').write(open('t.html').read().replace('/*DATA*/',j).replace('/*IMG*/',json.dumps(IMG)))
print(P['mfr'],P['nen'],len(j))
