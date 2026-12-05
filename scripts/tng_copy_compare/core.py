import pickle,re,sys
exec(open('ext.py').read())
L,D,res=pickle.load(open('m.pkl','rb'));out,LS,DF,AL=pickle.load(open('cov.pkl','rb'))
M={'account-home':'B 001 002 003 005 008 010 011 012','alias-registration':'B 001 002 008 013 014! 015! 016;F 009 010 011! 020','att-and-bill-64':'B 001 003',
'bill-payment':'B 002 004 005 010 011 013 023 024 026 027 031 032;F 003 006 012 021;E 014! 030','cheque-and-draft-acceptance':'B 002 003 005 010 012 013 015 018 019 027;F 016 017',
'customer-service':'B 004 010 012 013 014 015 016 017 019 021 023! 025 026! 027 032 040;F 011 020 041','dashboard-and-app-additions':'B 001 003 004 005 007 018',
'e-transfer-outbound-autodeposit':'B 002 009! 019 020 022 023;F 012 013! 024','e-transfer-qa':'B 003 005 006 033','external-account-linking-plaid':'B 004;F 009',
'idv':'B 001 002 005 008 010 013 014 016 017 020 022 023 032 041 055!;F 031!','internal-transfer':'B 002 005 009 010! 011! 012 013 016 017 019 020 021 024 025 027 028 029 032;E 022 023',
'notifications':'B 001 002 005 006 008 011!','overdraft':'B 011 018','password-reset-and-re-access':'F 031 032 034','payee-creation':'B 001 002;F 004 005 007;E 006',
'personal-onboarding-chequing':'B 001 002 004 006 013 014 017 020 022 025 026 027 028 029 030 031 032 033 035 036 039 040 041 043 046 047 050;E 042 048','secondary-account-opening':'B 001 002 005',
'spaces':'B 002 006 008 011 012 013 015 016 020 023 028 031 032 036 038f 040 049;F 039!;E 018! 030!','spending-insights':'B 002 004','statements-and-documents':'B 003 004 015 018;F 014','transactions':'B 019',
'user-and-business-settings':'B 002 005 011 015 017 031! 040 041 048 052 055 056;F 012 043 049','void-cheque':'B 001'}
EX={}
for d,s in M.items():
    for part in s.split(';'):
        k,*ids=part.split()
        for i in ids:
            m=re.match(r'(\d+)([!f]?)',i); EX[d+'/'+m[1]]=({'B':('en','fr'),'E':('en',),'F':('fr',)}[k],m[2])
