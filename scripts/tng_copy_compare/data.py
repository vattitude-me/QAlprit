exec(open('core.py').read())
# ---- concerns
def parse(path,lg):
    sev=None;grp='';C=[];on=True
    for ln in open(path):
        ln=ln.rstrip('\n')
        h=re.match(r'#+ (.*)',ln)
        if h:
            t=h[1]
            if t in('High','Medium','Low'): sev=t
            else: sev=None;grp=t
            continue
        m=re.match(r'([GL]?\d+)\. (.*)',ln)
        if not m or re.search('Not |Fixed',grp): continue
        num,t=m.groups();s=sev
        q=re.match(r'(High|Medium|Low)\. (.*)',t)
        if q: s,t=q.groups()
        if not s: print("skipped, no severity:",num); continue
        refs=[]
        for b in re.findall(r'\[([^\]]+)\]',t):
            for x in re.split(r',\s*',b):
                x=x.strip();r=re.match(r'(\d+[a-z]?) to (\d+)$',x)
                if r: refs+=[str(i) for i in range(int(re.match(r'\d+',r[1])[0]),int(r[2])+1)]
                else: refs.append(x)
        ids=[]
        for x in refs:
            c=[l['id'] for l in L[lg] if l['id']==x] or [l['id'] for l in L[lg] if re.match(re.escape(x)+r'(_|$)',l['id'])]
            ids+=c or []
        C.append(dict(n=lg.upper()+' '+num,lg=lg,sev=s,text=t.strip(),ids=list(dict.fromkeys(ids)),ob='nboarding' in grp or (lg=='fr' and not num.startswith('L'))))
    return C
C=parse(B+'tng-screen-catalog/concerns.md','en')+parse(B+'tng-screen-catalog-fr/concerns.md','fr')
cp=C
# deck check per quoted string
DE={'en':{},'fr':{}};DL={'en':{},'fr':{}}
for r in D:
    for e in r['elements']:
        for lg in DE:
            v=norm(e.get(lg) or '')
            if v:
                DE[lg].setdefault(v,r['screenId']);DL[lg].setdefault(norm(v,True),(v,r['screenId']))
GEN=re.compile(r'^[\W\d]+$')
for c in C:
    ck=[]
    for q in re.findall(r'"([^"]{3,})"',c['text']):
        v=norm(q).rstrip(',')
        if GEN.match(v) or v.endswith('...') or v.startswith('...'): continue
        hit=next((x for x in (v,v.rstrip('.'),v+'.') if x in DE[c['lg']]),None)
        if v in DE[c['lg']]: ck.append((q,'same','',DE[c['lg']][v]))
        elif norm(v,True) in DL[c['lg']]:
            d,s=DL[c['lg']][norm(v,True)]; ck.append((q,'variant',d,s))
        else: ck.append((q,'none','',''))
    c['ck']=ck[:8]
    t=c['text'].lower()
    c['owner']='App build'
    if re.search(r'screen reader|accessib',t): c['owner']='Accessibility'
    elif c['lg']=='fr' and re.search(r'english|should be "|accent|missing a space|no full stop|names?:|"[^"]*" in the|mixed|adresse',t): c['owner']='Translation and copy'
    elif re.search(r'title case|full stop|capital|spell|typo|hyphen|vs "|wording|reads|quotes|comma|says "|titled|stray space|space',t): c['owner']='Copy'
