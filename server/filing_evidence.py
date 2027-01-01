"""Row and clause evidence takes precedence over document-wide keyword matches."""
import re
import unicodedata
from decimal import Decimal

VERSION = 'filing-2026.12.30-1'
NUMBER = r'[\d,]+'
PERCENT = r'\(?[\d.]+\s*%?\)?'


def integer(value):
    return int(value.replace(',', ''))


def purchases(rows, opening, closing):
    """Each row represents a trade. Balances serve solely as reconciliation checks."""
    if not rows or any(q <= 0 for _, q in rows) or opening + sum(q for _, q in rows) != closing:
        raise ValueError('Purchase rows do not reconcile with the holding balances')
    return {'transactions': rows, 'purchased': closing-opening, 'closing': closing}


def pledge_rows(text):
    pattern = (rf'({NUMBER})\s+{PERCENT}\s+(Release|Creation|Invocation)\s+'
               rf'(\d{{2}}[./-]\d{{2}}[./-]\d{{4}})\s+(.{{1,155}}?)\s+({NUMBER})\s+'
               rf'{PERCENT}\s+([A-Za-z .&-]+?)\s+({NUMBER})\s+{PERCENT}')
    for prior, action, day, reason, size, lender, after in re.findall(pattern, text, re.I):
        change = integer(size)
        if integer(prior) + (change if action.lower() == 'creation' else -change) != integer(after):
            raise ValueError('Encumbrance movement conflicts with the post-event holding')
        yield dict(action=action.lower(), date=day, reason=reason, shares=change,
                   lender=lender, prior=integer(prior), closing=integer(after))


