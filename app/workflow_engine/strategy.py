"""Evidence-linked local strategy draft using existing Creative Intelligence output."""
import argparse, datetime, html, json, re, sys, webbrowser
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).resolve().parent

def build(query,country,creative):
    query=query.strip();country=country.strip().upper()
    if not query or not re.fullmatch(r'[A-Z]{2}',country):raise ValueError('Enter a product and a two-letter country code, such as IN.')
    cohorts=[c for c in (creative or {}).get('cohorts',[]) if str(c.get('query','')).strip().casefold()==query.casefold() and str(c.get('country','')).strip().upper()==country]
    ads=[a for a in (creative or {}).get('ads',[]) if str(a.get('query','')).strip().casefold()==query.casefold() and str(a.get('country','')).strip().upper()==country]
    groups=cohorts[0].get('distinct_normalized_copy_groups',0) if cohorts else 0
    angles=cohorts[0].get('angle_counts',[])[:6] if cohorts else []
    records=[]
    for ad in ads:
        ident=str(ad.get('id','')); url=urlparse(str(ad.get('ad_url','')))
        if re.fullmatch(r'[0-9]{1,32}',ident) and url.scheme=='https' and url.hostname in ('facebook.com','www.facebook.com') and url.path.rstrip('/')=='/ads/library':
            records.append({'id':ident,'advertiser':str(ad.get('advertiser') or 'Unknown'),'url':'https://www.facebook.com/ads/library/?id='+ident})
        if len(records)>=8:break
    return {'query':query,'country':country,'research_available':bool(cohorts),'copy_groups':groups,'angle_counts':[{'angle':str(x.get('angle','')),'copy_groups':x.get('copy_groups',0)} for x in angles],'evidence_ads':records,
    'testing_plan':['Define the product, objective and verified product facts before designing an ad.','Choose one observed angle and draft two original versions with a single clear difference (for example, headline wording).','Select an audience suitable for your product and permitted by the ad platform; treat the audience as a hypothesis, not a research finding.','Use only a budget and duration you choose. Track spend, clicks, landing-page views and, if relevant, verified conversions in your own advertising account.','Compare results cautiously; small samples and uneven delivery can mislead. Check tracking before deciding what to change.'],
    'limitations':['Sampled ad angles and run duration do not establish sales or profitability.','Use confirmed product claims only; the system cannot validate safety or effectiveness.','No customer demographics, fixed budget, revenue, ROAS or predicted conversions are inferred.','No automatic campaign creation, ad publishing, fresh collection, image analysis, or API access.','This rule-based plan is not a generative-AI result.'],
    'selection_note':'Up to eight matching saved ad links in report order. Prior analysis may be incomplete and stale.'}

def save(plan,out):
    folder=Path(out);folder.mkdir(parents=True,exist_ok=True);stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f');j=folder/('strategy_'+stamp+'.json');h=folder/('strategy_'+stamp+'.html')
    j.write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding='utf-8')
    e=html.escape
    angles=''.join('<li>'+e(str(a['angle']))+': '+e(str(a['copy_groups']))+' observed copy groups</li>' for a in plan['angle_counts']) or '<li>No matching creative report; use general hypotheses only.</li>'
    links=''.join('<li><a rel="noopener noreferrer" href="'+e(a['url'],quote=True)+'">'+e(a['advertiser'])+' — '+e(a['id'])+'</a></li>' for a in plan['evidence_ads']) or '<li>No matching source links found.</li>'
    li=lambda items:''.join('<li>'+e(x)+'</li>' for x in items)
    h.write_text('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Research-based marketing test</title><style>body{font:16px/1.6 system-ui;color:#193344;background:#f1f4f5;max-width:850px;margin:40px auto;padding:0 20px}main{padding:30px;background:white;border-radius:14px}li{margin:8px 0}.note{background:#fff2d8;padding:14px;border-radius:8px}</style></head><body><main><h1>Marketing test plan</h1><p>'+e(plan['query'])+' · '+e(plan['country'])+'</p><p class="note">Draft hypotheses, not proven winners. Verify evidence and product claims before use.</p><h2>Observed creative angles</h2><p>Distinct copy groups: '+e(str(plan['copy_groups']))+'. Categories can overlap.</p><ul>'+angles+'</ul><h2>Sources to review</h2><p>'+e(plan['selection_note'])+'</p><ul>'+links+'</ul><h2>Suggested test process</h2><ol>'+li(plan['testing_plan'])+'</ol><h2>What this report cannot tell you</h2><ul>'+li(plan['limitations'])+'</ul></main></body></html>',encoding='utf-8')
    return h,j

def main():
    p=argparse.ArgumentParser();p.add_argument('--query');p.add_argument('--country');p.add_argument('--creative',default=str(ROOT/'data/creative_intelligence/creative_intelligence.json'));p.add_argument('--out',default=str(ROOT/'data/strategy_reports'));p.add_argument('--interactive',action='store_true');a=p.parse_args()
    if a.interactive:a.query=input('Product name (same as creative research): ');a.country=input('Country code (e.g. IN): ')
    path=Path(a.creative);raw=json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else None
    plan=build(a.query or '',a.country or '',raw);h,j=save(plan,a.out)
    print('Matching research:',plan['research_available'],'\nReport:',h,'\nJSON:',j)
    if a.interactive:webbrowser.open(h.resolve().as_uri())
if __name__=='__main__':
    try:main()
    except (ValueError,OSError,json.JSONDecodeError) as exc:print('Error:',exc);sys.exit(1)
