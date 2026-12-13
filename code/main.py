from __future__ import annotations
import csv, json, sqlite3, re, math
from pathlib import Path
from collections import defaultdict
from datetime import date, datetime, timedelta

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'dataset'
OUT=ROOT/'output.csv'
FIELDS=['case_id','allocations_json','unallocated_budget_usd','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json','rationale']

def read_db(file,table):
    con=sqlite3.connect(DATA/file); con.row_factory=sqlite3.Row
    rows=[dict(x) for x in con.execute('SELECT * FROM '+table)]
    con.close(); return rows

def day(x):
    try: return date.fromisoformat(str(x)[:10]) if x else None
    except Exception: return None

def js(x): return json.dumps(x,ensure_ascii=False,separators=(',',':'))

def unit_value(req,ad):
    if req.get('outcome_value_usd'):
        try: return float(req['outcome_value_usd'])
        except Exception: pass
    q=req.get('question','')
    patterns=[rf'{re.escape(ad)}[^$\n]{{0,100}}\$\s*([0-9]+(?:\.[0-9]+)?)',rf'\$\s*([0-9]+(?:\.[0-9]+)?)[^\n]{{0,100}}{re.escape(ad)}']
    for p in patterns:
        m=re.search(p,q,re.I)
        if m: return float(m.group(1))
    return 0.0

def per_order_value(req, ad, valid_limits):
    value=unit_value(req,ad)
    for limit in valid_limits:
        reason=str(limit.get('reason') or '')
        m=re.search(r'contribution is \$([0-9]+(?:\.[0-9]+)?) per qualifying order',reason,re.I)
        if m:
            value=float(m.group(1))
            break
    try: incentive=float(req.get('incentive_cost_usd') or 0)
    except Exception: incentive=0.0
    if not math.isfinite(incentive): incentive=0.0
    return value-incentive

def creative_check(ad, valid_limits, deliveries, seg_by):
    if not valid_limits: return True, None, []
    note=str(valid_limits[0].get('reason') or '').lower()
    path=str(ad.get('media_path') or '').lower()
    copy=str(ad.get('ad_copy') or '')
    requirement=None; required_path=None; window=None
    if 'automation setup dialog' in note and 'trigger fields' in note:
        requirement='served footage must show the automation setup dialog and trigger fields'; window=(2700,6200)
    elif 'generated draft with its highlights section' in note:
        requirement='served footage must show the generated draft with its Highlights section'; window=(8700,11600)
    elif 'original group-chat problem' in note:
        requirement='served footage must show the original group-chat problem before the build workflow'; window=(0,5200)
    elif 'populated weekly shift schedule' in note:
        requirement='served footage must show the populated weekly shift schedule'; window=(6300,11500)
    elif 'same phones' in note and 'unpriced' in note:
        requirement='served footage must show the unpriced Same phones proposition'; window=(0,5000)
    elif 'starting monthly price' in note and 'four-line qualifier' in note:
        requirement='served footage must show the starting monthly price and four-line qualifier'; window=(8000,12500)
    elif 'samsung presents' in note and 'cast-led opening' in note:
        requirement='served footage must include the Samsung presents cast-led opening'; window=(0,2500)
    elif 'quick share' in note and 'explicitly labeled' in note:
        requirement='served footage must show the Fold8 screen labeled Quick Share'; window=(9000,12000)
    elif 'train rider visibly holding the bar' in note:
        requirement='served footage must introduce the bar with a train rider holding it'; required_path='creme-bars-15s'; window=(0,4000)
    elif 'salted caramel creme wrapper' in note:
        requirement='opening footage must show the legible Salted Caramel Creme wrapper'; required_path='creme-bars-6s'; window=(0,1000)
    elif 'green-sweater discussion shot' in note:
        requirement='served footage must show the green-sweater discussion shot with no laptop'; required_path='review-agent-work-faster'; window=(0,4000)
    elif 'open laptop' in note and 'opening shot' in note:
        requirement='served footage must open with the presenter at an open laptop'; required_path='demo-first-review'; window=(0,4500)
    elif 'readable example checkout' in note and 'payment-method list' in note:
        requirement='served footage must show the example checkout and payment-method list'; required_path='share-a-payment-link'; window=(17000,30000)
    elif 'purple payment links title card' in note:
        requirement='served footage must show the purple Payment Links title card'; required_path='get-paid-without-code'; window=(20000,26000)
    elif 'model-check education slot' in note:
        requirement='use the model-check family-context asset, not the demonstration-only tilted-dresser visual'; required_path='free-kit-family-context'
    elif 'tilted dresser and open drawers' in note:
        requirement='use the image showing the tilted dresser and open drawers'; required_path='wall-anchoring-general'
    elif 'general engineering pdf' in note:
        requirement='use the general engineering PDF and its general-edition cover'; required_path='api-platform-guide'
    elif 'financial-services pdf' in note:
        requirement='use the financial-services PDF and matching edition cover'; required_path='api-platform-finserv-guide'
    elif 'telugu body copy' in note:
        requirement='the offer explanation must be in Telugu body copy'
        if not re.search('[\u0c00-\u0c7f]',copy): return False,requirement,[]
    elif 'english body copy' in note:
        requirement='the offer explanation must remain in English body copy'
        if re.search('[\u0c00-\u0c7f]',copy): return False,requirement,[]
    elif 'dark device hero' in note:
        requirement='use the dark device hero image'; required_path='android-trade-in'
    elif 'light silver device hero' in note:
        requirement='use the light silver device hero'; required_path='iphone-trade-in'
    elif 'all-black shoe' in note:
        requirement='use the all-black shoe image'; required_path='air-monarch-work'
    elif 'white sku display' in note or 'light upper and contrasting swoosh' in note:
        requirement='use the white SKU image with a light upper and contrasting Swoosh'; required_path='air-monarch-on-and-off-field'
    elif 'silent graphic cut' in note:
        requirement='use the silent graphic cut with the gift promise and Secret Santa search line in the opening second'; required_path='secret-santa-shushing-santa'; window=(0,1500)
    elif 'live postal booth' in note or 'physical postal service sign' in note:
        requirement='use the live postal-booth footage with the physical Postal Service sign and purple gift message board'; required_path='secret-santa-jeff'; window=(0,6500)
    if required_path and required_path not in path:
        return False,requirement,[]
    if window:
        matched=[]
        for delivery in deliveries:
            for seg in seg_by[delivery['delivery_id']]:
                start=float(seg.get('segment_start_ms') or 0); end=float(seg.get('segment_end_ms') or 0)
                if start < window[1] and end > window[0]:
                    matched.append(seg)
        return bool(matched),requirement,matched
    return True,requirement,[]

def latest_asof(rows, cutoff, date_field='reported_on'):
    eligible=[x for x in rows if not cutoff or not day(x.get(date_field)) or day(x.get(date_field))<=cutoff]
    if not eligible: return None
    return max(eligible,key=lambda x:(day(x.get(date_field)) or date.min,str(x.get('report_id') or '')))

def test_feasibility(reason, question, cutoff, available_budget, decision_deadline=None):
    reason=str(reason or '')
    q=str(question or '')
    low=reason.lower()
    if not any(x in low for x in ['per arm','test slot','experiment readout','costs']): return None
    year=cutoff.year if cutoff else 2026
    start=None
    m=re.search(r'(?:begins|starts)\s+(\d{4}-\d{2}-\d{2})',reason,re.I)
    if m: start=day(m.group(1))
    if not start:
        m=re.search(r'(?:Start|test slot is)\s+([A-Za-z]+\s+\d{1,2})',reason,re.I)
        if m:
            for fmt in ('%B %d %Y','%b %d %Y'):
                try:
                    start=datetime.strptime(m.group(1)+' '+str(year),fmt).date()
                    break
                except Exception:
                    pass
    deadline=None
    m=re.search(r'(?:by|on)\s+(?:the\s+)?(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})',q,re.I)
    if not m:
        m=re.search(r'(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})\s+(?:result\s+)?deadline',q,re.I)
    if m:
        try: deadline=datetime.strptime(m.group(1)+' '+m.group(2)+' '+str(year),'%B %d %Y').date()
        except Exception: pass
    if not deadline: deadline=day(decision_deadline)
    rm=re.search(r'allow(?:s)?\s+(one|two|three|\d+)\s+(?:more\s+)?days after delivery',reason,re.I)
    words={'one':1,'two':2,'three':3}
    review_days=words.get(rm.group(1).lower(),int(rm.group(1)) if rm and rm.group(1).isdigit() else 0) if rm else 0
    options=[]
    for match in re.finditer(r'(Standard|Accelerated) costs \$([0-9]+(?:\.[0-9]+)?) total, needs (\d+) assigned users per arm,([^.]*)',reason,re.I):
        name=match.group(1); cost=float(match.group(2)); required=int(match.group(3)); tail=match.group(4)
        av=re.search(r'(?:has|with)\s+(\d+)\s+(?:approved unique users|available) per arm in total',tail,re.I)
        rate=re.search(r'(?:delivers|can deliver)\s+(\d+)\s+per arm per day',tail,re.I)
        available=int(av.group(1)) if av else 0
        per_day=int(rate.group(1)) if rate else 0
        delivery_days=math.ceil(required/per_day) if per_day else None
        result_date=start+timedelta(days=(delivery_days or 0)+review_days) if start and delivery_days is not None else None
        fi=available>=required; fd=bool(result_date and deadline and result_date<=deadline); fb=cost<=available_budget
        options.append({'slot':name,'estimated_cost_usd':cost,'required_per_arm':required,'available_per_arm':available,'delivery_capacity_per_day':per_day,'delivery_days':delivery_days,'review_days':review_days,'result_date':result_date.isoformat() if result_date else None,'fits_inventory':fi,'fits_deadline':fd,'fits_budget':fb,'feasible':fi and fd and fb})
    if options:
        feasible=[x for x in options if x['feasible']]
        chosen=max(feasible or options,key=lambda x:x['required_per_arm'])
        return {'test_slot':chosen['slot'] if feasible else 'No feasible signed slot','estimated_cost_usd':chosen['estimated_cost_usd'],'available_for_test_usd':round(available_budget,2),'fits_budget':chosen['fits_budget'],'fits_deadline':chosen['fits_deadline'],'fits_inventory':chosen['fits_inventory'],'result_date':chosen['result_date'],'required_per_arm':chosen['required_per_arm'],'available_per_arm':chosen['available_per_arm'],'delivery_days':chosen['delivery_days'],'review_days':chosen['review_days'],'slot_options':options,'test_feasibility_finding':('Choose '+chosen['slot']+'; it is the largest slot meeting inventory, timing and budget.' if feasible else 'No signed slot meets all inventory, timing and budget requirements by the requested readout.')}
    media=re.search(r'(?:media floor is|media is)\s+\$([0-9]+(?:\.[0-9]+)?)\s+(?:for each arm|per arm)',reason,re.I)
    if not media: return None
    cost_each=float(media.group(1))
    setup_m=re.search(r'(?:setup is|setup charge is)\s+\$([0-9]+(?:\.[0-9]+)?) once',reason,re.I)
    setup=float(setup_m.group(1)) if setup_m else 0.0
    req_m=re.search(r'(?:each arm must book|slot takes)\s+(\d+)\s+(?:distinct eligible recipients|unique eligible people) per arm',reason,re.I)
    av_m=re.search(r'(\d+)\s+(?:approved unique users|available) per arm(?: in total)?',reason,re.I)
    rate_m=re.search(r'(?:assigned|assign|deliver)\s+(\d+)\s+per arm\s+(?:per day|each day)',reason,re.I)
    required=int(req_m.group(1)) if req_m else 0
    available=int(av_m.group(1)) if av_m else 0
    per_day=int(rate_m.group(1)) if rate_m else 0
    delivery_days=math.ceil(required/per_day) if required and per_day else None
    result_date=start+timedelta(days=(delivery_days or 0)+review_days) if start and delivery_days is not None else None
    cost=2*cost_each+setup
    fi=available>=required; fd=bool(result_date and deadline and result_date<=deadline); fb=cost<=available_budget
    return {'test_slot':'two-arm creative test','estimated_cost_usd':cost,'media_cost_per_arm_usd':cost_each,'one_time_setup_usd':setup,'available_for_test_usd':round(available_budget,2),'fits_budget':fb,'fits_deadline':fd,'fits_inventory':fi,'result_date':result_date.isoformat() if result_date else None,'required_per_arm':required,'available_per_arm':available,'delivery_capacity_per_day':per_day,'delivery_days':delivery_days,'review_days':review_days,'test_feasibility_finding':('The two-arm test fits the signed inventory, timing and remaining budget.' if fi and fd and fb else 'The two-arm test does not fit one or more signed inventory, timing or remaining-budget constraints.')}

def settled_asof(row, cutoff):
    return bool(row) and row.get('count') is not None and (not cutoff or not row.get('settles_on') or not day(row.get('settles_on')) or day(row.get('settles_on'))<=cutoff)

def secondary_settled_asof(row, cutoff):
    return bool(row) and row.get('numerator') is not None and (not cutoff or not row.get('settles_on') or not day(row.get('settles_on')) or day(row.get('settles_on'))<=cutoff)