NEWEX={'bill-payment/006':'E','bill-payment/025':'B','business-onboarding/003':'E','business-onboarding/008':'E','business-onboarding/009':'E','business-onboarding/010':'E','business-onboarding/012':'E','business-onboarding/013':'E','business-onboarding/014':'E',
'payee-creation/004':'E','payee-creation/010':'B','payee-creation/016':'B','payee-creation/019':'B','secondary-account-opening/006':'E','secondary-account-opening/009':'E',
'spaces/004':'B','spaces/005':'B','spaces/014':'B','spaces/026':'B','spaces/027':'B','spending-insights/005':'B','spending-insights/008':'B',
'statements-and-documents/006':'B','statements-and-documents/011':'B','statements-and-documents/012':'B','transactions/004':'B','transactions/007':'B','transactions/018':'B','transactions/025':'B',
'user-and-business-settings/001':'E','user-and-business-settings/022':'E','user-and-business-settings/025':'E','user-and-business-settings/026':'B','user-and-business-settings/032':'E','user-and-business-settings/033':'E','user-and-business-settings/034':'E','user-and-business-settings/035':'E','user-and-business-settings/036':'B'}
# Build 420 gap run (2026-12-04), from results/tng-capture-420/COVERAGE.md
NEWEX.update({'customer-service/033':'E','dashboard-and-app-additions/017':'E','e-transfer-outbound-autodeposit/003':'E','e-transfer-outbound-autodeposit/004':'E','e-transfer-outbound-autodeposit/010':'E','e-transfer-outbound-autodeposit/018':'E','e-transfer-outbound-autodeposit/029':'E','external-account-linking-plaid/003':'E','external-account-linking-plaid/005':'E','external-account-linking-plaid/008':'E','external-transfer-and-manual-review/009':'E','external-transfer-and-manual-review/012':'E','lending-origination/003':'E','lending-origination/007':'E','lending-origination/008':'E','lending-origination/012':'E','lending-origination/014':'E','lending-origination/016':'E','lending-origination/018':'E','lending-origination/021':'E','manage-card/034':'E','manage-card/036':'E','manage-card/037':'E','manage-card/045':'E','manage-card/046':'E','manage-card/049':'E','manage-card/050':'E','manage-card/055':'E','manage-card/056':'E','manage-card/057':'E','manage-card/062':'E','manage-card/068':'E','overdraft/001':'E','overdraft/002':'E','overdraft/003':'E','overdraft/007':'E','overdraft/012':'E','overdraft/013':'E','overdraft/015':'E','overdraft/021':'E','overdraft/022':'E','overdraft/023':'E','overdraft/028':'E','payee-creation/018':'E','spaces/017':'E','spaces/035':'E','spaces/037':'E','spaces/041':'E','spaces/044':'E','spaces/045':'E','spaces/046':'E','updated-business-pre-application-screens-overdraft/002':'E','updated-business-pre-application-screens-overdraft/003':'E','user-and-business-settings/004':'E','user-and-business-settings/029':'E','user-and-business-settings/053':'E','user-and-business-settings/059':'E'})
# Build 420 onboarding (2026-12-05), from results/tng-onboarding-420/COVERAGE.md
NEWEX.update({'business-onboarding/001':'E','business-onboarding/004':'E','business-onboarding/020':'E','business-onboarding/046':'E','business-onboarding/047':'E','business-onboarding/048':'E','business-onboarding/049':'E','business-onboarding/051':'E','business-onboarding/052':'E','business-onboarding/053':'E','business-onboarding/055':'E','business-onboarding/056':'E','business-onboarding/057':'E','business-onboarding/058':'E','business-onboarding/059':'E','business-onboarding/060':'E','business-onboarding/061':'E','business-onboarding/066':'E','business-onboarding/067':'E','business-onboarding/068':'E','business-onboarding/069':'E','business-onboarding/070':'E','business-onboarding/071':'E','business-onboarding/073':'E','business-onboarding/074':'E','business-onboarding/076':'E','business-onboarding/080':'E','business-onboarding/081':'E','business-onboarding/083':'E','business-onboarding/084':'E','business-onboarding/086':'E','business-onboarding/088':'E','business-onboarding/089':'E','business-onboarding/090':'E','business-onboarding/092':'E','business-onboarding/093':'E','business-onboarding/094':'E','business-onboarding/095':'E','idv/003':'E','idv/006':'E','idv/009':'E','idv/011':'E','idv/012':'E','idv/015':'E','idv/021':'E','idv/025':'E','idv/026':'E','idv/027':'E','idv/028':'E','idv/030':'E','idv/033':'E','idv/034':'E','idv/037':'E','idv/038':'E','idv/042':'E','idv/043':'E','idv/044':'E','idv/047':'E','idv/052':'E','idv/056':'E','idv/057':'E','idv/059':'E','idv/065':'E','idv/068':'E','idv-quebec/002':'E','idv-quebec/003':'E','idv-quebec/004':'E','idv-quebec/005':'E','idv-quebec/007':'E','idv-quebec/008':'E','idv-quebec/009':'E','idv-quebec/013':'E','idv-quebec/017':'E','idv-quebec/019':'E','idv-quebec/025':'E','idv-quebec/028':'E','idv-quebec/029':'E','idv-quebec/030':'E','idv-quebec/031':'E','idv-quebec/032':'E','idv-quebec/033':'E','idv-quebec/034':'E','idv-quebec/035':'E','idv-quebec/036':'E','idv-quebec/037':'E','idv-quebec/038':'E','personal-onboarding-chequing/007':'E','personal-onboarding-chequing/018':'E','personal-onboarding-chequing/019':'E','personal-onboarding-chequing/034':'E','personal-onboarding-chequing/038':'E','personal-onboarding-chequing/044':'E','personal-onboarding-chequing/051':'E','personal-onboarding-chequing/052':'E','personal-onboarding-chequing/061':'E','personal-onboarding-chequing/062':'E','personal-onboarding-chequing/063':'E','personal-onboarding-chequing/064':'E','personal-onboarding-chequing/065':'E','personal-onboarding-chequing/067':'E','personal-onboarding-chequing/070':'E','personal-onboarding-chequing/073':'E','personal-onboarding-chequing/080':'E','personal-onboarding-chequing/087':'E','personal-onboarding-chequing/088':'E','personal-onboarding-chequing/092':'E'})
for k,c in NEWEX.items():
    lg={'B':('en','fr'),'E':('en',),'F':('fr',)}[c]; o=EX.get(k)
    EX[k]=(tuple(dict.fromkeys((o[0] if o else ())+lg)),o[1] if o else '')