# ---- wording differences
W=r'''
en|High|If so, you're talking to a scammer. Cancel this payment and call us now at 1?866?580?6249|If so, you may be talking to a scammer. Cancel this payment and call us now at 1-866-580-6249|external-transfer-and-manual-review/013|56_payee_continue|The phone number is broken and the warning is stronger than approved.
en|Medium|This could delay our cheque being deposited.|...your cheque...|cheque-and-draft-acceptance/018|321_cheque_take_photos 423_cheque_retry|Typo.
en|Medium|Enter a valid Description.|Invalid description.|internal-transfer/010|27_send_empty|Different message.
en|Medium|Balances above $0.00 and Balances below $0.00|Balance above $0 and Balance below $0|overdraft/018|343_interest_rates ob_013_see_info|Different label and amount format.
en|Medium|Please provide a valid email address.|Provide a valid email address.|payee-creation/014|74_alias_empty 75_alias_invalid|The closest approved text is in another deck.
en|Medium|Start a new conversation|Start new conversation|customer-service/016|400_support|Different wording.
en|Medium|Licences|App licences|statements-and-documents/003|344_app_licences|The menu and the page title differ.
en|Medium|Your Personal Income|Personal income|personal-onboarding-chequing/069|179_user_settings|Different label.
en|Medium|Stay still, photo will be taken automatically|Hold still (closest text)|idv/029|ob_168_action_bar_root|The full sentence is not in the deck.
en|Medium|Send transfer (Transfer own accounts review)|Send Transfer|internal-transfer/013|46_transfer_review|Capital letter. The e-Transfer review uses the other spelling.
en|Low|Bill Payment|Bill payment|transactions/024|336_txn_detail|Capital letter. Seen on 12 screens.
en|Low|Move money (screen title)|Move Money|dashboard-and-app-additions/003|312_move_money|Capital letter. The deck text is the tab label.
en|Low|New Account|New account|secondary-account-opening/001|306_open_account|Capital letter.
en|Low|It takes just a few minutes.|It takes just a few minutes|secondary-account-opening/001|306_open_account|Extra full stop.
en|Low|CDIC Brochure|CDIC brochure|personal-onboarding-chequing/070|342_legal_docs|Capital letter.
en|Low|Notification History|Notification history|notifications/002|235_inbox|Capital letter.
en|Low|Privacy Settings|Privacy settings|att-and-bill-64/001|180_user_settings2 181_user_settings3 ob_003a_privacy_consent|Capital letter.
en|Low|Send Money|Send money|e-transfer-outbound-autodeposit/002|65_recipients|Capital letter.
en|Low|Delete payee|Delete Payee|bill-payment/004|67_recipient_menu|Capital letter.
en|Low|EDIT|Edit|internal-transfer/028|124_bill_sched_detail 132_after_edit_done|All capitals.
en|Low|SHARE|Share|void-cheque/001|31_send_done 63_bill_done|All capitals.
en|Low|Or use an address we already have|The same with a full stop|personal-onboarding-chequing/036|ob_066_confirm|Missing full stop.
en|Low|Additional details (optional), optional|Additional details (optional)|user-and-business-settings/022|200_manual_address 201_manual_empty 202_postal_invalid|The screen reader label repeats "optional".
fr|Medium|Planifer|Planifier|bill-payment/027|164|Typo.
fr|Medium|en mouvementavec votre pièce d'identité|en mouvement avec...|idv/023|ob_127_action_bar_root|Missing space.
fr|Medium|chiffrées|cryptées|idv/010|ob_114_continuer|Different word.
fr|Medium|Présentez le verso...|Affichez le verso...|idv/017|ob_122|Different word.
fr|Medium|Annuler le transfert programmé|Annuler le transfert|internal-transfer/029|123 125|Different wording.
fr|Medium|Brochure SADC|Brochure de la SADC|personal-onboarding-chequing/070|024|Different wording.
fr|Medium|Fonds retenus|Fonds en retenue|account-home/003|015|Different wording.
fr|Medium|Les intérêts sont calculés sur la base de votre solde de fin de journée, hors opérations en attente.|Les intérêts sont calculés chaque jour selon le solde de fin de journée de votre compte. (plus one more sentence)|overdraft/018|025|The whole explanation differs.
fr|Medium|Soldes supérieurs à 0,00 $ and Soldes inférieurs à 0,00 $|Solde supérieur à 0 $ and Solde inférieur à 0 $|overdraft/018|025|Plural label and amount format.
fr|Medium|Paiement de factures|Paiement de facture|transactions/024|011_txn_detail|Plural. Seen on 10 screens.
fr|Medium|Particuliers|Particulier|secondary-account-opening/001|320|Plural.
fr|Medium|Votre revenu personnel|Revenu personnel|user-and-business-settings/031|240 271|Different label.
fr|Medium|Commencer une nouvelle conversation|Lancer une nouvelle conversation|customer-service/016|299 315|Different word.
fr|Medium|Ne bougez pas, la photo sera prise automatiquement|Ne bougez pas (closest text)|idv/029|ob_128_action_bar_root|The full sentence is not in the deck.
fr|Low|Utilisé pour la dernière fois le Aujourd'hui|...aujourd'hui|password-reset-and-re-access/029|261|Capital letter, and "le" should go.
fr|Low|AIDE|Aide|idv/010|ob_114_continuer|All capitals.
fr|Low|MODIFIER|Modifier|internal-transfer/028|161 165b|All capitals.
fr|Low|PARTAGER|Partager|void-cheque/001|053 145|All capitals.
fr|Low|Vous n'avez aucun paiement planifié.|The same without a full stop|internal-transfer/026|127 171|Extra full stop.
fr|Low|Il est placé...|il est placé...|cheque-and-draft-acceptance/018|183 198|Capital letter in the middle of a list.
fr|Low|Enlevez vos lunettes..., Évitez les reflets..., and three more tips|The same with a full stop|idv/010|ob_112 ob_128_action_bar_root ob_086_confirm_details|Missing full stops on five strings.
fr|Low|...répond à vos besoins:|...répond à vos besoins :|secondary-account-opening/005|325|Missing space before the colon.
fr|Low|(facultatif), facultatif|(facultatif)|user-and-business-settings/022|253|The screen reader label repeats "facultatif".
fr|High|Savings Account (shown in English)|Compte d'épargne|account-home/001|030_savings|English on a French screen. Seen on 29 screens.
fr|High|Number of payments (shown in English)|Nombre de paiements|spaces/038|209 210|English on a French screen.
fr|High|Cancelled (shown in English)|Annulée|transactions/001|206 207 209|English on a French screen. The approved French comes from a transaction label, so copy should confirm.
fr|High|Business (shown in English)|Affaires|personal-onboarding-chequing/006|320 ob_038|English on a French screen.
'''
WD=[]
for ln in W.strip().splitlines():
    lg,sev,app,dk,k,ids,note=ln.split('|');x=[]
    for i in ids.split():
        x+=[l['id'] for l in L[lg] if l['id']==i] or [l['id'] for l in L[lg] if re.match(re.escape(i)+'(_|$)',l['id'])]
    WD.append(dict(lg=lg,sev=sev,app=app,deck=dk,k=k,ids=x,raw=ids,note=note))