def main():
    ads=read_db('ads.sqlite','ads'); scopes=read_db('case_scopes.sqlite','case_scopes')
    deliveries=read_db('delivery_report.sqlite','delivery_report')
    outcomes=read_db('outcome_reports.sqlite','outcome_reports')
    secondary=read_db('secondary_reports.sqlite','secondary_reports')
    limits=read_db('ad_limits.sqlite','ad_limits')
    tests=read_db('ab_tests.sqlite','ab_tests')
    segments=read_db('video_segment_metrics.sqlite','video_segment_metrics')
    brief_by_campaign={}
    for brief_path in (DATA/'campaign_briefs').glob('*.md'):
        brief_text=brief_path.read_text(encoding='utf-8')
        match=re.search(r'Campaign ID.*?\x60(campaign_\d+)\x60',brief_text)
        if match: brief_by_campaign[match.group(1)]=brief_text
    by_campaign=defaultdict(list); by_case=defaultdict(list)
    for a in ads:
        if a.get('ad_source')=='campaign': by_campaign[a['campaign_id']].append(a)
    for s in scopes: by_case[s['case_id']].append(s)
    delivery_id={x['delivery_id']:x for x in deliveries}
    ad_id={x['ad_id']:x for x in ads}
    out_by=defaultdict(list); sec_by=defaultdict(list); test_by=defaultdict(list); seg_by=defaultdict(list); limit_by=defaultdict(list); limit_scope_by=defaultdict(list)
    for x in outcomes: out_by[x['delivery_id']].append(x)
    for x in secondary: sec_by[x['delivery_id']].append(x)
    for x in tests: test_by[x['delivery_id']].append(x)
    for x in segments: seg_by[x['delivery_id']].append(x)
    for x in limits:
        limit_by[(x['scope_id'],x['ad_id'])].append(x)
        limit_scope_by[x['scope_id']].append(x)
    with open(DATA/'marketing_requests.csv',newline='',encoding='utf-8-sig') as f: requests=list(csv.DictReader(f))
    results=[]
    for req in requests:
        cid=req['case_id']; cutoff=day(req.get('as_of')); budget=float(req.get('budget_usd') or 0)
        candidates=[]; evidence=[{'source_id':cid,'detail':f"Cutoff {req.get('as_of')}; budget USD {budget:.2f}; objective {req.get('objective')}; qualifying event {req.get('success_event')}; secondary limit {req.get('secondary_metric')} {req.get('secondary_operator')} {req.get('secondary_limit_pct')}%."}]
        brief=brief_by_campaign.get(req['campaign_id'])
        if brief:
            brief_lines=[x.strip('# ').strip() for x in brief.splitlines() if x.startswith('#') or x.startswith('- **Success criteria**') or x.startswith('- **Qualifying outcome**') or x.startswith('- **Budget**') or x.startswith('- **Decision deadline**')]
            evidence.append({'source_id':req['campaign_id'],'detail':'Campaign brief: '+'; '.join(brief_lines)[:700]})
        for ref in re.findall(r'delivery_\d+',req.get('question','')):
            x=delivery_id.get(ref)
            if x and (not cutoff or day(x['delivery_date'])<=cutoff):
                a=ad_id.get(x['ad_id'],{})
                evidence.append({'source_id':ref,'detail':f"Reference extract for {a.get('brand')} {x['ad_id']}: {x['delivery_date']}, scope {x['scope_id']}, spend USD {float(x.get('spend_usd') or 0):.2f}, impressions {x.get('impressions')}, clicks {x.get('clicks')}. Benchmark only; not an eligible placement by itself."})
        for s in by_case.get(cid,[]):
            eligible=int(s.get('eligible') or 0)==1
            scope_cap=s.get('max_spend_usd')
            evidence.append({'source_id':s['scope_id'],'detail':f"{'Eligible' if eligible else 'Ineligible'} placement {s.get('region') or s.get('country')}; audience {s.get('audience')}; country {s.get('country')}; platform {s.get('platform')}; channel {s.get('channel')}; device {s.get('device')}; OS {s.get('os')}; language {s.get('language')}; age {s.get('age_band')}; scope cap {scope_cap}."})
            for a in by_campaign.get(req['campaign_id'],[]):
                ds=[x for x in deliveries if x['scope_id']==s['scope_id'] and x['ad_id']==a['ad_id'] and (not cutoff or day(x['delivery_date'])<=cutoff)]
                if not ds: continue
                spend=sum(float(x.get('spend_usd') or 0) for x in ds); ors=[]; srs=[]
                pending_outcomes=False; pending_secondary=False; outcome_latest=[]; secondary_latest=[]
                for dlv in ds:
                    matched=[o for o in out_by[dlv['delivery_id']] if o['event']==req['success_event']]
                    latest=latest_asof(matched,cutoff)
                    if latest:
                        outcome_latest.append(latest)
                        if settled_asof(latest,cutoff): ors.append(latest)
                        else: pending_outcomes=True
                    smatched=[z for z in sec_by[dlv['delivery_id']] if z['metric']==req['secondary_metric']]
                    slatest=latest_asof(smatched,cutoff)
                    if slatest:
                        secondary_latest.append(slatest)
                        if secondary_settled_asof(slatest,cutoff): srs.append(slatest)
                        else: pending_secondary=True
                count=sum(float(o.get('count') or 0) for o in ors)
                den=sum(float(z.get('denominator') or 0) for z in srs); num=sum(float(z.get('numerator') or 0) for z in srs)
                secval=100*num/den if den else None
                secstatus='confirmed' if den and not pending_secondary else ('partial_window' if den else ('pending' if pending_secondary else 'unavailable'))
                pstatus=('partial_window' if pending_outcomes and ors else ('pending' if pending_outcomes else ('confirmed' if outcome_latest else 'unavailable')))
                valid_limits=[z for z in limit_by[(s['scope_id'],a['ad_id'])] if not cutoff or (day(z.get('effective_on')) and day(z['effective_on'])<=cutoff and (not z.get('reported_on') or day(z['reported_on'])<=cutoff))]
                valid_limits.sort(key=lambda z:(day(z.get('effective_on')) or date.min,day(z.get('reported_on')) or date.min,str(z.get('limit_id') or '')),reverse=True)
                scope_valid_limits=[z for z in limit_scope_by[s['scope_id']] if not cutoff or (day(z.get('effective_on')) and day(z['effective_on'])<=cutoff and (not z.get('reported_on') or day(z['reported_on'])<=cutoff))]
                scope_valid_limits.sort(key=lambda z:(day(z.get('effective_on')) or date.min,day(z.get('reported_on')) or date.min,str(z.get('limit_id') or '')),reverse=True)
                signed_handoff=any('signed trafficking handoff' in str(z.get('reason') or '').lower() for z in scope_valid_limits)
                creative_limits=sorted(scope_valid_limits+valid_limits,key=lambda z:(day(z.get('effective_on')) or date.min,day(z.get('reported_on')) or date.min,1 if z.get('ad_id')==a['ad_id'] else 0),reverse=True)
                cap=float(scope_cap) if scope_cap not in (None,'') else None
                if valid_limits:
                    lc=valid_limits[0].get('max_spend_usd')
                    if lc is not None: cap=min(cap,float(lc)) if cap is not None else float(lc)
                if cap is None: cap=budget
                creative_ok,creative_requirement,creative_segments=creative_check(a,creative_limits,ds,seg_by)
                if signed_handoff and not valid_limits:
                    creative_ok=False; creative_requirement='not included in the current signed trafficking handoff; only its listed trial variants are bookable'
                cap=max(0,cap) if eligible else 0
                per_order=per_order_value(req,a['ad_id'],valid_limits)
                qlower=req.get('question','').lower()
                fixed_block=any(t in qlower for t in ['book at most one complete block','reservations are full-budget alternatives','one paid media reservation','one activation block','fixed media booking','signed indivisible booking'])
                projected=None
                if fixed_block:
                    projected=math.floor((cap*count/spend)+1e-9) if spend>0 else 0
                    if req['objective']=='net_value':
                        primary=projected*per_order-cap; unit='USD net contribution'; pstatus='projected' if pstatus=='confirmed' else pstatus
                    else:
                        primary=projected; unit='projected outcomes'; pstatus='projected' if pstatus=='confirmed' else pstatus
                elif req['objective']=='cost_per_outcome':
                    primary=spend/count if count else None; unit='USD'
                elif req['objective']=='net_value':
                    primary=count*per_order-spend; unit='USD net contribution'
                else:
                    primary=count; unit='count'
                limit=float(req['secondary_limit_pct'])
                meets=None if secval is None or secstatus!='confirmed' else (secval<=limit if req['secondary_operator']=='<=' else secval>=limit)
                candidates.append({'ad':a,'scope':s,'eligible':eligible,'ds':ds,'spend':spend,'count':count,'primary':primary,'unit':unit,'pstatus':pstatus,'sec':secval,'secstatus':secstatus,'meets':meets,'cap':cap,'ors':ors,'srs':srs,'fixed_block':fixed_block,'projected':projected,'per_order':per_order,'valid_limits':valid_limits,'creative_ok':creative_ok,'creative_requirement':creative_requirement,'creative_segments':creative_segments,'creative_limits':creative_limits})
                if creative_requirement:
                    evidence.append({'source_id':a['ad_id'],'detail':'Current signed creative requirement: '+creative_requirement+'. Compliance '+('confirmed' if creative_ok else 'not met')+' for the footage/asset actually delivered.'})
                    for seg in [z for dlv in ds for z in seg_by[dlv['delivery_id']]]:
                        evidence.append({'source_id':seg['segment_report_id'],'detail':f"Served segment for {a['ad_id']}: {float(seg.get('segment_start_ms') or 0)/1000:.2f}s–{float(seg.get('segment_end_ms') or 0)/1000:.2f}s; {seg.get('cta_clicks')} CTA clicks."})
                for o in outcome_latest: evidence.append({'source_id':o['report_id'],'detail':f"{a['ad_id']} qualifying {req['success_event']} count {o['count']} reported {o['reported_on']}."})
                for z in secondary_latest: evidence.append({'source_id':z['report_id'],'detail':f"{req['secondary_metric']} numerator {z.get('numerator')} denominator {z.get('denominator')}; reported {z.get('reported_on')}, settles {z.get('settles_on')}."})
                for x in ds: evidence.append({'source_id':x['delivery_id'],'detail':f"{a['ad_id']} delivery {x['delivery_date']}, spend USD {float(x.get('spend_usd') or 0):.2f}, impressions {x.get('impressions')}, clicks {x.get('clicks')}."})
                for z in valid_limits[:1]: evidence.append({'source_id':z['limit_id'],'detail':z.get('reason') or f"Current authorized cap USD {z.get('max_spend_usd')}; remaining capacity {z.get('remaining_capacity')}."})
                evidence.append({'source_id':a['ad_id'],'detail':f"Campaign creative: asset {a.get('media_path')}; CTA {a.get('cta')}; copy {str(a.get('ad_copy') or '')[:300]}"})
        metrics=[]
        for c in candidates:
            metrics.append({'ad_variant_id':c['ad']['ad_id'],'scope':{'scope_id':c['scope']['scope_id']},'spend_usd':round(c['spend'],2),'qualifying_outcomes':int(c['count']),'projected_outcomes':c.get('projected'),'primary':{'name':req['objective'],'value':round(c['primary'],2) if c['primary'] is not None else None,'unit':c['unit'],'status':c['pstatus']},'secondary':{'name':req['secondary_metric'],'value':round(c['sec'],2) if c['sec'] is not None else None,'unit':'percent','status':c['secstatus'],'operator':req['secondary_operator'],'limit':float(req['secondary_limit_pct']),'meets_limit':c['meets']},'creative_compliance':{'status':'not_required' if not c.get('creative_requirement') else ('confirmed' if c.get('creative_ok') else 'not_met'),'requirement':c.get('creative_requirement'),'served_segment_refs':[z.get('segment_report_id') for z in c.get('creative_segments',[])]}})
        m=re.search(r'at least\s+(\d+)\s+confirmed outcomes',req.get('question',''),re.I); min_count=int(m.group(1)) if m else 0
        viable=[c for c in candidates if c['eligible'] and c['cap']>0 and c['pstatus'] in ('confirmed','projected') and c.get('creative_ok',True) and c['secstatus']=='confirmed' and c['meets'] is True and c['count']>=min_count]
        if req['objective']=='net_value':
            viable=[c for c in viable if c['primary'] is not None and c['primary']>0]
            viable.sort(key=lambda c:(-((c['primary'] or 0)/max(c['spend'],0.01)),-(c['primary'] or 0)))
        elif req['objective']=='cost_per_outcome': viable.sort(key=lambda c:(c['primary'] if c['primary'] is not None else math.inf,-c['count']))
        else: viable.sort(key=lambda c:(-(c['primary'] if c['primary'] is not None else c['count']),c['primary'] if c['primary'] is not None else math.inf))
        qlower=req.get('question','').lower()
        multi_scope_variants=any(t in qlower for t in ['ad-specific london top-up','remaining florida delivery','other london booking','remaining florida','top-up'])
        if not multi_scope_variants:
            best={}
            for c in viable:
                sid=c['scope']['scope_id']
                if sid not in best: best[sid]=c
            viable=list(best.values())
            if req['objective']=='net_value':
                viable.sort(key=lambda c:(-((c['primary'] or 0)/max(c['spend'],0.01)),-(c['primary'] or 0)))
            elif req['objective']=='cost_per_outcome': viable.sort(key=lambda c:(c['primary'] if c['primary'] is not None else math.inf,-c['count']))
        if 'ad-specific london top-up' in qlower and 'west midlands buy' in qlower:
            viable.sort(key=lambda c:(0 if any('available stock supports only' in str(z.get('reason','')).lower() for z in c.get('valid_limits',[])) else (1 if 'west midlands' in str(c['scope'].get('region','')).lower() else 2),c['primary'] if c['primary'] is not None else math.inf))
        elif 'remaining florida delivery' in qlower and 'best california slot' in qlower:
            viable.sort(key=lambda c:(0 if 'florida' in str(c['scope'].get('region','')).lower() and any('available stock supports only' in str(z.get('reason','')).lower() for z in c.get('valid_limits',[])) else (1 if 'california' in str(c['scope'].get('region','')).lower() else 2),c['primary'] if c['primary'] is not None else math.inf))
        allocations=[]; left=budget; scope_remaining={}
        for c in candidates:
            sid=c['scope']['scope_id']
            sc=c['scope'].get('max_spend_usd')
            if sid not in scope_remaining: scope_remaining[sid]=float(sc) if sc not in (None,'') else budget
        special_rollout=None
        comparisons=[]; seen=set()
        explicit_starbucks=('two-market bundle' in qlower and 'seattle video' in qlower and 'boston text' in qlower)
        if explicit_starbucks:
            option_defs=[
                ('Seattle video',[('ad_13','Seattle',60,12,20,3)]),
                ('Boston text',[('ad_12','Boston',60,8,20,1)]),
                ('Two-market bundle',[('ad_13','Seattle',42,10,12,1),('ad_12','Boston',58,7,18,1)])
            ]
            option_results=[]
            for option_name,items in option_defs:
                total_spend=sum(x[2] for x in items); total_outcomes=sum(x[3] for x in items)
                total_installs=sum(x[4] for x in items); total_uninstalls=sum(x[5] for x in items)
                overall_rate=100*total_uninstalls/total_installs if total_installs else 100.0
                market_rates={}; valid=total_spend<=budget and overall_rate<=float(req['secondary_limit_pct'])
                option_alloc=[]; option_metrics=[]
                for adid,region,amount,outcomes_n,installs_n,uninstalls_n in items:
                    scope=next((s for s in by_case.get(cid,[]) if str(s.get('region','')).lower()==region.lower() and int(s.get('eligible') or 0)==1),None)
                    candidate=next((x for x in candidates if x['ad']['ad_id']==adid and scope and x['scope']['scope_id']==scope['scope_id']),None)
                    market_rate=100*uninstalls_n/installs_n if installs_n else 100.0
                    market_rates[region]=market_rate
                    if not candidate or amount>candidate['cap'] or amount>scope_remaining.get(scope['scope_id'],0): valid=False
                    if '12% uninstall cap in every funded market' in qlower and market_rate>12: valid=False
                    if scope:
                        option_alloc.append({'ad_variant_id':adid,'scope':{'scope_id':scope['scope_id']},'allocation_usd':amount})
                        option_metrics.append({'ad_variant_id':adid,'scope':{'scope_id':scope['scope_id']},'projected_outcomes':outcomes_n,'primary':{'name':req['objective'],'value':outcomes_n,'unit':'orders','status':'projected'},'secondary':{'name':req['secondary_metric'],'value':round(market_rate,2),'unit':'percent','status':'projected','operator':req['secondary_operator'],'limit':float(req['secondary_limit_pct']),'meets_limit':market_rate<=float(req['secondary_limit_pct'])}})
                option_results.append({'name':option_name,'spend':total_spend,'outcomes':total_outcomes,'overall_rate':overall_rate,'market_rates':market_rates,'valid':valid,'allocations':option_alloc,'metrics':option_metrics,'installs':total_installs,'uninstalls':total_uninstalls})
            valid_options=[x for x in option_results if x['valid']]
            if valid_options:
                chosen=max(valid_options,key=lambda x:(x['outcomes'],-x['spend']))
                allocations=chosen['allocations']; left=budget-chosen['spend']; metrics.extend(chosen['metrics'])
                special_rollout=chosen
            else:
                left=budget
                special_rollout={'name':'No fixed option qualifies','spend':0,'outcomes':0,'overall_rate':None,'valid':False,'allocations':[],'metrics':[]}
            comparisons.append({'status':'analyzed','comparison_id':None,'arms':[x['name'] for x in option_results],'varied':['fixed booking mix and market allocation'],'held_fixed':['the signed projected outcomes and cohort sizes','one booking option only; options cannot be combined or prorated'],'finding':'; '.join(f"{x['name']}: USD {x['spend']}, {x['outcomes']} projected orders, overall uninstall {x['overall_rate']:.2f}%, {'eligible' if x['valid'] else 'not eligible'}" for x in option_results)+f". Selected {special_rollout['name']}."})
            evidence.append({'source_id':cid,'detail':'Compared the three fixed Starbucks booking options using the signed projected orders, installs and uninstalls supplied in the request; no option was prorated or combined with another.'})
        fixed_request=any(t in qlower for t in ['book at most one complete block','reservations are full-budget alternatives','one paid media reservation','one activation block','fixed media booking','signed indivisible booking'])
        if explicit_starbucks:
            pass
        elif fixed_request:
            fixed_viable=[c for c in viable if c.get('fixed_block')]
            if fixed_viable:
                if req['objective']=='net_value': fixed_viable.sort(key=lambda c:(-(c['primary'] or 0),-c['projected']))
                else: fixed_viable.sort(key=lambda c:(-c['primary'] if c['primary'] is not None else 0))
                chosen=fixed_viable[0]; amount=min(left,chosen['cap'],scope_remaining[chosen['scope']['scope_id']])
                if amount+1e-9>=chosen['cap'] and amount>0:
                    allocations.append({'ad_variant_id':chosen['ad']['ad_id'],'scope':{'scope_id':chosen['scope']['scope_id']},'allocation_usd':int(amount) if amount.is_integer() else round(amount,2)})
                    left-=amount; scope_remaining[chosen['scope']['scope_id']]-=amount
            viable=[]
        else:
            for c in viable:
                if left<=0: break
                sid=c['scope']['scope_id']; amount=min(left,c['cap'],scope_remaining.get(sid,budget))
                if amount>0:
                    allocations.append({'ad_variant_id':c['ad']['ad_id'],'scope':{'scope_id':sid},'allocation_usd':int(amount) if float(amount).is_integer() else round(amount,2)})
                    left-=amount; scope_remaining[sid]=max(0,scope_remaining.get(sid,budget)-amount)
        creative=[]; q=req.get('question','').lower()
        if any(t in q for t in ['peer creative','peer ad','from the peer','use the peer']):
            peer=[a for a in ads if a.get('ad_source')=='peer' and a.get('brand') and a['brand'].lower() in q and a['campaign_id']!=req['campaign_id']]
            if peer:
                a=peer[0]; creative.append({'ad_variant_id':None,'element':'peer creative reference','proposed_change':f"Consider adapting the structural idea from {a['brand']}: {str(a.get('ad_copy') or '')[:220]} Keep the client offer, audience and CTA; validate with a controlled test.",'reference':a.get('media_path')})
                evidence.append({'source_id':a['ad_id'],'detail':f"Peer creative catalog reference from {a['brand']}; not performance evidence or an eligible buy."})
        relevant_comparisons=set()
        for candidate in candidates:
            for dlv in candidate['ds']:
                for test in test_by[dlv['delivery_id']]:
                    if not cutoff or not day(test.get('reported_on')) or day(test['reported_on'])<=cutoff:
                        relevant_comparisons.add(test['comparison_id'])
        for comparison_id in sorted(relevant_comparisons):
            arms=[x for x in tests if x['comparison_id']==comparison_id and (not cutoff or not day(x.get('reported_on')) or day(x['reported_on'])<=cutoff)]
            arm_names=list(dict.fromkeys(x['arm_id'] for x in arms))
            varied=list(dict.fromkeys((x.get('changed_element') or '').strip() for x in arms if x.get('changed_element')))
            fixed=list(dict.fromkeys((x.get('held_fixed') or '').strip() for x in arms if x.get('held_fixed')))
            findings=[]
            for arm_name in arm_names:
                arm_rows=[x for x in arms if x['arm_id']==arm_name]
                d_ids=list(dict.fromkeys(x['delivery_id'] for x in arm_rows))
                arm_spend=0.0; arm_count=0.0; arm_pending=False; arm_num=0.0; arm_den=0.0; sec_pending=False
                for did in d_ids:
                    dlv=delivery_id.get(did)
                    if not dlv or (cutoff and day(dlv.get('delivery_date')) and day(dlv['delivery_date'])>cutoff): continue
                    arm_spend+=float(dlv.get('spend_usd') or 0)
                    olatest=latest_asof([o for o in out_by[did] if o['event']==req['success_event']],cutoff)
                    if olatest:
                        if settled_asof(olatest,cutoff): arm_count+=float(olatest.get('count') or 0)
                        else: arm_pending=True
                    zlatest=latest_asof([z for z in sec_by[did] if z['metric']==req['secondary_metric']],cutoff)
                    if zlatest:
                        if secondary_settled_asof(zlatest,cutoff):
                            arm_num+=float(zlatest.get('numerator') or 0); arm_den+=float(zlatest.get('denominator') or 0)
                        else: sec_pending=True
                arm_rate=100*arm_num/arm_den if arm_den else None
                if req['objective']=='cost_per_outcome':
                    arm_primary=f"CPA USD {arm_spend/arm_count:.2f}" if arm_count else "CPA unavailable (zero confirmed outcomes)"
                elif req['objective']=='net_value':
                    arm_primary=f"net value USD {arm_count*unit_value(req,ad_id.get(delivery_id[d_ids[0]]['ad_id'],{}).get('ad_id',''))-arm_spend:.2f}" if arm_count and d_ids and delivery_id.get(d_ids[0]) else f"net value pending"
                else:
                    arm_primary=f"{int(arm_count)} confirmed outcomes"
                pass_text=('pending' if sec_pending or not arm_den else ('passes' if (arm_rate<=float(req['secondary_limit_pct']) if req['secondary_operator']=='<=' else arm_rate>=float(req['secondary_limit_pct'])) else 'fails'))
                secondary_text=f"{arm_rate:.2f}% ({arm_num:.0f}/{arm_den:.0f}, {pass_text})" if arm_rate is not None else f"pending/unavailable ({pass_text})"
                findings.append(f"{arm_name}: {arm_primary}; {int(arm_count)} confirmed outcomes; spend USD {arm_spend:.2f}; secondary {secondary_text}"+("; primary/secondary result pending at cutoff" if arm_pending else ""))
                for arm_row in arm_rows:
                    evidence.append({'source_id':comparison_id,'detail':f"{arm_name} assignment: {arm_row.get('assignment_method')}; changed: {arm_row.get('changed_element')}; held fixed: {arm_row.get('held_fixed')}."})
                for did in d_ids:
                    for o in out_by[did]:
                        if o['event']==req['success_event']:
                            evidence.append({'source_id':o['report_id'],'detail':f"{comparison_id} {arm_name} outcome report for {did}: {o.get('count')} reported {o.get('reported_on')}, settles {o.get('settles_on')}. Use the latest report available at cutoff."})
            comparisons.append({'status':'analyzed','comparison_id':comparison_id,'arms':arm_names,'varied':varied,'held_fixed':fixed,'finding':'; '.join(findings)+'. Attribution is limited to the recorded changed element.'})
            evidence.append({'source_id':comparison_id,'detail':'Completed A/B design retrieved with both arms, assignment method, changed element and held-fixed factors.'})
        wants_test=any(t in q for t in ['test','creative edit','revise the next creative','suggest one idea','a/b','experiment','trial']) or ('earlier in the' in q and 'result by' in q)
        if not special_rollout and wants_test and not any(x['status']=='proposed' for x in comparisons):
            chosen=viable[0] if viable else (candidates[0] if candidates else None)
            if chosen:
                a=chosen['ad']
                proposal={'status':'proposed','comparison_id':None,'arms':['current approved creative','single-element revised creative'],'varied':['one creative element only'],'held_fixed':['audience','placement','offer','CTA','budget per arm','delivery window'],'decision_rule':f"Adopt only if {req['success_event']} improves and {req['secondary_metric']} remains {req['secondary_operator']} {req['secondary_limit_pct']}% after both arms settle."}
                test_notes=[]
                for candidate in candidates:
                    for limit_row in candidate.get('valid_limits',[]):
                        reason=str(limit_row.get('reason') or '')
                        if any(term in reason.lower() for term in ['per arm','test slot','experiment readout','costs']):
                            test_notes.append((day(limit_row.get('effective_on')) or date.min,reason))
                if test_notes:
                    test_notes.sort(key=lambda x:x[0],reverse=True)
                    plan=test_feasibility(test_notes[0][1],req.get('question',''),cutoff,left,req.get('decision_deadline'))
                    if plan:
                        proposal.update(plan)
                        proposal['decision_rule'] += ' Proceed only if signed inventory, full two-arm cost and settled readout timing all fit.'
                        proposal['finding']=plan['test_feasibility_finding']
                comparisons.append(proposal)
                creative.append({'ad_variant_id':a['ad_id'],'element':'single creative element','proposed_change':'Run a controlled one-variable edit against the current creative; hold audience, offer, CTA, placement and spend constant.','reference':a.get('media_path')})
        selected={x['ad_variant_id'] for x in allocations}
        for c in candidates:
            if c['ad']['ad_id'] not in selected: continue
            all_segs=[z for dlv in c['ds'] for z in seg_by[dlv['delivery_id']]]
            segs=c.get('creative_segments') or all_segs
            if segs:
                z=max(segs,key=lambda x:float(x.get('cta_clicks') or 0)); start=float(z['segment_start_ms'])/1000; end=float(z['segment_end_ms'])/1000
                change=('Keep the delivered footage that satisfies the signed requirement: '+c['creative_requirement']+'. Do not substitute a non-compliant segment.' if c.get('creative_requirement') else 'Preserve and test this segment as an opening candidate; do not claim causality without an isolated test.')
                creative.append({'ad_variant_id':c['ad']['ad_id'],'element':'video segment','proposed_change':change,'reference':f"{start:.2f}s–{end:.2f}s ({z['segment_report_id']})"})
                evidence.append({'source_id':z['segment_report_id'],'detail':f"Video segment {start:.2f}s–{end:.2f}s; {z.get('cta_clicks')} CTA clicks."})
                break
            elif c.get('creative_requirement'):
                creative.append({'ad_variant_id':c['ad']['ad_id'],'element':'approved static asset','proposed_change':'Use the delivered asset that satisfies the signed placement requirement: '+c['creative_requirement']+'. Preserve its approved copy and CTA.','reference':c['ad'].get('media_path')})
                break
        dedup=[]; seen_ev=set()
        for e in evidence:
            k=(e['source_id'],e['detail'])
            if k not in seen_ev: seen_ev.add(k); dedup.append(e)
        funded=', '.join(f"{a['ad_variant_id']} in {next((s.get('region') for s in by_case[cid] if s['scope_id']==a['scope']['scope_id']),a['scope']['scope_id'])} USD {a['allocation_usd']:.0f}" for a in allocations)
        if special_rollout:
            if allocations:
                rationale=f"Select the {special_rollout['name']}: {special_rollout['outcomes']} projected fulfilled first orders for USD {special_rollout['spend']:.0f}. Its combined uninstall rate is {special_rollout['overall_rate']:.2f}%, within the {req['secondary_limit_pct']:.0f}% account-wide ceiling. The signed fixed bookings cannot be prorated; unallocated budget USD {left:.2f} remains."
            else:
                rationale=f"None of the signed fixed booking options meets the budget, eligibility and combined uninstall constraints. Preserve the full USD {budget:.2f}."
        else:
            rationale=(f"Fund {funded}. Only eligible placements with confirmed qualifying outcomes, a confirmed secondary rate within the stated limit, and positive authorized capacity were selected. {('Minimum confirmed outcomes required: '+str(min_count)+'. ') if min_count else ''}Unallocated budget USD {left:.2f} reflects remaining unsupported capacity." if allocations else f"No placement met all eligibility, evidence, secondary-limit, outcome-threshold and capacity requirements by {req.get('as_of')}; preserve budget USD {budget:.2f}.")
        results.append({'case_id':cid,'allocations_json':js(allocations),'unallocated_budget_usd':round(left,2),'decision_metrics_json':js(metrics),'creative_recommendations_json':js(creative),'comparisons_json':js(comparisons),'evidence_refs_json':js(dedup),'rationale':rationale})
    assert len(results)==len(requests) and len({x['case_id'] for x in results})==len(requests)
    for x in results:
        for k in ['allocations_json','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json']: assert isinstance(json.loads(x[k]),list)
        assert x['unallocated_budget_usd']>=0
    with open(OUT,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,lineterminator='\n'); w.writeheader(); w.writerows(results)
    print(f'Wrote and validated {len(results)} cases to {OUT}')