def key(sid): return re.match(r'[^/]+/\d+',sid)[0]
PTR=re.compile(r'lives? in|moved to|same as|removed|not in prod',re.I)
BUS={'business-onboarding','additional-copy','updated-business-pre-application-screens-overdraft'}
def reason(r):
    p,n=key(r['screenId']).split('/');n=int(n);t=(r['section']+' '+r['screen']).lower()
    if p=='sms-email-and-push-notifications' or re.search(r'\b(email|sms|push)\b.*(notification|template)',t): return 'Outside the app'
    # Updated 2026-12-05 for build 420: Cards load, the ID check passes, FlexiDraft and Plaid are set up.
    if p=='business-onboarding': return 'Waiting: business application approval or a registered business'
    if p=='personal-onboarding-chequing' and n>=70: return 'Waiting: personal application approval'
    if p in BUS or re.search(r'\bbusiness\b|signatory|multi-profile|beneficial owner',t) or (p=='user-and-business-settings' and n>=57): return 'Needs a business profile'
    if p=='idv-quebec' or 'quebec' in t: return 'Needs a Quebec video error or outcome'
    if p in('manage-card','mobile-wallet'): return 'Needs a card state or a mobile wallet'
    if p=='idv' or p=='personal-onboarding-chequing': return 'Needs a forced ID, selfie or onboarding error'
    if p=='transactions' and 36<=n<=57: return 'Not in the Android app'
    if p.startswith('migration'): return 'Needs a migrated or waitlisted customer'
    if p=='lending-origination' or p=='overdraft': return 'Needs FlexiDraft in use or a lending offer'
    if p=='external-account-linking-plaid' or p.startswith('external-transfer'): return 'Needs a Plaid error or a manual review'
    if p=='accountclosure': return 'Destructive: closes the account'
    if p=='cheque-and-draft-acceptance' or p=='atf-and-hold-policy': return 'Needs a real cheque deposit'
    if p=='customer-service' and n==24: return 'Blocked: no agent joined the chat'
    if re.search(r'\bios\b|face id|apple',t): return 'iOS only'
    if re.search(r'loading|processing|submitting|updating|checking|spinner|success',t): return 'Short-lived screen'
    if re.search(r'error|fail|limit|outage|unexpected|unavailable|locked|too many|unable|went wrong|not found|insufficient|exceed|declin|reject|invalid|incorrect|timeout|timed out|expired',t): return 'Needs a forced error or limit'
    if re.search(r'force update|sanctioned|offline|no accounts|out of scope|call status|no transactions|forbearance|unverified email|frozen|restricted|dormant|deceased|dispute|suspicious|suspend',t): return 'Needs a special account state'
    if p=='password-reset-and-re-access': return 'Changes the test login or device'
    return 'No known blocker'