# --- statuses
SE={'Low':1,'Medium':2,'High':3}
issues=defaultdict(list)
for c in C:
    for i in c['ids']: issues[(c['lg'],i)].append((c['sev'],c['n']))
wk=defaultdict(list)
for n,w in enumerate(WD):
    w['n']='W%d'%(n+1); wk[(w['lg'],w['k'])].append((w['sev'],w['n']))
    for i in w['ids']:issues[(w['lg'],i)].append((w['sev'],w['n']))
for s in I:
    s['st']={}
    for lg in('en','fr'):
        if not s['ex'] or lg not in s['ex'][0]: s['st'][lg]=('no',[]);continue
        sc,lid=s['live'][lg]
        iss=list(wk[(lg,s['k'])])+ (issues[(lg,lid)] if lid and sc>=.5 else [])
        if s['ex'][1]=='!' : iss.append(('Medium','text differs from deck'))
        if s['ex'][1]=='f' and lg=='fr': iss.append(('Medium','text differs from deck'))
        iss=list(dict.fromkeys(iss));m=max([SE[x[0]] for x in iss] or [0])
        s['st'][lg]=(('pass','minor','fail','fail')[m],[x[1] for x in iss])
    o=[s['st'][l][0] for l in('en','fr')]
    s['any']='fail' if 'fail' in o else 'minor' if 'minor' in o else 'pass' if 'pass' in o else 'blocked' if s['why'].startswith(('Blocked','Waiting')) else 'missed'