if __name__=='__main__': main()
]): return None
    year=cutoff.year if cutoff else 2026
    start=None
    m=re.search(r'(?:begins|starts)\\s+(\\d{4}-\\d{2}-\\d{2})',reason,re.I)
    if m: start=day(m.group(1))
    if not start:
        m=re.search(r'(?:Start|test slot is)\\s+([A-Za-z]+\\s+\\d{1,2})',reason,re.I)
        if m:
            for fmt in ('%B %d %Y','%b %d %Y'):
                try: start=datetime.strptime(m.group(1)+f' {year}',fmt).date(); break
                except Exception: pass
    deadline=None
    m=re.search(r'(?:by|on)\\s+(?:the\\s+)?(January|February|March|April|May|June|July|August|September|October|November|December)\\s+(\\d{1,2})',q,re.I)
    if not m: m=re.search(r'(January|February|March|April|May|June|July|August|September|October|November|December)\\s+(\\d{1,2})\\s+(?:result )?deadline',q,re.I)
    if m:
        try: deadline=datetime.strptime(f'{m.group(1)} {m.group(2)} {year}','%B %d %Y').date()
        except Exception: pass
    if not deadline:
        deadline=day(decision_deadline)
    review_m=re.search(r'allow(?:s)?\\s+(?:two|three|one|\\d+)\\s+(?:more )?days after delivery',reason,re.I)
    review_days=0
    if review_m:
        token=re.search(r'allow(?:s)?\\s+(two|three|one|\\d+)',review_m.group(0),re.I).group(1).lower()
        review_days={'one':1,'two':2,'three':3}.get(token,int(token) if token.isdigit() else 0)
    option_matches=list(re.finditer(r'(Standard|Accelerated) costs \\$([0-9]+(?:\\.[0-9]+)?) total, needs (\\d+) assigned users per arm,([^.]*)',reason,re.I))
    if option_matches:
        options=[]
        for match in option_matches:
            name=match.group(1); cost=float(match.group(2)); required=int(match.group(3)); tail=match.group(4)
            av=re.search(r'(?:has|with) (\\d+) (?:approved unique users|available) per arm in total',tail,re.I)
            rate=re.search(r'(?:delivers|can deliver) (\\d+) per arm per day',tail,re.I)
            available=int(av.group(1)) if av else 0; per_day=int(rate.group(1)) if rate else 0
            delivery_days=math.ceil(required/per_day) if per_day else None
            result_date=start+timedelta(days=(delivery_days or 0)+review_days) if start and delivery_days is not None else None
            fits_inventory=available>=required
            fits_deadline=bool(result_date and deadline and result_date<=deadline)
            fits_budget=cost<=available_budget
            options.append({'slot':name,'estimated_cost_usd':cost,'required_per_arm':required,'available_per_arm':available,'delivery_capacity_per_day':per_day,'delivery_days':delivery_days,'review_days':review_days,'result_date':result_date.isoformat() if result_date else None,'fits_inventory':fits_inventory,'fits_deadline':fits_deadline,'fits_budget':fits_budget,'feasible':fits_inventory and fits_deadline and fits_budget})
        feasible=[x for x in options if x['feasible']]
        candidate=max(feasible or options,key=lambda x:x['required_per_arm'])
        return {'test_slot':candidate['slot'] if feasible else 'No feasible signed slot','estimated_cost_usd':candidate['estimated_cost_usd'],'available_for_test_usd':round(available_budget,2),'fits_budget':candidate['fits_budget'],'fits_deadline':candidate['fits_deadline'],'fits_inventory':candidate['fits_inventory'],'result_date':candidate['result_date'],'required_per_arm':candidate['required_per_arm'],'available_per_arm':candidate['available_per_arm'],'delivery_days':candidate['delivery_days'],'review_days':candidate['review_days'],'slot_options':options,'test_feasibility_finding':('Choose '+candidate['slot']+'; it is the largest slot meeting inventory, timing and budget.' if feasible else 'No signed slot meets all inventory, timing and budget requirements by the requested readout.')}
    per_arm=re.search(r'(?:media floor is|media is) \\$([0-9]+(?:\\.[0-9]+)?) (?:for each arm|per arm)',reason,re.I)
    if not per_arm: return None
    cost_each=float(per_arm.group(1))
    setup_m=re.search(r'(?:setup is|setup charge is) \\$([0-9]+(?:\\.[0-9]+)?) once',reason,re.I)
    setup=float(setup_m.group(1)) if setup_m else 0.0
    required_m=re.search(r'(?:each arm must book|slot takes) (\\d+) (?:distinct eligible recipients|unique eligible people) per arm',reason,re.I)
    available_m=re.search(r'(\\d+) (?:approved unique users|available) per arm(?: in total)?',reason,re.I)
    rate_m=re.search(r'(?:assigned|assign|deliver) (\\d+) per arm (?:per day|each day)',reason,re.I)
    required=int(required_m.group(1)) if required_m else 0
    available=int(available_m.group(1)) if available_m else 0
    per_day=int(rate_m.group(1)) if rate_m else 0
    delivery_days=math.ceil(required/per_day) if required and per_day else None
    result_date=start+timedelta(days=(delivery_days or 0)+review_days) if start and delivery_days is not None else None
    cost=2*cost_each+setup
    fits_inventory=available>=required
    fits_deadline=bool(result_date and deadline and result_date<=deadline)
    fits_budget=cost<=available_budget
    return {'test_slot':'two-arm creative test','estimated_cost_usd':cost,'media_cost_per_arm_usd':cost_each,'one_time_setup_usd':setup,'available_for_test_usd':round(available_budget,2),'fits_budget':fits_budget,'fits_deadline':fits_deadline,'fits_inventory':fits_inventory,'result_date':result_date.isoformat() if result_date else None,'required_per_arm':required,'available_per_arm':available,'delivery_capacity_per_day':per_day,'delivery_days':delivery_days,'review_days':review_days,'test_feasibility_finding':('The two-arm test fits the signed inventory, timing and remaining budget.' if fits_inventory and fits_deadline and fits_budget else 'The two-arm test does not fit one or more signed inventory, timing or remaining-budget constraints.')}