EXCL={'Needs a special account state':'special account state','Needs a migrated or waitlisted customer':'migration customer',
'Outside the app':'SMS, email or push, outside the app','Destructive: closes the account':'account closure'}
# Checked by hand 2026-12-05: deck screen -> the catalog screen that shows it. The app copy often
# differs from the deck here, which is why the text match alone missed them.
MANUAL={'e-transfer-outbound-autodeposit/015':'b420_etransfer_sched_011_review_sched','e-transfer-outbound-autodeposit/016':'b420_etransfer_sched_012_scheduling',
'e-transfer-outbound-autodeposit/017':'b420_etransfer_sched_013_scheduled','e-transfer-outbound-autodeposit/021':'b420_etransfer_sched_016_scheduled_main',
'e-transfer-outbound-autodeposit/025':'b420_etransfer_sched_018_edit_payment','e-transfer-outbound-autodeposit/026':'b420_etransfer_sched_020_after_continue',
'e-transfer-outbound-autodeposit/027':'b420_etransfer_sched_021_updating','e-transfer-outbound-autodeposit/028':'b420_etransfer_sched_022_updated',
'e-transfer-qa/018':'b420_etransfer_sched_020_after_continue','e-transfer-qa/032':'b420_etransfer_sched_024_cancel_prompt','e-transfer-qa/035':'b420_etransfer_sched_027_cancelled',
'payee-creation/008':'b420_payees2_003_contact_menu','payee-creation/009':'b420_payees2_003_contact_menu','payee-creation/011':'b420_payees2_015_add_phone',
'payee-creation/013':'b420_payees2_020_add_email','payee-creation/017':'b420_etransfer_sched_026_password_sheet','alias-registration/006':'o420_onboarding_en_271_continue',
'password-reset-and-re-access/038':'b420_pw_reset_003_forgot_sheet','overdraft/009':'b420_overdraft_010_flexidraft','manage-card/016':'b420_cards_001_cards',
'password-reset-and-re-access/029':'b420_settings2_034_devices','personal-onboarding-chequing/069':'o420_onboarding_en_264_income_filled','personal-onboarding-chequing/005':'ob_010_choose_account',
'user-and-business-settings/067':'196_mailing_address','user-and-business-settings/020':'551_home_address','business-onboarding/085':'o420_business_en_249_continue',
'business-onboarding/002':'807_biz_choose_account_lower','lending-origination/009':'b420_overdraft_028_after_sin','personal-onboarding-chequing/054':'o420_onboarding_en_224_idv_013_continue_submitbutton'}
for k in MANUAL: EX.setdefault(k,(('en',),''))
# Added 2026-12-05: the unified catalog (builds 418 and 420, every capture) counts on its own.
# A deck screen not in the hand map counts as run in a language when its best catalog match in an
# allowed flow (cov.py AL) is strong: score 0.6 or more with 2 or more texts, or one exact long sentence.
AUTO={}
for i,r in enumerate(D):
    k=key(r['screenId'])
    if k in EX or PTR.search(r['screen']+' '+r['section']): continue
    lgs=[]
    for lg in ('en','fr'):
        sc,sid,h,t,*_=out[(i,lg)]
        one=[e.get(lg) or '' for e in r['elements'] if e.get(lg)]
        if sid and ((sc>=.6 and h>=2) or (sc>=.95 and h==1 and t==1 and len(one[0] if one else '')>=25)): lgs.append(lg)
    if lgs: EX[k]=(tuple(lgs),''); AUTO[k]=1
# Shared pages (phone check, passcode, address lookup, ID check, legal) repeat across decks.
# A deck screen not run itself, whose English copy matches a run deck screen, reuses that result.
def _tx(r): return {norm(e.get('en') or '',1) for e in r['elements'] if len(re.sub(r'[\W\d]','',e.get('en') or ''))>2}
TX=[_tx(r) for r in D]; RUN=[(i,key(r['screenId'])) for i,r in enumerate(D) if key(r['screenId']) in EX and TX[i]]
REUSE={}
for i,r in enumerate(D):
    k=key(r['screenId'])
    if k in EX or len(TX[i])<2: continue
    b=max(((len(TX[i]&TX[j])/len(TX[i]|TX[j]),j,kj) for j,kj in RUN if kj!=k),default=(0,0,''))
    if b[0]>=.85: REUSE[k]=(b[2],b[1])
S=[]
for i,r in enumerate(D):
    k=key(r['screenId']); s=dict(i=i,id=r['screenId'],k=k,deck=r['deck'],sec=r['section'],scr=r['screen'],n=len(r['elements']),ex=EX.get(k))
    if not s['ex'] and k in REUSE:
        s['ex']=EX[REUSE[k][0]]; s['reuse']=REUSE[k][0]; i=REUSE[k][1]
    s['scope']=not PTR.search(r['screen']+' '+r['section'])
    if not s['scope']: s['why']='Pointer to another deck' if re.search(r'lives? in|moved to|same as',r['screen']+r['section'],re.I) else 'Removed or not in production'
    elif not s['ex']: s['why']=reason(r)
    if s['ex']:
        s['live']={lg:out[(i,lg)][:2] for lg in s['ex'][0]}
        if k in MANUAL: s['live']['en']=(.99,MANUAL[k])
    # Agreed 2026-12-04: these can't be reached with a test account, so they are listed in a note, not counted.
    if s['scope'] and not s['ex'] and s.get('why') in EXCL:
        s['scope']=False; s['why']='Excluded: '+EXCL[s['why']]
    S.append(s)
I=[s for s in S if s['scope']]
