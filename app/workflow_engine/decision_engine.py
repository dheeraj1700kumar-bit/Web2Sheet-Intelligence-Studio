"""Evidence-first decision layer. Local recommendations always work offline.

Cloud receives only coded categories and aggregate counts; no identifiers, raw
copy, user product facts, media, URLs or customer data. No campaign execution.
"""
import datetime as dt
import hashlib
import json
import math
try:
    from . import research_agent as agent
    from . import ai_gateway as gateway
except ImportError:
    import research_agent as agent
    import ai_gateway as gateway

MODELS = ('perplexity/pplx-decider-v1.3:free','antdigital/lingdt-decision-fast-1.0:free')
VERSION = 'decisions-v1'
MIN_GROUPS = 5  # exploratory threshold, NOT statistical sufficiency

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()

def packet(query,country,creative,market,captured,visual):
    # Stable ordering prevents reordering or repeated scans of identical content
    # from changing the cloud request. Existing snapshot already deduplicates IDs.
    captured=sorted(captured,key=lambda x:(str(x.get('source')),str(x.get('id'))))
    creative={**creative,'ads':sorted(creative.get('ads',[]),key=lambda x:(str(x.get('source')),str(x.get('id'))))}
    stats,records,sources,_,_,_=agent.collect(query,country,creative,market,captured,visual)
    stats['angles'].sort(key=lambda x:(-x['copy_groups'],x['angle']))
    actions=[]
    if stats['distinct_copy_groups']>=MIN_GROUPS:
        for a in stats['angles']:
            refs=[s['ref'] for s in sources if a['angle'] in s['angles']]
            if not refs: continue
            actions.append({'id':'test_'+str(len(actions)+1),'title':'Test '+a['angle'].lower(),
                'kind':'test','angle':a['angle'],'count':a['copy_groups'],'refs':refs,
                'reason':f"{a['copy_groups']} of {stats['distinct_copy_groups']} distinct eligible copy groups use this angle.",
                'next_step':'Write an original headline from verified product facts; compare with a neutral control while holding other variables constant.'})
            if len(actions)==3:break
    collect={'id':'collect_ads','title':'Collect more relevant ad evidence','kind':'research','refs':[],
             'reason':'A larger, relevant and varied sample improves the basis for experiments; it does not reveal private performance.',
             'next_step':'Capture more distinct ads in the same product and country, then refresh this workspace.'}
    if not actions:actions.append(collect)
    else:actions.append(collect)
    gaps=[]
    if stats['distinct_copy_groups']<MIN_GROUPS:gaps.append({'title':'Limited distinct ad copy','detail':f"Fewer than {MIN_GROUPS} eligible groups; gather more before prioritizing angles."})
    if not stats['competitor_pages']:gaps.append({'title':'Competitor product evidence','detail':'Import verified competitor pages and compare actual features and prices.'})
    if not stats['customer_discussions']:gaps.append({'title':'Customer needs','detail':'Import authorized customer research or survey summaries; do not infer buyer demographics.'})
    if not stats['trend_exports']:gaps.append({'title':'Market demand','detail':'Import a Google Trends CSV; relative interest is not sales volume.'})
    if not stats['visual_reviews']:gaps.append({'title':'Creative visuals','detail':'Review authorized images or video frames in Creative Library.'})
    gaps.append({'title':'Actual sales and audience','detail':'Provide your own verified aggregate campaign or order data; competitors’ private results are unknown.'})
    # Fingerprint locally includes exact scope and substantive source fields, not
    # observation timestamps, score ages, or presentation order.
    relevant=[{k:x.get(k) for k in ('source','id','query','country','status','start_date','text','title','description','headline','metrics','advertiser','media','media_urls','image_urls','video_urls')} for x in captured]
    fingerprint=digest([VERSION,query.casefold(),country,stats,records,sources,relevant,market.get('evidence',[]),visual])
    return {'version':VERSION,'query':query,'country':country,'fingerprint':fingerprint,'stats':stats,'sources':sources,
            'actions':actions,'local_choice':actions[0]['id'],'gaps':gaps,'eligible_for_ai':bool(actions[0]['kind']=='test'),
            'note':'Local ranking uses frequency in captured distinct copy groups, not effectiveness, revenue, market share or audience size. Categories overlap. The five-group gate is a workflow heuristic, not statistical significance.'}