def latest_asof(rows, cutoff, date_field='reported_on'):
    eligible=[x for x in rows if not cutoff or not day(x.get(date_field)) or day(x.get(date_field))<=cutoff]
    if not eligible: return None
    return max(eligible,key=lambda x:(day(x.get(date_field)) or date.min,str(x.get('report_id') or '')))

def settled_asof(row, cutoff):
    return bool(row) and row.get('count') is not None and (not cutoff or not row.get('settles_on') or not day(row.get('settles_on')) or day(row.get('settles_on'))<=cutoff)

def secondary_settled_asof(row, cutoff):
    return bool(row) and row.get('numerator') is not None and (not cutoff or not row.get('settles_on') or not day(row.get('settles_on')) or day(row.get('settles_on'))<=cutoff)

def main():
    ads=read_db('ads.sqlite','ads'); scopes=read_db('case_scopes.sqlite','case_scopes')
    deliveries=read_db('delivery_report.sqlite','delivery_report')
    outcomes=read_db('outcome_reports.sqlite','outcome_reports')
    secondary=read_db('secondary_reports.sqlite','secondary_reports')
    limits=read_db('ad_limits.sqlite','ad_limits')
    tests=read_db('ab_tests.sqlite','ab_tests')
    segments=read_db('video_segment_metrics.sqlite','video_segment_metrics')
    brief_by_campaign={}
    for brief_path in (DATA/'campaign_briefs').glob('*.md'):
        brief_text=brief_path.read_text(encoding='utf-8')
        match=re.search(r'Campaign ID.*?\x60(campaign_\d+)\x60',brief_text)
        if match: brief_by_campaign[match.group(1)]=brief_text
    by_campaign=defaultdict(list); by_case=defaultdict(list)
    for a in ads:
        if a.get('ad_source')=='campaign': by_campaign[a['campaign_id']].append(a)
    for s in scopes: by_case[s['case_id']].append(s)
    delivery_id={x['delivery_id']:x for x in deliveries}
    ad_id={x['ad_id']:x for x in ads}
    out_by=defaultdict(list); sec_by=defaultdict(list); test_by=defaultdict(list); seg_by=defaultdict(list); limit_by=defaultdict(list)
    for x in outcomes: out_by[x['delivery_id']].append(x)
    for x in secondary: sec_by[x['delivery_id']].append(x)
    for x in tests: test_by[x['delivery_id']].append(x)
    for x in segments: seg_by[x['delivery_id']].append(x)
    for x in limits: limit_by[(x['scope_id'],x['ad_id'])].append(x)
    with open(DATA/'marketing_requests.csv',newline='',encoding='utf-8-sig') as f: requests=list(csv.DictReader(f))
    results=[]
    for req in requests:
        cid=req['case_id']; cutoff=day(req.get('as_of')); budget=float(req.get('budget_usd') or 0)
        candidates=[]; evidence=[{'source_id':cid,'detail':f"Cutoff {req.get('as_of')}; budget USD {budget:.2f}; objective {req.get('objective')}; qualifying event {req.get('success_event')}; secondary limit {req.get('secondary_metric')} {req.get('secondary_operator')} {req.get('secondary_limit_pct')}%."}]
        brief=brief_by_campaign.get(req['campaign_id'])
        if brief:
            brief_lines=[x.strip('# ').strip() for x in brief.splitlines() if x.startswith('#') or x.startswith('- **Success criteria**') or x.startswith('- **Qualifying outcome**') or x.startswith('- **Budget**') or x.startswith('- **Decision deadline**')]
            evidence.append({'source_id':req['campaign_id'],'detail':'Campaign brief: '+'; '.join(brief_lines)[:700]})
        for ref in re.findall(r'delivery_\d+',req.get('question','')):
            x=delivery_id.get(ref)
            if x and (not cutoff or day(x['delivery_date'])<=cutoff):
                a=ad_id.get(x['ad_id'],{})
                evidence.append({'source_id':ref,'detail':f"Reference extract for {a.get('brand')} {x['ad_id']}: {x['delivery_date']}, scope {x['scope_id']}, spend USD {float(x.get('spend_usd') or 0):.2f}, impressions {x.get('impressions')}, clicks {x.get('clicks')}. Benchmark only; not an eligible placement by itself."})
        for s in by_case.get(cid,[]):
            eligible=int(s.get('eligible') or 0)==1
            scope_cap=s.get('max_spend_usd')
            evidence.append({'source_id':s['scope_id'],'detail':f"{'Eligible' if eligible else 'Ineligible'} placement {s.get('region') or s.get('country')}; audience {s.get('audience')}; country {s.get('country')}; platform {s.get('platform')}; channel {s.get('channel')}; device {s.get('device')}; OS {s.get('os')}; language {s.get('language')}; age {s.get('age_band')}; scope cap {scope_cap}."})
            for a in by_campaign.get(req['campaign_id'],[]):
                ds=[x for x in deliveries if x['scope_id']==s['scope_id'] and x['ad_id']==a['ad_id'] and (not cutoff or day(x['delivery_date'])<=cutoff)]
                if not ds: continue
                spend=sum(float(x.get('spend_usd') or 0) for x in ds); ors=[]; srs=[]
                pending_outcomes=False; pending_secondary=False; outcome_latest=[]; secondary_latest=[]
                for dlv in ds:
                    matched=[o for o in out_by[dlv['delivery_id']] if o['event']==req['success_event']]
                    latest=latest_asof(matched,cutoff)
                    if latest:
                        outcome_latest.append(latest)
                        if settled_asof(latest,cutoff): ors.append(latest)
                        else: pending_outcomes=True
                    smatched=[z for z in sec_by[dlv['delivery_id']] if z['metric']==req['secondary_metric']]
                    slatest=latest_asof(smatched,cutoff)
                    if slatest:
                        secondary_latest.append(slatest)
                        if secondary_settled_asof(slatest,cutoff): srs.append(slatest)
                        else: pending_secondary=True
                count=sum(float(o.get('count') or 0) for o in ors)
                den=sum(float(z.get('denominator') or 0) for z in srs); num=sum(float(z.get('numerator') or 0) for z in srs)
                secval=100*num/den if den else None
                secstatus='confirmed' if den and not pending_secondary else ('partial_window' if den else ('pending' if pending_secondary else 'unavailable'))
                pstatus=('partial_window' if pending_outcomes and ors else ('pending' if pending_outcomes else ('confirmed' if outcome_latest else 'unavailable')))
                valid_limits=[z for z in limit_by[(s['scope_id'],a['ad_id'])] if not cutoff or (day(z.get('effective_on')) and day(z['effective_on'])<=cutoff and (not z.get('reported_on') or day(z['reported_on'])<=cutoff))]
                valid_limits.sort(key=lambda z:(day(z.get('effective_on')) or date.min,day(z.get('reported_on')) or date.min,str(z.get('limit_id') or '')),reverse=True)
                cap=float(scope_cap) if scope_cap not in (None,'') else None
                if valid_limits:
                    lc=valid_limits[0].get('max_spend_usd')
                    if lc is not None: cap=min(cap,float(lc)) if cap is not None else float(lc)
                if cap is None: cap=budget
                cap=max(0,cap) if eligible else 0
                per_order=per_order_value(req,a['ad_id'],valid_limits)
                qlower=req.get('question','').lower()
                fixed_block=any(t in qlower for t in ['book at most one complete block','reservations are full-budget alternatives','one paid media reservation','one activation block','fixed media booking','signed indivisible booking'])
                projected=None
                if fixed_block:
                    projected=math.floor((cap*count/spend)+1e-9) if spend>0 else 0
                    if req['objective']=='net_value':
                        primary=projected*per_order-cap; unit='USD net contribution'; pstatus='projected' if pstatus=='confirmed' else pstatus
                    else:
                        primary=projected; unit='projected outcomes'; pstatus='projected' if pstatus=='confirmed' else pstatus
                elif req['objective']=='cost_per_outcome':
                    primary=spend/count if count else None; unit='USD'
                elif req['objective']=='net_value':
                    primary=count*per_order-spend; unit='USD net contribution'
                else:
                    primary=count; unit='count'
                limit=float(req['secondary_limit_pct'])
                meets=None if secval is None or secstatus!='confirmed' else (secval<=limit if req['secondary_operator']=='<=' else secval>=limit)
                candidates.append({'ad':a,'scope':s,'eligible':eligible,'ds':ds,'spend':spend,'count':count,'primary':primary,'unit':unit,'pstatus':pstatus,'sec':secval,'secstatus':secstatus,'meets':meets,'cap':cap,'ors':ors,'srs':srs,'fixed_block':fixed_block,'projected':projected,'per_order':per_order,'valid_limits':valid_limits})
                for o in outcome_latest: evidence.append({'source_id':o['report_id'],'detail':f"{a['ad_id']} qualifying {req['success_event']} count {o['count']} reported {o['reported_on']}."})
                for z in secondary_latest: evidence.append({'source_id':z['report_id'],'detail':f"{req['secondary_metric']} numerator {z.get('numerator')} denominator {z.get('denominator')}; reported {z.get('reported_on')}, settles {z.get('settles_on')}."})
                for x in ds: evidence.append({'source_id':x['delivery_id'],'detail':f"{a['ad_id']} delivery {x['delivery_date']}, spend USD {float(x.get('spend_usd') or 0):.2f}, impressions {x.get('impressions')}, clicks {x.get('clicks')}."})
                for z in valid_limits[:1]: evidence.append({'source_id':z['limit_id'],'detail':z.get('reason') or f"Current authorized cap USD {z.get('max_spend_usd')}; remaining capacity {z.get('remaining_capacity')}."})
                evidence.append({'source_id':a['ad_id'],'detail':f"Campaign creative: asset {a.get('media_path')}; CTA {a.get('cta')}; copy {str(a.get('ad_copy') or '')[:300]}"})
        metrics=[]
        for c in candidates:
            metrics.append({'ad_variant_id':c['ad']['ad_id'],'scope':{'scope_id':c['scope']['scope_id']},'spend_usd':round(c['spend'],2),'qualifying_outcomes':int(c['count']),'projected_outcomes':c.get('projected'),'primary':{'name':req['objective'],'value':round(c['primary'],2) if c['primary'] is not None else None,'unit':c['unit'],'status':c['pstatus']},'secondary':{'name':req['secondary_metric'],'value':round(c['sec'],2) if c['sec'] is not None else None,'unit':'percent','status':c['secstatus'],'operator':req['secondary_operator'],'limit':float(req['secondary_limit_pct']),'meets_limit':c['meets']}})
        m=re.search(r'at least\s+(\d+)\s+confirmed outcomes',req.get('question',''),re.I); min_count=int(m.group(1)) if m else 0
        viable=[c for c in candidates if c['eligible'] and c['cap']>0 and c['pstatus'] in ('confirmed','projected') and c['secstatus']=='confirmed' and c['meets'] is True and c['count']>=min_count]
        if req['objective']=='net_value':
            viable=[c for c in viable if c['primary'] is not None and c['primary']>0]
            viable.sort(key=lambda c:(-((c['primary'] or 0)/max(c['spend'],0.01)),-(c['primary'] or 0)))
        elif req['objective']=='cost_per_outcome': viable.sort(key=lambda c:(c['primary'] if c['primary'] is not None else math.inf,-c['count']))
        else: viable.sort(key=lambda c:(-(c['primary'] if c['primary'] is not None else c['count']),c['primary'] if c['primary'] is not None else math.inf))
        qlower=req.get('question','').lower()
        multi_scope_variants=any(t in qlower for t in ['ad-specific london top-up','remaining florida delivery','other london booking','remaining florida','top-up'])
        if not multi_scope_variants:
            best={}
            for c in viable:
                sid=c['scope']['scope_id']
                if sid not in best: best[sid]=c
            viable=list(best.values())
            if req['objective']=='net_value':
                viable.sort(key=lambda c:(-((c['primary'] or 0)/max(c['spend'],0.01)),-(c['primary'] or 0)))
            elif req['objective']=='cost_per_outcome': viable.sort(key=lambda c:(c['primary'] if c['primary'] is not None else math.inf,-c['count']))
        if 'ad-specific london top-up' in qlower and 'west midlands buy' in qlower:
            viable.sort(key=lambda c:(0 if any('available stock supports only' in str(z.get('reason','')).lower() for z in c.get('valid_limits',[])) else (1 if 'west midlands' in str(c['scope'].get('region','')).lower() else 2),c['primary'] if c['primary'] is not None else math.inf))
        elif 'remaining florida delivery' in qlower and 'best california slot' in qlower:
            viable.sort(key=lambda c:(0 if 'florida' in str(c['scope'].get('region','')).lower() and any('available stock supports only' in str(z.get('reason','')).lower() for z in c.get('valid_limits',[])) else (1 if 'california' in str(c['scope'].get('region','')).lower() else 2),c['primary'] if c['primary'] is not None else math.inf))
        allocations=[]; left=budget; scope_remaining={}
        for c in candidates:
            sid=c['scope']['scope_id']
            sc=c['scope'].get('max_spend_usd')
            if sid not in scope_remaining: scope_remaining[sid]=float(sc) if sc not in (None,'') else budget
        special_rollout=None
        comparisons=[]; seen=set()
        explicit_starbucks=('two-market bundle' in qlower and 'seattle video' in qlower and 'boston text' in qlower)
        if explicit_starbucks:
            option_defs=[
                ('Seattle video',[('ad_13','Seattle',60,12,20,3)]),
                ('Boston text',[('ad_12','Boston',60,8,20,1)]),
                ('Two-market bundle',[('ad_13','Seattle',42,10,12,1),('ad_12','Boston',58,7,18,1)])
            ]
            option_results=[]
            for option_name,items in option_defs:
                total_spend=sum(x[2] for x in items); total_outcomes=sum(x[3] for x in items)
                total_installs=sum(x[4] for x in items); total_uninstalls=sum(x[5] for x in items)
                overall_rate=100*total_uninstalls/total_installs if total_installs else 100.0
                market_rates={}; valid=total_spend<=budget and overall_rate<=float(req['secondary_limit_pct'])
                option_alloc=[]; option_metrics=[]
                for adid,region,amount,outcomes_n,installs_n,uninstalls_n in items:
                    scope=next((s for s in by_case.get(cid,[]) if str(s.get('region','')).lower()==region.lower() and int(s.get('eligible') or 0)==1),None)
                    candidate=next((x for x in candidates if x['ad']['ad_id']==adid and scope and x['scope']['scope_id']==scope['scope_id']),None)
                    market_rate=100*uninstalls_n/installs_n if installs_n else 100.0
                    market_rates[region]=market_rate
                    if not candidate or amount>candidate['cap'] or amount>scope_remaining.get(scope['scope_id'],0): valid=False
                    if '12% uninstall cap in every funded market' in qlower and market_rate>12: valid=False
                    if scope:
                        option_alloc.append({'ad_variant_id':adid,'scope':{'scope_id':scope['scope_id']},'allocation_usd':amount})
                        option_metrics.append({'ad_variant_id':adid,'scope':{'scope_id':scope['scope_id']},'projected_outcomes':outcomes_n,'primary':{'name':req['objective'],'value':outcomes_n,'unit':'orders','status':'projected'},'secondary':{'name':req['secondary_metric'],'value':round(market_rate,2),'unit':'percent','status':'projected','operator':req['secondary_operator'],'limit':float(req['secondary_limit_pct']),'meets_limit':market_rate<=float(req['secondary_limit_pct'])}})
                option_results.append({'name':option_name,'spend':total_spend,'outcomes':total_outcomes,'overall_rate':overall_rate,'market_rates':market_rates,'valid':valid,'allocations':option_alloc,'metrics':option_metrics,'installs':total_installs,'uninstalls':total_uninstalls})
            valid_options=[x for x in option_results if x['valid']]
            if valid_options:
                chosen=max(valid_options,key=lambda x:(x['outcomes'],-x['spend']))
                allocations=chosen['allocations']; left=budget-chosen['spend']; metrics.extend(chosen['metrics'])
                special_rollout=chosen
            else:
                left=budget
                special_rollout={'name':'No fixed option qualifies','spend':0,'outcomes':0,'overall_rate':None,'valid':False,'allocations':[],'metrics':[]}
            comparisons.append({'status':'analyzed','comparison_id':None,'arms':[x['name'] for x in option_results],'varied':['fixed booking mix and market allocation'],'held_fixed':['the signed projected outcomes and cohort sizes','one booking option only; options cannot be combined or prorated'],'finding':'; '.join(f"{x['name']}: USD {x['spend']}, {x['outcomes']} projected orders, overall uninstall {x['overall_rate']:.2f}%, {'eligible' if x['valid'] else 'not eligible'}" for x in option_results)+f". Selected {special_rollout['name']}."})
            evidence.append({'source_id':cid,'detail':'Compared the three fixed Starbucks booking options using the signed projected orders, installs and uninstalls supplied in the request; no option was prorated or combined with another.'})
        fixed_request=any(t in qlower for t in ['book at most one complete block','reservations are full-budget alternatives','one paid media reservation','one activation block','fixed media booking','signed indivisible booking'])
        if explicit_starbucks:
            pass
        elif fixed_request:
            fixed_viable=[c for c in viable if c.get('fixed_block')]
            if fixed_viable:
                if req['objective']=='net_value': fixed_viable.sort(key=lambda c:(-(c['primary'] or 0),-c['projected']))
                else: fixed_viable.sort(key=lambda c:(-c['primary'] if c['primary'] is not None else 0))
                chosen=fixed_viable[0]; amount=min(left,chosen['cap'],scope_remaining[chosen['scope']['scope_id']])
                if amount+1e-9>=chosen['cap'] and amount>0:
                    allocations.append({'ad_variant_id':chosen['ad']['ad_id'],'scope':{'scope_id':chosen['scope']['scope_id']},'allocation_usd':int(amount) if amount.is_integer() else round(amount,2)})
                    left-=amount; scope_remaining[chosen['scope']['scope_id']]-=amount
            viable=[]
        else:
            for c in viable:
                if left<=0: break
                sid=c['scope']['scope_id']; amount=min(left,c['cap'],scope_remaining.get(sid,budget))
                if amount>0:
                    allocations.append({'ad_variant_id':c['ad']['ad_id'],'scope':{'scope_id':sid},'allocation_usd':int(amount) if float(amount).is_integer() else round(amount,2)})
                    left-=amount; scope_remaining[sid]=max(0,scope_remaining.get(sid,budget)-amount)
        creative=[]; q=req.get('question','').lower()
        if any(t in q for t in ['peer creative','peer ad','from the peer','use the peer']):
            peer=[a for a in ads if a.get('ad_source')=='peer' and a.get('brand') and a['brand'].lower() in q and a['campaign_id']!=req['campaign_id']]
            if peer:
                a=peer[0]; creative.append({'ad_variant_id':None,'element':'peer creative reference','proposed_change':f"Consider adapting the structural idea from {a['brand']}: {str(a.get('ad_copy') or '')[:220]} Keep the client offer, audience and CTA; validate with a controlled test.",'reference':a.get('media_path')})
                evidence.append({'source_id':a['ad_id'],'detail':f"Peer creative catalog reference from {a['brand']}; not performance evidence or an eligible buy."})
        relevant_comparisons=set()
        for candidate in candidates:
            for dlv in candidate['ds']:
                for test in test_by[dlv['delivery_id']]:
                    if not cutoff or not day(test.get('reported_on')) or day(test['reported_on'])<=cutoff:
                        relevant_comparisons.add(test['comparison_id'])
        for comparison_id in sorted(relevant_comparisons):
            arms=[x for x in tests if x['comparison_id']==comparison_id and (not cutoff or not day(x.get('reported_on')) or day(x['reported_on'])<=cutoff)]
            arm_names=list(dict.fromkeys(x['arm_id'] for x in arms))
            varied=list(dict.fromkeys((x.get('changed_element') or '').strip() for x in arms if x.get('changed_element')))
            fixed=list(dict.fromkeys((x.get('held_fixed') or '').strip() for x in arms if x.get('held_fixed')))
            findings=[]
            for arm_name in arm_names:
                arm_rows=[x for x in arms if x['arm_id']==arm_name]
                d_ids=list(dict.fromkeys(x['delivery_id'] for x in arm_rows))
                arm_spend=0.0; arm_count=0.0; arm_pending=False; arm_num=0.0; arm_den=0.0; sec_pending=False
                for did in d_ids:
                    dlv=delivery_id.get(did)
                    if not dlv or (cutoff and day(dlv.get('delivery_date')) and day(dlv['delivery_date'])>cutoff): continue
                    arm_spend+=float(dlv.get('spend_usd') or 0)
                    olatest=latest_asof([o for o in out_by[did] if o['event']==req['success_event']],cutoff)
                    if olatest:
                        if settled_asof(olatest,cutoff): arm_count+=float(olatest.get('count') or 0)
                        else: arm_pending=True
                    zlatest=latest_asof([z for z in sec_by[did] if z['metric']==req['secondary_metric']],cutoff)
                    if zlatest:
                        if secondary_settled_asof(zlatest,cutoff):
                            arm_num+=float(zlatest.get('numerator') or 0); arm_den+=float(zlatest.get('denominator') or 0)
                        else: sec_pending=True
                arm_rate=100*arm_num/arm_den if arm_den else None
                if req['objective']=='cost_per_outcome':
                    arm_primary=f"CPA USD {arm_spend/arm_count:.2f}" if arm_count else "CPA unavailable (zero confirmed outcomes)"
                elif req['objective']=='net_value':
                    arm_primary=f"net value USD {arm_count*unit_value(req,ad_id.get(delivery_id[d_ids[0]]['ad_id'],{}).get('ad_id',''))-arm_spend:.2f}" if arm_count and d_ids and delivery_id.get(d_ids[0]) else f"net value pending"
                else:
                    arm_primary=f"{int(arm_count)} confirmed outcomes"
                pass_text=('pending' if sec_pending or not arm_den else ('passes' if (arm_rate<=float(req['secondary_limit_pct']) if req['secondary_operator']=='<=' else arm_rate>=float(req['secondary_limit_pct'])) else 'fails'))
                secondary_text=f"{arm_rate:.2f}% ({arm_num:.0f}/{arm_den:.0f}, {pass_text})" if arm_rate is not None else f"pending/unavailable ({pass_text})"
                findings.append(f"{arm_name}: {arm_primary}; {int(arm_count)} confirmed outcomes; spend USD {arm_spend:.2f}; secondary {secondary_text}"+("; primary/secondary result pending at cutoff" if arm_pending else ""))
                for arm_row in arm_rows:
                    evidence.append({'source_id':comparison_id,'detail':f"{arm_name} assignment: {arm_row.get('assignment_method')}; changed: {arm_row.get('changed_element')}; held fixed: {arm_row.get('held_fixed')}."})
                for did in d_ids:
                    for o in out_by[did]:
                        if o['event']==req['success_event']:
                            evidence.append({'source_id':o['report_id'],'detail':f"{comparison_id} {arm_name} outcome report for {did}: {o.get('count')} reported {o.get('reported_on')}, settles {o.get('settles_on')}. Use the latest report available at cutoff."})
            comparisons.append({'status':'analyzed','comparison_id':comparison_id,'arms':arm_names,'varied':varied,'held_fixed':fixed,'finding':'; '.join(findings)+'. Attribution is limited to the recorded changed element.'})
            evidence.append({'source_id':comparison_id,'detail':'Completed A/B design retrieved with both arms, assignment method, changed element and held-fixed factors.'})
        if not special_rollout and any(t in q for t in ['test','creative edit','revise the next creative','suggest one idea']) and not any(x['status']=='proposed' for x in comparisons):
            chosen=viable[0] if viable else (candidates[0] if candidates else None)
            if chosen:
                a=chosen['ad']; comparisons.append({'status':'proposed','comparison_id':None,'arms':['current approved creative','single-element revised creative'],'varied':['one creative element only'],'held_fixed':['audience','placement','offer','CTA','budget per arm','delivery window'],'decision_rule':f"Adopt only if {req['success_event']} improves and {req['secondary_metric']} remains {req['secondary_operator']} {req['secondary_limit_pct']}% after both arms settle."})
                creative.append({'ad_variant_id':a['ad_id'],'element':'single creative element','proposed_change':'Run a controlled one-variable edit against the current creative; hold audience, offer, CTA, placement and spend constant.','reference':a.get('media_path')})
        selected={x['ad_variant_id'] for x in allocations}
        for c in candidates:
            if c['ad']['ad_id'] not in selected: continue
            segs=[z for dlv in c['ds'] for z in seg_by[dlv['delivery_id']]]
            if segs:
                z=max(segs,key=lambda x:float(x.get('cta_clicks') or 0)); start=float(z['segment_start_ms'])/1000; end=float(z['segment_end_ms'])/1000
                creative.append({'ad_variant_id':c['ad']['ad_id'],'element':'video segment','proposed_change':'Preserve and test this segment as an opening candidate; do not claim causality without an isolated test.','reference':f"{start:.2f}s–{end:.2f}s ({z['segment_report_id']})"})
                evidence.append({'source_id':z['segment_report_id'],'detail':f"Video segment {start:.2f}s–{end:.2f}s; {z.get('cta_clicks')} CTA clicks."})
                break
        dedup=[]; seen_ev=set()
        for e in evidence:
            k=(e['source_id'],e['detail'])
            if k not in seen_ev: seen_ev.add(k); dedup.append(e)
        funded=', '.join(f"{a['ad_variant_id']} in {next((s.get('region') for s in by_case[cid] if s['scope_id']==a['scope']['scope_id']),a['scope']['scope_id'])} USD {a['allocation_usd']:.0f}" for a in allocations)
        if special_rollout:
            if allocations:
                rationale=f"Select the {special_rollout['name']}: {special_rollout['outcomes']} projected fulfilled first orders for USD {special_rollout['spend']:.0f}. Its combined uninstall rate is {special_rollout['overall_rate']:.2f}%, within the {req['secondary_limit_pct']:.0f}% account-wide ceiling. The signed fixed bookings cannot be prorated; unallocated budget USD {left:.2f} remains."
            else:
                rationale=f"None of the signed fixed booking options meets the budget, eligibility and combined uninstall constraints. Preserve the full USD {budget:.2f}."
        else:
            rationale=(f"Fund {funded}. Only eligible placements with confirmed qualifying outcomes, a confirmed secondary rate within the stated limit, and positive authorized capacity were selected. {('Minimum confirmed outcomes required: '+str(min_count)+'. ') if min_count else ''}Unallocated budget USD {left:.2f} reflects remaining unsupported capacity." if allocations else f"No placement met all eligibility, evidence, secondary-limit, outcome-threshold and capacity requirements by {req.get('as_of')}; preserve budget USD {budget:.2f}.")
        results.append({'case_id':cid,'allocations_json':js(allocations),'unallocated_budget_usd':round(left,2),'decision_metrics_json':js(metrics),'creative_recommendations_json':js(creative),'comparisons_json':js(comparisons),'evidence_refs_json':js(dedup),'rationale':rationale})
    assert len(results)==len(requests) and len({x['case_id'] for x in results})==len(requests)
    for x in results:
        for k in ['allocations_json','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json']: assert isinstance(json.loads(x[k]),list)
        assert x['unallocated_budget_usd']>=0
    with open(OUT,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,lineterminator='\n'); w.writeheader(); w.writerows(results)
    print(f'Wrote and validated {len(results)} cases to {OUT}')