def extract(pack):
    pages = [(p.get('page', i+1), ' '.join(unicodedata.normalize('NFKC', p.get('text') or '')
             .replace('Ɵ','ti').replace('Ʃ','tt').split())) for i,p in enumerate(pack.get('pages') or [])]
    if not pages:
        return None
    first = pages[0][1]

    def record(kind, summary, page=1, *, missing='', **fields):
        # Evidence remains the immutable source and its page, even when labels change.
        evidence_page=next((t for n,t in pages if n==page),'')
        locator={'insider_purchase':'Acquisition (Purchase)','acquisition_schedule':'Date of acquisition',
                 'promoter_pledge':fields.get('action','')+' ', 'merger_proceeding':'approving the scheme',
                 'property_dispute':'property from company','capacity_addition':'balance capacity',
                 'joint_award':'accepted EPC','letter_of_intent':'has now received',
                 'letter_of_acceptance':'received the letter','review':'DetailsOfTheBorrower'}
        offset=evidence_page.casefold().find(locator.get(kind,'').casefold()) if kind in locator else -1
        excerpt=evidence_page[max(0,offset-65):offset+145] if offset>=0 else ''
        if kind in ('insider_purchase','acquisition_schedule'):
            excerpt=' · '.join(f'{day} · {n:,}' for day,n in fields['transactions'])
        elif kind=='promoter_pledge':
            excerpt=' · '.join(f"{r['date']} {r['action']} {r['shares']:,}" for r in fields['rows'])
        return dict(version=VERSION, category=kind, summary=summary, source_id=pack.get('source_id'),
                    excerpt=excerpt,
                    source_sha256=pack.get('source_sha256'), page=page, source_url=pack.get('source_url'),
                    missing=missing, **fields)

    def review(reason, page=1):
        return record('review', '', page, missing=reason)

    for page, body in pages:
        if not isinstance(page,int) or page < 1:
            return review('Filing page number is unresolved',page)
        annex = re.search(r'(?:Annexure|Annex) 2: (?:Purchases|Acquisitions) by (.{3,100}?) Mode Shares Date of acquisition (.+)',body,re.I)
        if annex:
            issuer,table=annex.groups()
            balances=re.search(re.escape(issuer)+rf' Promoter ({NUMBER}) {PERCENT} ({NUMBER}) {PERCENT}',body,re.I)
            total=re.search(rf'Total ({NUMBER}) {PERCENT}',table,re.I)
            # The date column may precede the mode and quantity in a rotated OCR row.
            table=re.sub(r'([A-Z][a-z]+ \d{1,2}, \d{4}) Open market ([\d,]+) (?=[\d.]+%)',r'\2 \1 ',table)
            entries=re.findall(rf'({NUMBER}) (?:Open market )?([A-Z][a-z]+ \d{{1,2}}, \d{{4}})',table)
            aggregate=re.search(rf'({NUMBER}) [A-Za-z]+ and [A-Za-z]+ \d{{4}} \(aggregate\)',table)
            if not (balances and total and aggregate and len(entries)>=2):
                return review('Incomplete acquisition schedule or holding table',page)
            opening,closing=integer(balances[1]),integer(balances[2])
            trades=[(day,integer(n)) for n,day in entries]
            if len(set(day for day,_ in trades))!=len(trades):
                return review('Multiple acquisition rows on the same date require reconciliation',page)
            if sum(n for _,n in trades)+integer(aggregate[1])!=integer(total[1]) or opening+integer(total[1])!=closing:
                return review('Acquisition schedule and closing balance disagree',page)
            latest = sum(n for _,n in trades[-2:])
            return record('acquisition_schedule',f'Purchases on {trades[-2][0]} and {trades[-1][0]} total {latest:,} shares. Closing holding {closing:,} shares.',page,
                          transactions=trades,opening=opening,closing=closing,prior_aggregate=integer(aggregate[1]))
        if 'Securities held prior' in body and 'Securities held post' in body and 'Acquisition (Purchase)' in body:
            rows = re.findall(rf'Equity shares ({NUMBER}) \([\d.]+%\) Equity shares ({NUMBER}) '
                              rf'\([\d.]+%\) {NUMBER} Acquisition \(Purchase\) Equity shares ({NUMBER}) '
                              r'\([\d.]+%\) (\d{2}\.\d{2}\.\d{4})', body, re.I)
            if not rows or len(rows) != body.count('Acquisition (Purchase)'):
                return review('Insider transaction rows incomplete',page)
            try:
                trades = [(d, integer(n)) for _,n,_,d in rows]
                for before,n,after,d in rows:
                    purchases([(d,integer(n))],integer(before),integer(after))
                result = purchases(trades, integer(rows[0][0]), integer(rows[-1][2]))
            except ValueError as error:
                return review(str(error))
            return record('insider_purchase', f"Purchased {result['purchased']:,} shares. Closing holding {result['closing']:,} shares.",page,**result)
        if re.search(r'(?:Release|Creation|Invocation) \d{2}[./-]\d{2}[./-]\d{4}', body, re.I) and 'encumb' in body.lower():
            try:
                rows = list(pledge_rows(body))
            except ValueError as error:
                return review(str(error))
            if len(rows)!=len(re.findall(r'(?:Release|Creation|Invocation) \d{2}[./-]\d{2}[./-]\d{4}',body,re.I)):
                return review('Unresolved encumbrance table row',page)
            actions = {r['action'] for r in rows}
            if len(actions)!=1:
                return review('Mixed encumbrance actions require individual review',page)
            action=actions.pop()
            return record('promoter_pledge',f"Encumbrance {action} on {sum(r['shares'] for r in rows):,} shares.",page,rows=rows,action=action)
        if re.search(r'ex[- ]director.{0,120}filed.{0,180}property from company',body,re.I):
            return record('property_dispute','Former director filed a property claim before the tribunal.',page)
        if re.search(r'(?:tribunal|nclt).{0,180}(?:scheme of (?:arrangement|amalgamation|merger)|merger)',body,re.I):
            return record('merger_proceeding','Tribunal order concerning a merger scheme.',page)
    if re.search('meeting of the committee of creditors',first,re.I):
        return record('creditor_meeting','Creditors’ meeting scheduled in existing insolvency proceedings.')
    if re.search(r'cessation of .{1,100}director.{1,120}non-passing',first,re.I):
        return record('director_cessation','Director ceased to hold office after reappointment resolution failed.')
    loan=re.search(r'Inter-Corporate Loan.{0,90}? with (.{3,90}?) \(Borrower\)',first,re.I)
    amount=re.search(r'AmountOfTheLoanGrantedOrTaken \[contextRef=MainI; unitRef=INR; decimals=0\]: (\d+)',first)
    if loan and amount:
        table_borrower = re.search(r'DetailsOfTheBorrower \[contextRef=MainI\]: (.*?) NatureOfTheLoan',first)
        if table_borrower and table_borrower[1].casefold()!=loan[1].casefold():
            return record('review','Inter-corporate loan and conversion agreement. Party roles conflict.',
                          missing='Confirm lender and borrower against the signed agreement.')
    if loan and amount and re.search(r'WhetherTheLoanIsGrantedOrTaken \[contextRef=MainI\]: Granted',first):
        return record('loan_granted',f"Granted ₹{int(amount[1])/1e7:g} crore inter-corporate loan to {loan[1]}.")
    capacity=re.search(r'balance capacity of ([\d,]+) (?:MTPA|metric tonnes per annum)',first,re.I)
    totals=re.findall(r'increased from ([\d,]+) MTPA to ([\d,]+) MTPA',first,re.I)
    if capacity and len(totals)==2:
        change=integer(capacity[1])
        if any(integer(new)-integer(old)!=change for old,new in totals):
            return review('Capacity figures fail reconciliation')
        prior=re.search(r'of ([\d,]+) Metric Tonnes Per Annum',first,re.I)
        plant,company=[integer(new) for _,new in totals]
        return record('capacity_addition',f'Added {change:,} MTPA. Plant capacity reached {plant:,} MTPA.',
                      increment=change, earlier=integer(prior[1]) if prior else None,plant=plant,company=company)
    award=re.search(r'([\w &.–-]{2,70}?) (?:has|have) (?:now )?received (?:a |the )?letter of (intent|acceptance)'
                    r'.{0,60}? from ([A-Za-z &-]+?)[,.]',first,re.I)
    if award:
        stage=award[2].lower()
        price=re.search(r'(?:LOI value of|contract value is) (approximately )?₹([\d,.]+)( Crore)?',first,re.I)
        term=re.search(r'(?:within|period of) (\d+|five) (months|years)',first,re.I)
        if price and term and re.search(r'scope of work|work involving',first,re.I):
            value=Decimal(price[2].rstrip('.').replace(',',''))/(1 if price[3] else 10_000_000)
            party=award[1].split('. ')[-1].strip()
            party=re.split('that |inform |pleased to ',party)[-1]
            if stage=='acceptance' and re.search(r'\b(?:withdrawn|cancelled|revoked)\b',first,re.I):
                return review('Check cancellation against the earlier letter')
            if stage=='intent':
                subsidiary=re.search(r'wholly owned subsidiary, ([A-Za-z &-]+ Limited)',first,re.I)
                if subsidiary:
                    party=subsidiary[1]
            party='' if party.lower().endswith('company') else party+' · '
            caveat='Check formal terms before counting contracted revenue.' if stage=='intent' else ''
            earlier=bool(re.search(r'lowest bidder|\bL1\b', first))
            context=' following L1' if earlier and stage=='acceptance' else ''
            return record('letter_of_'+stage,f'{party}{award[3]} letter of {stage}{context} for '
                          f'{"approximately " if price[1] else ""}₹{value:.2f} crore over {term[1]} {term[2]}.',
                          counterparty=award[3],prior_l1=earlier,missing=caveat)
    joint=re.search(r'([\w –-]+ JV) has received Letter of Acceptance.{1,40}two Projects. '
                    r'The accepted EPC Price for the Projects is Rs\.([\d,.]+) Crore, incl\. GST',first,re.I)
    if joint:
        return record('joint_award',f'JV received acceptance for two projects totalling ₹{joint[2]} crore including GST.',
                      missing='Issuer share unverified.',gross_cr=joint[2])
    if re.search(r'(?:statement of experience|profile of|curriculum vitae|brief profile)', ' '.join(t for _,t in pages),re.I) and re.search(r'(?:tribunal|nclt)',first,re.I):
        return review('Tribunal disclosure contains historical biographical figures')
    if re.search(r'\b(?:encumbrance|pledge)\b', first,re.I) and re.search(r'\b(?:release|invocation|creation)\b',first,re.I):
        return review('Encumbrance action lacks a reconciled transaction row')
    if re.search(r'(?:<\?xml|\[contextRef=|<xbrli:)',first,re.I) and 'NameOfTheCompany' in first:
        return review('Structured disclosure lacks a validated event narrative')
    return None