def payload(p,model):
    # Fixed known categories come from the existing copy classifier.
    from_types={'Comfort or benefit','Material or product feature','Problem or pain point','Offer or pricing','Convenience or retail','Lifestyle / aspiration','Social proof claim','Demonstration cue','Urgency cue'}
    state={'eligible_groups':p['stats']['distinct_copy_groups'],
           'angle_counts':[{k:a[k] for k in ('angle','copy_groups')} for a in p['stats']['angles'] if a['angle'] in from_types],
           'sampled_linked_groups':p['stats']['sampled_groups'],
           'market_evidence_counts':{k:p['stats'][k] for k in ('competitor_pages','customer_discussions','trend_exports','visual_reviews')},
           'candidate_actions':[{'id':a['id'],'angle':a.get('angle') if a.get('angle') in from_types else None,'groups':a.get('count',0),'linked_samples':len(a['refs'])} for a in p['actions']]}
    criteria={a['id']:(('Prioritize an exploratory original advertising test of the '+str(a.get('angle') if a.get('angle') in from_types else 'coded')+' angle with verified product facts.') if a['kind']=='test' else 'Gather additional relevant evidence before prioritizing an angle.') for a in p['actions']}
    return {'model':model,'state':state,'questions':{'priority':{'type':'choice','instructions':'Select only a proposed next research or exploratory test action based on coded evidence. Frequency is not effectiveness. If evidence is insufficient choose collect_ads. Do not infer sales, demographics, or conversion performance.','criteria':criteria}},
            'provider':{'max_price':{'prompt':0,'completion':0,'request':0,'image':0},'allow_fallbacks':False}}

def cache_key(p,model):
    return digest([VERSION,p['fingerprint'],payload(p,model)])

def valid_verdict(p,v):
    return isinstance(v,dict) and v.get('model') in MODELS and v.get('choice') in {a['id'] for a in p['actions']} and v.get('cost')==0 and (v.get('confidence') is None or (type(v.get('confidence')) in (int,float) and math.isfinite(v['confidence']) and 0<=v['confidence']<=1))

def decode(p,model,response):
    if not isinstance(response,dict) or response.get('error') or response.get('model')!=model:return None
    cost=(response.get('usage') or {}).get('cost')
    if type(cost) not in (int,float) or not math.isfinite(cost) or cost!=0:return None
    a=(response.get('answers') or {}).get('priority') or {}
    if a.get('type')!='choice':return None
    v={'model':model,'choice':a.get('choice'),'confidence':a.get('confidence'),'cost':cost,
       'evaluated_at':dt.datetime.now(dt.timezone.utc).isoformat()}
    return v if valid_verdict(p,v) else None

def cached(p,g):
    for model in MODELS:
        saved=g.get_cache(cache_key(p,model))
        if saved:
            try:
                v=json.loads(saved.text)
                if valid_verdict(p,v):return {**v,'cached':True,'status':'ai_reviewed'}
            except (ValueError,TypeError):pass
    return None

def local_status(p):
    return {'status':'local_only','choice':p['local_choice'],'message':'Local recommendation ready. No cloud request was made.'}

def view(p,g=None):
    try:
        g=g or gateway.Gateway()
        v=cached(p,g)
    except Exception:v=None
    return {**p,'verdict':v or local_status(p)}

def evaluate(p,approved=False,g=None):
    result={**p,'verdict':local_status(p)}
    def fallback(message):
        result['verdict']={**local_status(p),'message':message}
        return result
    if not approved:return fallback('Cloud consent required; local decision remains available.')
    if not p['eligible_for_ai']:return fallback('More distinct relevant copy groups are needed; no AI request was made.')
    try:g=g or gateway.Gateway()
    except Exception:return fallback('AI settings unavailable; local decision remains available.')
    if not g.cfg.get('public_text') or not g.cfg.get('openrouter_key'):
        return fallback('Enable public text and an OpenRouter key in AI Provider Setup.')
    previous=cached(p,g)
    if previous:return {**p,'verdict':previous}
    for model in MODELS:
        if not g.reserve('openrouter',model):continue
        try:
            response=g.transport('openrouter_decisions',payload(p,model),g.cfg['openrouter_key'],25)
            v=decode(p,model,response)
            if not v:continue
            g.remember(cache_key(p,model),gateway.Result(model,'openrouter',json.dumps(v)))
            return {**p,'verdict':{**v,'cached':False,'status':'ai_reviewed'}}
        except gateway.ProviderError as e:
            code=str(e.code)
            if code in ('401','402','403'):return fallback('Provider access or payment requirement blocked. No paid fallback.')
            if code=='429':
                g.cooldown('openrouter',seconds=60)
                return fallback('Free provider quota or capacity reached. Try again after cooldown; local recommendation retained.')
            if code in ('404','timeout','500','502','503','504'):g.cooldown('openrouter',model,seconds=120)
        except (ValueError,TypeError,KeyError,AttributeError):continue
        except Exception:return fallback('Decision provider unavailable; local recommendation retained.')
    return fallback('No valid free decision response, or local quota/cooldown reached. Local recommendation retained.')