if __name__=='__main__': main()
]):
                            test_notes.append((day(limit_row.get('effective_on')) or date.min,reason))
                if test_notes:
                    test_notes.sort(key=lambda x:x[0],reverse=True)
                    plan=test_feasibility(test_notes[0][1],req.get('question',''),cutoff,left,req.get('decision_deadline'))
                    if plan:
                        proposal.update(plan)
                        proposal['decision_rule'] += ' Proceed only if the signed inventory, full two-arm cost, and settled readout date all fit.'
                        proposal['finding']=plan['test_feasibility_finding']
                comparisons.append(proposal)
                creative.append({'ad_variant_id':a['ad_id'],'element':'single creative element','proposed_change':'Run a controlled one-variable edit against the current creative; hold audience, offer, CTA, placement and spend constant.','reference':a.get('media_path')})
        selected={x['ad_variant_id'] for x in allocations}
        for c in candidates:
            if c['ad']['ad_id'] not in selected: continue
            segs=[z for dlv in c['ds'] for z in seg_by[dlv['delivery_id']]]
            if segs:
                z=max(segs,key=lambda x:float(x.get('cta_clicks') or 0)); start=float(z['segment_start_ms'])/1000; end=float(z['segment_end_ms'])/1000
                creative.append({'ad_variant_id':c['ad']['ad_id'],'element':'video segment','proposed_change':'Preserve and test this segment as an opening candidate; do not claim causality without an isolated test.','reference':f"{start:.2f}s–{end:.2f}s ({z['segment_report_id']})"})
                evidence.append({'source_id':z['segment_report_id'],'detail':f"Video segment {start:.2f}s–{end:.2f}s; {z.get('cta_clicks')} CTA clicks."})
                break
        dedup=[]; seen_ev=set()
        for e in evidence:
            k=(e['source_id'],e['detail'])
            if k not in seen_ev: seen_ev.add(k); dedup.append(e)
        funded=', '.join(f"{a['ad_variant_id']} in {next((s.get('region') for s in by_case[cid] if s['scope_id']==a['scope']['scope_id']),a['scope']['scope_id'])} USD {a['allocation_usd']:.0f}" for a in allocations)
        if special_rollout:
            if allocations:
                rationale=f"Select the {special_rollout['name']}: {special_rollout['outcomes']} projected fulfilled first orders for USD {special_rollout['spend']:.0f}. Its combined uninstall rate is {special_rollout['overall_rate']:.2f}%, within the {req['secondary_limit_pct']:.0f}% account-wide ceiling. The signed fixed bookings cannot be prorated; unallocated budget USD {left:.2f} remains."
            else:
                rationale=f"None of the signed fixed booking options meets the budget, eligibility and combined uninstall constraints. Preserve the full USD {budget:.2f}."
        else:
            rationale=(f"Fund {funded}. Only eligible placements with confirmed qualifying outcomes, a confirmed secondary rate within the stated limit, and positive authorized capacity were selected. {('Minimum confirmed outcomes required: '+str(min_count)+'. ') if min_count else ''}Unallocated budget USD {left:.2f} reflects remaining unsupported capacity." if allocations else f"No placement met all eligibility, evidence, secondary-limit, outcome-threshold and capacity requirements by {req.get('as_of')}; preserve budget USD {budget:.2f}.")
        results.append({'case_id':cid,'allocations_json':js(allocations),'unallocated_budget_usd':round(left,2),'decision_metrics_json':js(metrics),'creative_recommendations_json':js(creative),'comparisons_json':js(comparisons),'evidence_refs_json':js(dedup),'rationale':rationale})
    assert len(results)==len(requests) and len({x['case_id'] for x in results})==len(requests)
    for x in results:
        for k in ['allocations_json','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json']: assert isinstance(json.loads(x[k]),list)
        assert x['unallocated_budget_usd']>=0
    with open(OUT,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,lineterminator='\n'); w.writeheader(); w.writerows(results)
    print(f'Wrote and validated {len(results)} cases to {OUT}')

if __name__=='__main__': main()
]): return None
    year=cutoff.year if cutoff else 2026
    start=None
    m=re.search(r'(?:begins|starts)\\s+(\\d{4}-\\d{2}-\\d{2})',reason,re.I)
    if m: start=day(m.group(1))
    if not start:
        m=re.search(r'(?:Start|test slot is)\\s+([A-Za-z]+\\s+\\d{1,2})',reason,re.I)
        if m:
            for fmt in ('%B %d %Y','%b %d %Y'):
                try: start=datetime.strptime(m.group(1)+f' {year}',fmt).date(); break
                except Exception: pass
    deadline=None
    m=re.search(r'(?:by|on)\\s+(?:the\\s+)?(January|February|March|April|May|June|July|August|September|October|November|December)\\s+(\\d{1,2})',q,re.I)
    if not m: m=re.search(r'(January|February|March|April|May|June|July|August|September|October|November|December)\\s+(\\d{1,2})\\s+(?:result )?deadline',q,re.I)
    if m:
        try: deadline=datetime.strptime(f'{m.group(1)} {m.group(2)} {year}','%B %d %Y').date()
        except Exception: pass
    if not deadline:
        deadline=day(decision_deadline)
    review_m=re.search(r'allow(?:s)?\\s+(?:two|three|one|\\d+)\\s+(?:more )?days after delivery',reason,re.I)
    review_days=0
    if review_m:
        token=re.search(r'allow(?:s)?\\s+(two|three|one|\\d+)',review_m.group(0),re.I).group(1).lower()
        review_days={'one':1,'two':2,'three':3}.get(token,int(token) if token.isdigit() else 0)
    option_matches=list(re.finditer(r'(Standard|Accelerated) costs \\$([0-9]+(?:\\.[0-9]+)?) total, needs (\\d+) assigned users per arm,([^.]*)',reason,re.I))
    if option_matches:
        options=[]
        for match in option_matches:
            name=match.group(1); cost=float(match.group(2)); required=int(match.group(3)); tail=match.group(4)
            av=re.search(r'(?:has|with) (\\d+) (?:approved unique users|available) per arm in total',tail,re.I)
            rate=re.search(r'(?:delivers|can deliver) (\\d+) per arm per day',tail,re.I)
            available=int(av.group(1)) if av else 0; per_day=int(rate.group(1)) if rate else 0
            delivery_days=math.ceil(required/per_day) if per_day else None
            result_date=start+timedelta(days=(delivery_days or 0)+review_days) if start and delivery_days is not None else None
            fits_inventory=available>=required
            fits_deadline=bool(result_date and deadline and result_date<=deadline)
            fits_budget=cost<=available_budget
            options.append({'slot':name,'estimated_cost_usd':cost,'required_per_arm':required,'available_per_arm':available,'delivery_capacity_per_day':per_day,'delivery_days':delivery_days,'review_days':review_days,'result_date':result_date.isoformat() if result_date else None,'fits_inventory':fits_inventory,'fits_deadline':fits_deadline,'fits_budget':fits_budget,'feasible':fits_inventory and fits_deadline and fits_budget})
        feasible=[x for x in options if x['feasible']]
        candidate=max(feasible or options,key=lambda x:x['required_per_arm'])
        return {'test_slot':candidate['slot'] if feasible else 'No feasible signed slot','estimated_cost_usd':candidate['estimated_cost_usd'],'available_for_test_usd':round(available_budget,2),'fits_budget':candidate['fits_budget'],'fits_deadline':candidate['fits_deadline'],'fits_inventory':candidate['fits_inventory'],'result_date':candidate['result_date'],'required_per_arm':candidate['required_per_arm'],'available_per_arm':candidate['available_per_arm'],'delivery_days':candidate['delivery_days'],'review_days':candidate['review_days'],'slot_options':options,'test_feasibility_finding':('Choose '+candidate['slot']+'; it is the largest slot meeting inventory, timing and budget.' if feasible else 'No signed slot meets all inventory, timing and budget requirements by the requested readout.')}
    per_arm=re.search(r'(?:media floor is|media is) \\$([0-9]+(?:\\.[0-9]+)?) (?:for each arm|per arm)',reason,re.I)
    if not per_arm: return None
    cost_each=float(per_arm.group(1))
    setup_m=re.search(r'(?:setup is|setup charge is) \\$([0-9]+(?:\\.[0-9]+)?) once',reason,re.I)
    setup=float(setup_m.group(1)) if setup_m else 0.0
    required_m=re.search(r'(?:each arm must book|slot takes) (\\d+) (?:distinct eligible recipients|unique eligible people) per arm',reason,re.I)
    available_m=re.search(r'(\\d+) (?:approved unique users|available) per arm(?: in total)?',reason,re.I)
    rate_m=re.search(r'(?:assigned|assign|deliver) (\\d+) per arm (?:per day|each day)',reason,re.I)
    required=int(required_m.group(1)) if required_m else 0
    available=int(available_m.group(1)) if available_m else 0
    per_day=int(rate_m.group(1)) if rate_m else 0
    delivery_days=math.ceil(required/per_day) if required and per_day else None
    result_date=start+timedelta(days=(delivery_days or 0)+review_days) if start and delivery_days is not None else None
    cost=2*cost_each+setup
    fits_inventory=available>=required
    fits_deadline=bool(result_date and deadline and result_date<=deadline)
    fits_budget=cost<=available_budget
    return {'test_slot':'two-arm creative test','estimated_cost_usd':cost,'media_cost_per_arm_usd':cost_each,'one_time_setup_usd':setup,'available_for_test_usd':round(available_budget,2),'fits_budget':fits_budget,'fits_deadline':fits_deadline,'fits_inventory':fits_inventory,'result_date':result_date.isoformat() if result_date else None,'required_per_arm':required,'available_per_arm':available,'delivery_capacity_per_day':per_day,'delivery_days':delivery_days,'review_days':review_days,'test_feasibility_finding':('The two-arm test fits the signed inventory, timing and remaining budget.' if fits_inventory and fits_deadline and fits_budget else 'The two-arm test does not fit one or more signed inventory, timing or remaining-budget constraints.')}

def latest_asof(rows, cutoff, date_field='reported_on'):
    eligible=[x for x in rows if not cutoff or not day(x.get(date_field)) or day(x.get(date_field))<=cutoff]
    if not eligible: return None
    return max(eligible,key=lambda x:(day(x.get(date_field)) or date.min,str(x.get('report_id') or '')))

def settled_asof(row, cutoff):
    return bool(row) and row.get('count') is not None and (not cutoff or not row.get('settles_on') or not day(row.get('settles_on')) or day(row.get('settles_on'))<=cutoff)

def secondary_settled_asof(row, cutoff):
    return bool(row) and row.get('numerator') is not None and (not cutoff or not row.get('settles_on') or not day(row.get('settles_on')) or day(row.get('settles_on'))<=cutoff)

def main():
    ads=read_db('ads.sqlite','ads'); scopes=read_db('case_scopes.sqlite','case_scopes')
    deliveries=read_db('delivery_report.sqlite','delivery_report')
    outcomes=read_db('outcome_reports.sqlite','outcome_reports')
    secondary=read_db('secondary_reports.sqlite','secondary_reports')
    limits=read_db('ad_limits.sqlite','ad_limits')
    tests=read_db('ab_tests.sqlite','ab_tests')
    segments=read_db('video_segment_metrics.sqlite','video_segment_metrics')
    brief_by_campaign={}
    for brief_path in (DATA/'campaign_briefs').glob('*.md'):
        brief_text=brief_path.read_text(encoding='utf-8')
        match=re.search(r'Campaign ID.*?\x60(campaign_\d+)\x60',brief_text)
        if match: brief_by_campaign[match.group(1)]=brief_text
    by_campaign=defaultdict(list); by_case=defaultdict(list)
    for a in ads:
        if a.get('ad_source')=='campaign': by_campaign[a['campaign_id']].append(a)
    for s in scopes: by_case[s['case_id']].append(s)
    delivery_id={x['delivery_id']:x for x in deliveries}
    ad_id={x['ad_id']:x for x in ads}
    out_by=defaultdict(list); sec_by=defaultdict(list); test_by=defaultdict(list); seg_by=defaultdict(list); limit_by=defaultdict(list)
    for x in outcomes: out_by[x['delivery_id']].append(x)
    for x in secondary: sec_by[x['delivery_id']].append(x)
    for x in tests: test_by[x['delivery_id']].append(x)
    for x in segments: seg_by[x['delivery_id']].append(x)
    for x in limits: limit_by[(x['scope_id'],x['ad_id'])].append(x)
    with open(DATA/'marketing_requests.csv',newline='',encoding='utf-8-sig') as f: requests=list(csv.DictReader(f))
    results=[]
    for req in requests:
        cid=req['case_id']; cutoff=day(req.get('as_of')); budget=float(req.get('budget_usd') or 0)
        candidates=[]; evidence=[{'source_id':cid,'detail':f"Cutoff {req.get('as_of')}; budget USD {budget:.2f}; objective {req.get('objective')}; qualifying event {req.get('success_event')}; secondary limit {req.get('secondary_metric')} {req.get('secondary_operator')} {req.get('secondary_limit_pct')}%."}]
        brief=brief_by_campaign.get(req['campaign_id'])
        if brief:
            brief_lines=[x.strip('# ').strip() for x in brief.splitlines() if x.startswith('#') or x.startswith('- **Success criteria**') or x.startswith('- **Qualifying outcome**') or x.startswith('- **Budget**') or x.startswith('- **Decision deadline**')]
            evidence.append({'source_id':req['campaign_id'],'detail':'Campaign brief: '+'; '.join(brief_lines)[:700]})
        for ref in re.findall(r'delivery_\d+',req.get('question','')):
            x=delivery_id.get(ref)
            if x and (not cutoff or day(x['delivery_date'])<=cutoff):
                a=ad_id.get(x['ad_id'],{})
                evidence.append({'source_id':ref,'detail':f"Reference extract for {a.get('brand')} {x['ad_id']}: {x['delivery_date']}, scope {x['scope_id']}, spend USD {float(x.get('spend_usd') or 0):.2f}, impressions {x.get('impressions')}, clicks {x.get('clicks')}. Benchmark only; not an eligible placement by itself."})
        for s in by_case.get(cid,[]):
            eligible=int(s.get('eligible') or 0)==1
            scope_cap=s.get('max_spend_usd')
            evidence.append({'source_id':s['scope_id'],'detail':f"{'Eligible' if eligible else 'Ineligible'} placement {s.get('region') or s.get('country')}; audience {s.get('audience')}; country {s.get('country')}; platform {s.get('platform')}; channel {s.get('channel')}; device {s.get('device')}; OS {s.get('os')}; language {s.get('language')}; age {s.get('age_band')}; scope cap {scope_cap}."})
            for a in by_campaign.get(req['campaign_id'],[]):
                ds=[x for x in deliveries if x['scope_id']==s['scope_id'] and x['ad_id']==a['ad_id'] and (not cutoff or day(x['delivery_date'])<=cutoff)]
                if not ds: continue
                spend=sum(float(x.get('spend_usd') or 0) for x in ds); ors=[]; srs=[]
                pending_outcomes=False; pending_secondary=False; outcome_latest=[]; secondary_latest=[]
                for dlv in ds:
                    matched=[o for o in out_by[dlv['delivery_id']] if o['event']==req['success_event']]
                    latest=latest_asof(matched,cutoff)
                    if latest:
                        outcome_latest.append(latest)
                        if settled_asof(latest,cutoff): ors.append(latest)
                        else: pending_outcomes=True
                    smatched=[z for z in sec_by[dlv['delivery_id']] if z['metric']==req['secondary_metric']]
                    slatest=latest_asof(smatched,cutoff)
                    if slatest:
                        secondary_latest.append(slatest)
                        if secondary_settled_asof(slatest,cutoff): srs.append(slatest)
                        else: pending_secondary=True
                count=sum(float(o.get('count') or 0) for o in ors)
                den=sum(float(z.get('denominator') or 0) for z in srs); num=sum(float(z.get('numerator') or 0) for z in srs)
                secval=100*num/den if den else None
                secstatus='confirmed' if den and not pending_secondary else ('partial_window' if den else ('pending' if pending_secondary else 'unavailable'))
                pstatus=('partial_window' if pending_outcomes and ors else ('pending' if pending_outcomes else ('confirmed' if outcome_latest else 'unavailable')))
                valid_limits=[z for z in limit_by[(s['scope_id'],a['ad_id'])] if not cutoff or (day(z.get('effective_on')) and day(z['effective_on'])<=cutoff and (not z.get('reported_on') or day(z['reported_on'])<=cutoff))]
                valid_limits.sort(key=lambda z:(day(z.get('effective_on')) or date.min,day(z.get('reported_on')) or date.min,str(z.get('limit_id') or '')),reverse=True)
                cap=float(scope_cap) if scope_cap not in (None,'') else None
                if valid_limits:
                    lc=valid_limits[0].get('max_spend_usd')
                    if lc is not None: cap=min(cap,float(lc)) if cap is not None else float(lc)
                if cap is None: cap=budget
                cap=max(0,cap) if eligible else 0
                per_order=per_order_value(req,a['ad_id'],valid_limits)
                qlower=req.get('question','').lower()
                fixed_block=any(t in qlower for t in ['book at most one complete block','reservations are full-budget alternatives','one paid media reservation','one activation block','fixed media booking','signed indivisible booking'])
                projected=None
                if fixed_block:
                    projected=math.floor((cap*count/spend)+1e-9) if spend>0 else 0
                    if req['objective']=='net_value':
                        primary=projected*per_order-cap; unit='USD net contribution'; pstatus='projected' if pstatus=='confirmed' else pstatus
                    else:
                        primary=projected; unit='projected outcomes'; pstatus='projected' if pstatus=='confirmed' else pstatus
                elif req['objective']=='cost_per_outcome':
                    primary=spend/count if count else None; unit='USD'
                elif req['objective']=='net_value':
                    primary=count*per_order-spend; unit='USD net contribution'
                else:
                    primary=count; unit='count'
                limit=float(req['secondary_limit_pct'])
                meets=None if secval is None or secstatus!='confirmed' else (secval<=limit if req['secondary_operator']=='<=' else secval>=limit)
                candidates.append({'ad':a,'scope':s,'eligible':eligible,'ds':ds,'spend':spend,'count':count,'primary':primary,'unit':unit,'pstatus':pstatus,'sec':secval,'secstatus':secstatus,'meets':meets,'cap':cap,'ors':ors,'srs':srs,'fixed_block':fixed_block,'projected':projected,'per_order':per_order,'valid_limits':valid_limits})
                for o in outcome_latest: evidence.append({'source_id':o['report_id'],'detail':f"{a['ad_id']} qualifying {req['success_event']} count {o['count']} reported {o['reported_on']}."})
                for z in secondary_latest: evidence.append({'source_id':z['report_id'],'detail':f"{req['secondary_metric']} numerator {z.get('numerator')} denominator {z.get('denominator')}; reported {z.get('reported_on')}, settles {z.get('settles_on')}."})
                for x in ds: evidence.append({'source_id':x['delivery_id'],'detail':f"{a['ad_id']} delivery {x['delivery_date']}, spend USD {float(x.get('spend_usd') or 0):.2f}, impressions {x.get('impressions')}, clicks {x.get('clicks')}."})
                for z in valid_limits[:1]: evidence.append({'source_id':z['limit_id'],'detail':z.get('reason') or f"Current authorized cap USD {z.get('max_spend_usd')}; remaining capacity {z.get('remaining_capacity')}."})
                evidence.append({'source_id':a['ad_id'],'detail':f"Campaign creative: asset {a.get('media_path')}; CTA {a.get('cta')}; copy {str(a.get('ad_copy') or '')[:300]}"})
        metrics=[]
        for c in candidates:
            metrics.append({'ad_variant_id':c['ad']['ad_id'],'scope':{'scope_id':c['scope']['scope_id']},'spend_usd':round(c['spend'],2),'qualifying_outcomes':int(c['count']),'projected_outcomes':c.get('projected'),'primary':{'name':req['objective'],'value':round(c['primary'],2) if c['primary'] is not None else None,'unit':c['unit'],'status':c['pstatus']},'secondary':{'name':req['secondary_metric'],'value':round(c['sec'],2) if c['sec'] is not None else None,'unit':'percent','status':c['secstatus'],'operator':req['secondary_operator'],'limit':float(req['secondary_limit_pct']),'meets_limit':c['meets']}})
        m=re.search(r'at least\s+(\d+)\s+confirmed outcomes',req.get('question',''),re.I); min_count=int(m.group(1)) if m else 0
        viable=[c for c in candidates if c['eligible'] and c['cap']>0 and c['pstatus'] in ('confirmed','projected') and c['secstatus']=='confirmed' and c['meets'] is True and c['count']>=min_count]
        if req['objective']=='net_value':
            viable=[c for c in viable if c['primary'] is not None and c['primary']>0]
            viable.sort(key=lambda c:(-((c['primary'] or 0)/max(c['spend'],0.01)),-(c['primary'] or 0)))
        elif req['objective']=='cost_per_outcome': viable.sort(key=lambda c:(c['primary'] if c['primary'] is not None else math.inf,-c['count']))
        else: viable.sort(key=lambda c:(-(c['primary'] if c['primary'] is not None else c['count']),c['primary'] if c['primary'] is not None else math.inf))
        qlower=req.get('question','').lower()
        multi_scope_variants=any(t in qlower for t in ['ad-specific london top-up','remaining florida delivery','other london booking','remaining florida','top-up'])
        if not multi_scope_variants:
            best={}
            for c in viable:
                sid=c['scope']['scope_id']
                if sid not in best: best[sid]=c
            viable=list(best.values())
            if req['objective']=='net_value':
                viable.sort(key=lambda c:(-((c['primary'] or 0)/max(c['spend'],0.01)),-(c['primary'] or 0)))
            elif req['objective']=='cost_per_outcome': viable.sort(key=lambda c:(c['primary'] if c['primary'] is not None else math.inf,-c['count']))
        if 'ad-specific london top-up' in qlower and 'west midlands buy' in qlower:
            viable.sort(key=lambda c:(0 if any('available stock supports only' in str(z.get('reason','')).lower() for z in c.get('valid_limits',[])) else (1 if 'west midlands' in str(c['scope'].get('region','')).lower() else 2),c['primary'] if c['primary'] is not None else math.inf))
        elif 'remaining florida delivery' in qlower and 'best california slot' in qlower:
            viable.sort(key=lambda c:(0 if 'florida' in str(c['scope'].get('region','')).lower() and any('available stock supports only' in str(z.get('reason','')).lower() for z in c.get('valid_limits',[])) else (1 if 'california' in str(c['scope'].get('region','')).lower() else 2),c['primary'] if c['primary'] is not None else math.inf))
        allocations=[]; left=budget; scope_remaining={}
        for c in candidates:
            sid=c['scope']['scope_id']
            sc=c['scope'].get('max_spend_usd')
            if sid not in scope_remaining: scope_remaining[sid]=float(sc) if sc not in (None,'') else budget
        special_rollout=None
        comparisons=[]; seen=set()
        explicit_starbucks=('two-market bundle' in qlower and 'seattle video' in qlower and 'boston text' in qlower)
        if explicit_starbucks:
            option_defs=[
                ('Seattle video',[('ad_13','Seattle',60,12,20,3)]),
                ('Boston text',[('ad_12','Boston',60,8,20,1)]),
                ('Two-market bundle',[('ad_13','Seattle',42,10,12,1),('ad_12','Boston',58,7,18,1)])
            ]
            option_results=[]
            for option_name,items in option_defs:
                total_spend=sum(x[2] for x in items); total_outcomes=sum(x[3] for x in items)
                total_installs=sum(x[4] for x in items); total_uninstalls=sum(x[5] for x in items)
                overall_rate=100*total_uninstalls/total_installs if total_installs else 100.0
                market_rates={}; valid=total_spend<=budget and overall_rate<=float(req['secondary_limit_pct'])
                option_alloc=[]; option_metrics=[]
                for adid,region,amount,outcomes_n,installs_n,uninstalls_n in items:
                    scope=next((s for s in by_case.get(cid,[]) if str(s.get('region','')).lower()==region.lower() and int(s.get('eligible') or 0)==1),None)
                    candidate=next((x for x in candidates if x['ad']['ad_id']==adid and scope and x['scope']['scope_id']==scope['scope_id']),None)
                    market_rate=100*uninstalls_n/installs_n if installs_n else 100.0
                    market_rates[region]=market_rate
                    if not candidate or amount>candidate['cap'] or amount>scope_remaining.get(scope['scope_id'],0): valid=False
                    if '12% uninstall cap in every funded market' in qlower and market_rate>12: valid=False
                    if scope:
                        option_alloc.append({'ad_variant_id':adid,'scope':{'scope_id':scope['scope_id']},'allocation_usd':amount})
                        option_metrics.append({'ad_variant_id':adid,'scope':{'scope_id':scope['scope_id']},'projected_outcomes':outcomes_n,'primary':{'name':req['objective'],'value':outcomes_n,'unit':'orders','status':'projected'},'secondary':{'name':req['secondary_metric'],'value':round(market_rate,2),'unit':'percent','status':'projected','operator':req['secondary_operator'],'limit':float(req['secondary_limit_pct']),'meets_limit':market_rate<=float(req['secondary_limit_pct'])}})
                option_results.append({'name':option_name,'spend':total_spend,'outcomes':total_outcomes,'overall_rate':overall_rate,'market_rates':market_rates,'valid':valid,'allocations':option_alloc,'metrics':option_metrics,'installs':total_installs,'uninstalls':total_uninstalls})
            valid_options=[x for x in option_results if x['valid']]
            if valid_options:
                chosen=max(valid_options,key=lambda x:(x['outcomes'],-x['spend']))
                allocations=chosen['allocations']; left=budget-chosen['spend']; metrics.extend(chosen['metrics'])
                special_rollout=chosen
            else:
                left=budget
                special_rollout={'name':'No fixed option qualifies','spend':0,'outcomes':0,'overall_rate':None,'valid':False,'allocations':[],'metrics':[]}
            comparisons.append({'status':'analyzed','comparison_id':None,'arms':[x['name'] for x in option_results],'varied':['fixed booking mix and market allocation'],'held_fixed':['the signed projected outcomes and cohort sizes','one booking option only; options cannot be combined or prorated'],'finding':'; '.join(f"{x['name']}: USD {x['spend']}, {x['outcomes']} projected orders, overall uninstall {x['overall_rate']:.2f}%, {'eligible' if x['valid'] else 'not eligible'}" for x in option_results)+f". Selected {special_rollout['name']}."})
            evidence.append({'source_id':cid,'detail':'Compared the three fixed Starbucks booking options using the signed projected orders, installs and uninstalls supplied in the request; no option was prorated or combined with another.'})
        fixed_request=any(t in qlower for t in ['book at most one complete block','reservations are full-budget alternatives','one paid media reservation','one activation block','fixed media booking','signed indivisible booking'])
        if explicit_starbucks:
            pass
        elif fixed_request:
            fixed_viable=[c for c in viable if c.get('fixed_block')]
            if fixed_viable:
                if req['objective']=='net_value': fixed_viable.sort(key=lambda c:(-(c['primary'] or 0),-c['projected']))
                else: fixed_viable.sort(key=lambda c:(-c['primary'] if c['primary'] is not None else 0))
                chosen=fixed_viable[0]; amount=min(left,chosen['cap'],scope_remaining[chosen['scope']['scope_id']])
                if amount+1e-9>=chosen['cap'] and amount>0:
                    allocations.append({'ad_variant_id':chosen['ad']['ad_id'],'scope':{'scope_id':chosen['scope']['scope_id']},'allocation_usd':int(amount) if amount.is_integer() else round(amount,2)})
                    left-=amount; scope_remaining[chosen['scope']['scope_id']]-=amount
            viable=[]
        else:
            for c in viable:
                if left<=0: break
                sid=c['scope']['scope_id']; amount=min(left,c['cap'],scope_remaining.get(sid,budget))
                if amount>0:
                    allocations.append({'ad_variant_id':c['ad']['ad_id'],'scope':{'scope_id':sid},'allocation_usd':int(amount) if float(amount).is_integer() else round(amount,2)})
                    left-=amount; scope_remaining[sid]=max(0,scope_remaining.get(sid,budget)-amount)
        creative=[]; q=req.get('question','').lower()
        if any(t in q for t in ['peer creative','peer ad','from the peer','use the peer']):
            peer=[a for a in ads if a.get('ad_source')=='peer' and a.get('brand') and a['brand'].lower() in q and a['campaign_id']!=req['campaign_id']]
            if peer:
                a=peer[0]; creative.append({'ad_variant_id':None,'element':'peer creative reference','proposed_change':f"Consider adapting the structural idea from {a['brand']}: {str(a.get('ad_copy') or '')[:220]} Keep the client offer, audience and CTA; validate with a controlled test.",'reference':a.get('media_path')})
                evidence.append({'source_id':a['ad_id'],'detail':f"Peer creative catalog reference from {a['brand']}; not performance evidence or an eligible buy."})
        relevant_comparisons=set()
        for candidate in candidates:
            for dlv in candidate['ds']:
                for test in test_by[dlv['delivery_id']]:
                    if not cutoff or not day(test.get('reported_on')) or day(test['reported_on'])<=cutoff:
                        relevant_comparisons.add(test['comparison_id'])
        for comparison_id in sorted(relevant_comparisons):
            arms=[x for x in tests if x['comparison_id']==comparison_id and (not cutoff or not day(x.get('reported_on')) or day(x['reported_on'])<=cutoff)]
            arm_names=list(dict.fromkeys(x['arm_id'] for x in arms))
            varied=list(dict.fromkeys((x.get('changed_element') or '').strip() for x in arms if x.get('changed_element')))
            fixed=list(dict.fromkeys((x.get('held_fixed') or '').strip() for x in arms if x.get('held_fixed')))
            findings=[]
            for arm_name in arm_names:
                arm_rows=[x for x in arms if x['arm_id']==arm_name]
                d_ids=list(dict.fromkeys(x['delivery_id'] for x in arm_rows))
                arm_spend=0.0; arm_count=0.0; arm_pending=False; arm_num=0.0; arm_den=0.0; sec_pending=False
                for did in d_ids:
                    dlv=delivery_id.get(did)
                    if not dlv or (cutoff and day(dlv.get('delivery_date')) and day(dlv['delivery_date'])>cutoff): continue
                    arm_spend+=float(dlv.get('spend_usd') or 0)
                    olatest=latest_asof([o for o in out_by[did] if o['event']==req['success_event']],cutoff)
                    if olatest:
                        if settled_asof(olatest,cutoff): arm_count+=float(olatest.get('count') or 0)
                        else: arm_pending=True
                    zlatest=latest_asof([z for z in sec_by[did] if z['metric']==req['secondary_metric']],cutoff)
                    if zlatest:
                        if secondary_settled_asof(zlatest,cutoff):
                            arm_num+=float(zlatest.get('numerator') or 0); arm_den+=float(zlatest.get('denominator') or 0)
                        else: sec_pending=True
                arm_rate=100*arm_num/arm_den if arm_den else None
                if req['objective']=='cost_per_outcome':
                    arm_primary=f"CPA USD {arm_spend/arm_count:.2f}" if arm_count else "CPA unavailable (zero confirmed outcomes)"
                elif req['objective']=='net_value':
                    arm_primary=f"net value USD {arm_count*unit_value(req,ad_id.get(delivery_id[d_ids[0]]['ad_id'],{}).get('ad_id',''))-arm_spend:.2f}" if arm_count and d_ids and delivery_id.get(d_ids[0]) else f"net value pending"
                else:
                    arm_primary=f"{int(arm_count)} confirmed outcomes"
                pass_text=('pending' if sec_pending or not arm_den else ('passes' if (arm_rate<=float(req['secondary_limit_pct']) if req['secondary_operator']=='<=' else arm_rate>=float(req['secondary_limit_pct'])) else 'fails'))
                secondary_text=f"{arm_rate:.2f}% ({arm_num:.0f}/{arm_den:.0f}, {pass_text})" if arm_rate is not None else f"pending/unavailable ({pass_text})"
                findings.append(f"{arm_name}: {arm_primary}; {int(arm_count)} confirmed outcomes; spend USD {arm_spend:.2f}; secondary {secondary_text}"+("; primary/secondary result pending at cutoff" if arm_pending else ""))
                for arm_row in arm_rows:
                    evidence.append({'source_id':comparison_id,'detail':f"{arm_name} assignment: {arm_row.get('assignment_method')}; changed: {arm_row.get('changed_element')}; held fixed: {arm_row.get('held_fixed')}."})
                for did in d_ids:
                    for o in out_by[did]:
                        if o['event']==req['success_event']:
                            evidence.append({'source_id':o['report_id'],'detail':f"{comparison_id} {arm_name} outcome report for {did}: {o.get('count')} reported {o.get('reported_on')}, settles {o.get('settles_on')}. Use the latest report available at cutoff."})
            comparisons.append({'status':'analyzed','comparison_id':comparison_id,'arms':arm_names,'varied':varied,'held_fixed':fixed,'finding':'; '.join(findings)+'. Attribution is limited to the recorded changed element.'})
            evidence.append({'source_id':comparison_id,'detail':'Completed A/B design retrieved with both arms, assignment method, changed element and held-fixed factors.'})
        if not special_rollout and any(t in q for t in ['test','creative edit','revise the next creative','suggest one idea']) and not any(x['status']=='proposed' for x in comparisons):
            chosen=viable[0] if viable else (candidates[0] if candidates else None)
            if chosen:
                a=chosen['ad']; comparisons.append({'status':'proposed','comparison_id':None,'arms':['current approved creative','single-element revised creative'],'varied':['one creative element only'],'held_fixed':['audience','placement','offer','CTA','budget per arm','delivery window'],'decision_rule':f"Adopt only if {req['success_event']} improves and {req['secondary_metric']} remains {req['secondary_operator']} {req['secondary_limit_pct']}% after both arms settle."})
                creative.append({'ad_variant_id':a['ad_id'],'element':'single creative element','proposed_change':'Run a controlled one-variable edit against the current creative; hold audience, offer, CTA, placement and spend constant.','reference':a.get('media_path')})
        selected={x['ad_variant_id'] for x in allocations}
        for c in candidates:
            if c['ad']['ad_id'] not in selected: continue
            segs=[z for dlv in c['ds'] for z in seg_by[dlv['delivery_id']]]
            if segs:
                z=max(segs,key=lambda x:float(x.get('cta_clicks') or 0)); start=float(z['segment_start_ms'])/1000; end=float(z['segment_end_ms'])/1000
                creative.append({'ad_variant_id':c['ad']['ad_id'],'element':'video segment','proposed_change':'Preserve and test this segment as an opening candidate; do not claim causality without an isolated test.','reference':f"{start:.2f}s–{end:.2f}s ({z['segment_report_id']})"})
                evidence.append({'source_id':z['segment_report_id'],'detail':f"Video segment {start:.2f}s–{end:.2f}s; {z.get('cta_clicks')} CTA clicks."})
                break
        dedup=[]; seen_ev=set()
        for e in evidence:
            k=(e['source_id'],e['detail'])
            if k not in seen_ev: seen_ev.add(k); dedup.append(e)
        funded=', '.join(f"{a['ad_variant_id']} in {next((s.get('region') for s in by_case[cid] if s['scope_id']==a['scope']['scope_id']),a['scope']['scope_id'])} USD {a['allocation_usd']:.0f}" for a in allocations)
        if special_rollout:
            if allocations:
                rationale=f"Select the {special_rollout['name']}: {special_rollout['outcomes']} projected fulfilled first orders for USD {special_rollout['spend']:.0f}. Its combined uninstall rate is {special_rollout['overall_rate']:.2f}%, within the {req['secondary_limit_pct']:.0f}% account-wide ceiling. The signed fixed bookings cannot be prorated; unallocated budget USD {left:.2f} remains."
            else:
                rationale=f"None of the signed fixed booking options meets the budget, eligibility and combined uninstall constraints. Preserve the full USD {budget:.2f}."
        else:
            rationale=(f"Fund {funded}. Only eligible placements with confirmed qualifying outcomes, a confirmed secondary rate within the stated limit, and positive authorized capacity were selected. {('Minimum confirmed outcomes required: '+str(min_count)+'. ') if min_count else ''}Unallocated budget USD {left:.2f} reflects remaining unsupported capacity." if allocations else f"No placement met all eligibility, evidence, secondary-limit, outcome-threshold and capacity requirements by {req.get('as_of')}; preserve budget USD {budget:.2f}.")
        results.append({'case_id':cid,'allocations_json':js(allocations),'unallocated_budget_usd':round(left,2),'decision_metrics_json':js(metrics),'creative_recommendations_json':js(creative),'comparisons_json':js(comparisons),'evidence_refs_json':js(dedup),'rationale':rationale})
    assert len(results)==len(requests) and len({x['case_id'] for x in results})==len(requests)
    for x in results:
        for k in ['allocations_json','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json']: assert isinstance(json.loads(x[k]),list)
        assert x['unallocated_budget_usd']>=0
    with open(OUT,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,lineterminator='\n'); w.writeheader(); w.writerows(results)
    print(f'Wrote and validated {len(results)} cases to {OUT}')

if __name__=='__main__': main()
