"""Web2Sheet integrated local workflow. Imports and analyzes only available evidence."""
import argparse
import datetime as dt
import hashlib
import html
import json
import sqlite3
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import engine
import winning_ads
import creative_engine
import market_engine
import ad_generation
import integrated_strategy
import visual_bridge

ROOT=Path(__file__).resolve().parent
DEFAULT_DB=ROOT.parent/'data'/'research.sqlite'

def esc(x):
    return html.escape(str(x if x is not None else 'Not available'), quote=True)

def write_json(path, obj):
    path=Path(path)
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    temp.replace(path)

def external_link(url,label):
    try:
        u=urlsplit(str(url))
        if u.scheme!='https' or not u.hostname or u.username or u.password:
            return esc(label)+' (link unavailable)'
    except ValueError:
        return esc(label)+' (link unavailable)'
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>'

def fields(row):
    raw=row.get('original_evidence') or {}
    metric_keys=('spend','reach','impressions','eu_reach','eu_impressions')
    result={'Library / creative ID':row.get('id'),'Advertiser':row.get('advertiser'),
            'Started running on':row.get('start_date'),'Last observed status':row.get('status'),
            'Observed timestamp':row.get('status_observed_at') or row.get('retrieved_at'),
            'Platforms':row.get('platforms'),'Multiple versions':row.get('multiple_versions'),
            'Transparency by location':raw.get('Transparency by location'),
            'Transparency details':raw.get('Transparency by location (visible details)'),
            'EU targeting':raw.get('EU targeting (as displayed)'),
            'Media observed':raw.get('Creative media observed'),
            'Headline':row.get('title'),'Description':row.get('description'),
            'CTA':row.get('cta'),'Captured ad text':row.get('text')}
    labels={'spend':'Ad spend','reach':'Reach','impressions':'Impressions','eu_reach':'EU reach','eu_impressions':'EU impressions'}
    for k in metric_keys:
        m=(row.get('metrics') or {}).get(k) or {}
        result[labels[k]]=m.get('raw') or 'Not disclosed in captured evidence'
    if row.get('currency'):result['Spend currency']=row['currency']
    return result

def report_html(folder, summary, ranking, creative, market, plan, captured):
    q,r=summary['query'],summary['country']
    step_rows=''.join(f'<tr><td>{esc(v["stage"])}</td><td><span class="state">{esc(v["status"])}</span></td><td>{esc(v["detail"])}</td></tr>' for v in summary['stages'])
    stat_data=[('Saved ads',summary['unique_ads']),('Ranked candidates',creative['eligible_ads']),
               ('Copy groups',plan['copy_groups']),('Customer discussions',market['customer_discussion_count']),
               ('Competitor pages',market['competitor_pages']),('Visual reviews',len(plan['visual_reviews']))]
    stat=''.join(f'<article><b>{n}</b><span>{esc(k)}</span></article>' for k,n in stat_data)
    # Raw records come from a single scoped snapshot, and every matching ad is shown.
    by_key={(x['source'],str(x['id'])):x for x in captured}
    cards=[]
    for ad in ranking['ads']:
        row=by_key[(ad['source'],str(ad['id']))]
        fs=fields(row)
        detail=''.join(f'<dt>{esc(k)}</dt><dd>{esc(v)}</dd>' for k,v in fs.items())
        media=[]
        for k in ('Image URLs','Video URLs','Video poster URLs','Embedded video links','Creative URL candidates'):
            val=(row.get('original_evidence') or {}).get(k)
            if winning_ads.present(val):media.append(f'<dt>{esc(k)}</dt><dd>{esc(val)}</dd>')
        age=ad['age_days']
        cards.append(f'<article class="ad"><div class="ad-top"><h3>{esc(ad["advertiser"] or "Unknown advertiser")}</h3><span class="pill">{esc(ad["status"])}</span></div>'
                     f'<p>{esc(ad["source"])} · {esc(ad["id"])}</p>'
                     f'<p><strong>{esc(age)} days</strong> elapsed at observation · {esc(ad["relevance"])} · research score {esc(ad["research_score"])}</p>'
                     f'<p>{external_link(ad["ad_url"],"Open original ad")}</p>'
                     f'<details><summary>Captured ad data and transparency fields</summary><dl>{detail}</dl></details>'
                     f'<details><summary>Captured media references (not automatically downloaded)</summary><dl>{"".join(media) or "<dd>No references captured.</dd>"}</dl></details></article>')
    ads_html=''.join(cards) or '<p>No matching ads in SQLite. Search and scan this product in Web2Sheet, sync it, and run again.</p>'
    angles=''.join(f'<li>{esc(x["angle"])} — {esc(x["copy_groups"])} observed copy groups</li>' for x in plan['angle_counts']) or '<li>No ranked copy groups. Treat all concepts as general hypotheses.</li>'
    topics=''.join(f'<li>{esc(k)} — {esc(n)} selected discussions</li>' for k,n in market['customer_topic_counts'].items()) or '<li>No customer topic evidence imported.</li>'
    linked_visual=''.join(f'<article><h3>{esc(v["advertiser"])} · {esc(v["id"])}</h3><p>{esc(v["input_type"])} · {esc(v["model"])} · {esc(v["reviewed_at"])}</p>'
                          f'<p>{external_link(v["ad_url"],"Open source ad")}</p><p class="note">{esc(v["limitations"])}{" Output incomplete." if v["output_truncated"] else ""}</p><pre>{esc(v["analysis"])}</pre></article>' for v in plan['visual_reviews']) or '<p>No local images or frames analyzed for this product. Optional: provide an authorized file and its saved ad ID.</p>'
    concepts=''.join(f'<article><h3>{esc(c["concept"])}</h3><p class="note">{esc(c["research_basis"])}</p>'
                     f'<dl><dt>Hook</dt><dd>{esc(c["hook"])}</dd><dt>Headline</dt><dd>{esc(c["headline"])}</dd><dt>Copy</dt><dd>{esc(c["primary_text"])}</dd><dt>CTA</dt><dd>{esc(c["cta"])}</dd><dt>Visual direction</dt><dd>{esc(c["visual_direction"])}</dd><dt>Hypothesis</dt><dd>{esc(c["test_hypothesis"])}</dd></dl>'
                     '<details><summary>15-second silent storyboard & sources</summary><ul>'+''.join(f'<li>{esc(x["time"])}: {esc(x["visual"])} — {esc(x["overlay"])}</li>' for x in c['silent_storyboard'])+'</ul>'
                     +'<p>'+(' · '.join(external_link(u,'Evidence '+str(i+1)) for i,u in enumerate(c['source_urls'])) or 'No angle-specific source links')+'</p></details></article>' for c in plan['concepts'])
    aud=''.join(f'<li>{esc(rec["hypothesis"])} ({rec["sample_discussion_count"]} selected discussion links) — '+ ' · '.join(external_link(x['url'],'Discussion') for x in rec['evidence'])+'</li>' for rec in plan['audience_hypotheses']) or '<li>No customer evidence to construct a topic-based audience hypothesis.</li>'
    ai=plan.get('ai_draft')
    ai_html=(f'<p class="note">{esc(ai["status"])}{" — output reached length limit." if ai["truncated"] else ""}</p><pre>{esc(ai["text"])}</pre>' if ai else '<p>AI text draft not available. The rule-based research and strategy are still available.</p>')
    agent=plan.get('agent')
    if agent:
        ai_html += '<h3>Agent execution</h3><p>'+esc(agent['status'])+'</p><ul>'+''.join('<li>'+esc(t['name'])+' — '+esc(t['status'])+': '+esc(t['detail'])+'</li>' for t in agent['tasks'])+'</ul>'
        ai_html += '<p>'+esc(agent['stats']['note'])+'</p><ul>'+''.join('<li>'+esc(a['angle'])+': '+esc(a['percent_of_groups'])+'%</li>' for a in agent['stats']['angles'])+'</ul>'
    meta='https://www.facebook.com/ads/library/?' +urlencode({'active_status':'all','ad_type':'all','country':r,'q':q,'search_type':'keyword_unordered','media_type':'all'})
    sources=[('Meta Ad Library search',meta),('Google Ads Transparency Center','https://adstransparency.google.com/'),*market_engine.links(q,r).items()]
    sources_html=''.join(f'<li>{external_link(u,label)}</li>' for label,u in sources)
    tests=''.join(f'<li>{esc(s)}</li>' for s in plan['testing_plan'])
    if plan['visual_test_candidates']:tests+='<li>Review the saved visual observations and choose one independently designed composition to compare.</li>'
    limitations=''.join(f'<li>{esc(s)}</li>' for s in plan['limitations'])
    competitor_list=''.join(f'<li>{esc(brand)} — {esc(count)} page(s)</li>' for brand,count in market['competitor_brand_counts'].items()) or '<li>No competitor pages imported.</li>'
    page=f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Web2Sheet | Research report</title>
    <style> :root{{font-family:system-ui,sans-serif;color:#183142;background:#f2f5f7;font-size:15px;line-height:1.55}}*{{box-sizing:border-box}}body{{margin:0}}header{{background:#15313e;color:white;padding:32px max(20px,calc((100% - 1160px)/2));}}header h1{{margin:6px 0;font-size:clamp(28px,4vw,42px)}}header p{{margin:4px 0;color:#d1e3e8}}main{{max-width:1200px;margin:auto;padding:24px 20px 60px}}nav{{display:flex;gap:14px;flex-wrap:wrap;margin:0 0 22px}}a{{color:#075b9c;overflow-wrap:anywhere}}nav a{{background:#fff;padding:8px 12px;border:1px solid #d6dfe5;border-radius:7px;text-decoration:none}}section{{background:white;padding:22px;border:1px solid #dbe3e9;border-radius:12px;margin:18px 0}}h2{{margin:0 0 14px;font-size:23px}}h3{{margin:0 0 8px}}p{{margin:8px 0}}.stats,.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}}.cards{{grid-template-columns:repeat(auto-fit,minmax(min(100%,310px),1fr))}}article{{border:1px solid #dce4ea;border-radius:9px;padding:16px;min-width:0}}.stats article{{background:white}}.stats b{{display:block;font-size:30px;color:#0b6573}}.stats span{{color:#506472}}.note{{background:#fff6e2;padding:10px 12px;border-radius:6px;color:#715308;font-size:14px}}table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{text-align:left;padding:10px;border-bottom:1px solid #dce3e8;vertical-align:top}}.state,.pill{{background:#e8f0f0;color:#225858;padding:3px 7px;border-radius:5px;font-size:12px}}dl{{display:grid;grid-template-columns:minmax(90px,35%) 1fr;gap:8px;margin:12px 0}}dt{{font-weight:600;color:#345365}}dd{{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}}summary{{cursor:pointer;color:#0a5b91;margin:8px 0}}.ad-top{{display:flex;justify-content:space-between;gap:8px;align-items:flex-start}}@media(max-width:600px){{section{{padding:14px}}dl{{grid-template-columns:1fr}}dd{{margin-bottom:8px}}}}</style></head>
    <body><header><p>Web2Sheet · Research workflow</p><h1>{esc(q)}</h1><p>{esc(r)} · {esc(summary['generated_at'])} · Local saved evidence</p></header><main>
    <nav><a href="#status">Run status</a><a href="#ads">Ads</a><a href="#market">Market research</a><a href="#visual">Visual reviews</a><a href="#strategy">Strategy</a><a href="#sources">Collect sources</a><a href="workflow_summary.json">Summary JSON</a></nav>
    <div class="stats">{stat}</div><p class="note">Research signals, not proven winning ads. Status refers to the last saved observation. Missing metrics are not zeros. No images or videos are fetched automatically.</p>
    <section id="status"><h2>Run status</h2><div style="overflow:auto"><table><thead><tr><th>Stage</th><th>Status</th><th>Details</th></tr></thead><tbody>{step_rows}</tbody></table></div>
    <p>Detailed reports: <a href="ranking/winning_ads_report.html">Ad ranking</a> · <a href="creative/creative_report.html">Creative analysis</a> · <a href="market/market_report.html">Market & Trends chart</a> · <a href="concepts/creative_briefs.txt">Text briefs</a> · <a href="strategy.json">Strategy JSON</a> · <a href="ads.json">Full captured ad records</a></p></section>
    <section id="ads"><h2>Advertisement evidence ({summary['unique_ads']})</h2><p>All saved ads matching the exact product search and country from this snapshot. Review irrelevant and unranked records. Other search scopes and unscoped ads are excluded.</p><div class="cards">{ads_html}</div></section>
    <section id="market"><h2>Market & competitor evidence</h2><h3>Creative angles</h3><ul>{angles}</ul><h3>Competitor catalogue pages</h3><ul>{competitor_list}</ul><h3>Customer discussion topics</h3><ul>{topics}</ul><p>Trends exports: {market['trends_exports']} — <a href="market/market_report.html">view chart and evidence</a>. If none, import the real CSV; no chart is fabricated.</p></section>
    <section id="visual"><h2>Visual analysis</h2><div class="cards">{linked_visual}</div></section>
    <section id="strategy"><h2>Marketing strategy</h2><p>Original rule-based test concepts, not recommendations based on paid campaign performance.</p><div class="cards">{concepts}</div><h3>Audience research hypotheses</h3><ul>{aud}</ul><h3>Testing plan</h3><ol>{tests}</ol><h3>Optional AI draft</h3>{ai_html}<h3>Limitations</h3><ul>{limitations}</ul></section>
    <section id="sources"><h2>Collect more evidence</h2><p>Open these public source pages, use permitted collection and sync your Web2Sheet captures. For competitor and customer research, import a research JSON; import Trends CSV from Google Trends. Approved live API adapters may be used if configured.</p><ul>{sources_html}</ul><p><a href="market/research_prompt.txt">Research JSON handoff template</a></p></section></main></body></html>"""
    (folder/'index.html').write_text(page,encoding='utf-8')

def import_ad_export(db, path):
    obj=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if isinstance(obj,dict):obj=obj.get('rows') or obj.get('ads')
    if not isinstance(obj,list) or not obj or len(obj)>10000:
        raise ValueError('Provide a Web2Sheet ad export (list of 1–10,000 records).')
    records=[x.get('original_evidence',x) if isinstance(x,dict) else x for x in obj]
    # Validate the entire explicit import before writing; normalize with the existing engine.
    for row in records:engine.normalize(row)
    total=0
    for i in range(0,len(records),100):
        total+=engine.ingest(db,records[i:i+100])['new_observations']
    return total

def run(db,query,country,out=None,ad_export=None,research_json=None,trends_csv=None,period='User-selected timeframe',
        live=False,media_file=None,ad_id=None,seconds=0,ai=False,brand='',feature='',offer='',verified=False,
        synonyms=None,progress=print,on_ready=None,cloud_text_ok=False,cloud_media_ok=False,agent=False):
    q,r=market_engine.validate_scope(query,country);db=Path(db).resolve()
    if not db.is_file():raise ValueError('Existing SQLite database not found. Put this workflow folder inside Web2Sheet_SQLite_Engine, beside START_DATABASE.bat, or choose the actual database path.')
    # Check correct schema before any optional writes.
    winning_ads.load_snapshot(db)
    base=Path(out) if out else db.parent/'workflow_runs'
    scope_key=hashlib.sha256((q.casefold()+'|'+r).encode()).hexdigest()[:12]
    stamp=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    folder=base/scope_key/stamp;folder.mkdir(parents=True,exist_ok=False)
    summary={'query':q,'country':r,'generated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'stages':[]}
    def status(stage,state,detail):
        summary['stages'].append({'stage':stage,'status':state,'detail':detail})
        progress(f'{stage}: {state} — {detail}')
        write_json(folder/'workflow_summary.json',summary)
    def attempt(label,func):
        try:
            result=func()
            status(label,'Complete',str(result))
            return result
        except Exception as e:
            status(label,'Failed',f'{type(e).__name__}: {str(e)[:250]}')
            return None
    if ad_export:attempt('Ad export import',lambda:import_ad_export(db,ad_export))
    rows=winning_ads.load_snapshot(db)
    captured,_=winning_ads.select_latest(rows,q,r)
    summary['unique_ads']=len(captured)
    summary['unscoped_observations_not_assigned']=sum(1 for x in rows if not x.get('query') or not x.get('country'))
    status('Advertisement snapshot','Complete' if captured else 'No matching evidence',f'{len(captured)} saved ads for exact query and country; no fresh ads fetched. Unscoped ads are not assigned.')
    rules=dict(winning_ads.PRESETS)
    if synonyms:
        old=dict(rules.get(q.casefold(),{}));old['direct']=list(dict.fromkeys([q]+old.get('direct',[])+[s.strip() for s in synonyms.split(',') if s.strip()]))
        rules[q.casefold()]=old
    ranked=winning_ads.analyze(rows,q,r,rules);winning_ads.write_outputs(ranked,folder/'ranking')
    creative=creative_engine.analyze(rows,q,r,rules);creative_engine.write(creative,folder/'creative')
    write_json(folder/'ads.json',captured)
    status('Ranking and copy analysis','Complete',f'{creative["eligible_ads"]} ranked research candidates; all matching cards retained.')
    if research_json:attempt('Web/competitor research import',lambda:market_engine.import_json(db,q,r,research_json))
    if trends_csv:attempt('Google Trends CSV import',lambda:market_engine.import_trends(db,q,r,trends_csv,period))
    if live:
        progress('Requesting only configured, approved live sources...')
        try:
            live_status=market_engine.collect_authorized(db,q,r)
            for s in live_status:
                status(s['source'],s['status'],f'{s["records"]} records; {s.get("reason","see source settings")}')
        except Exception as e:status('Authorized market sources','Failed',type(e).__name__)
    else:status('Live market sources','Not requested','Use authorized credentials only; saved research can still be used.')
    market=market_engine.report(db,q,r,ad_override=rows);market_engine.write(market,folder/'market')
    status('Market intelligence','Complete' if market['evidence'] else 'No matching evidence',
           f'{market["competitor_pages"]} competitor pages, {market["customer_discussion_count"]} discussions, {market["trends_exports"]} Trends exports. Saved evidence, not fresh unless explicitly collected.')
    # Write a usable rule-based plan and report BEFORE any expensive model calls.
    concepts=ad_generation.generate(q,r,brand,feature,offer,verified,creative,market);ad_generation.write(concepts,folder/'concepts')
    visual=visual_bridge.saved_reviews(db,q,r,ranked['ads'])
    plan=integrated_strategy.build(q,r,creative,market,visual,brand,feature,offer,verified)
    def save():
        import decision_engine
        write_json(folder/'decisions.json',decision_engine.packet(q,r,creative,market,captured,visual))
        summary['visual_reviews']=len(plan['visual_reviews'])
        summary['ai_available']=plan.get('ai_draft') is not None
        summary['agent_status']=plan.get('agent',{}).get('status')
        write_json(folder/'workflow_summary.json',summary)
        write_json(folder/'strategy.json',plan)
        report_html(folder,summary,ranked,creative,market,plan,captured)
    status('Strategy','Complete','Five original template-based concepts and evidence-linked testing plan; not proven performance.')
    if media_file:
        status('Visual analysis','Requested','One local image/frame; cached results reused. New configured AI model requests can take several minutes.')
    else:status('Visual analysis','Saved reviews' if visual else 'Not requested',f'{len(visual)} existing scoped review(s).')
    status('AI agent' if agent else 'AI text draft','Requested' if (ai or agent) else 'Not requested','Optional; base report does not depend on AI.')
    save()
    progress('Base report ready: '+str(folder/'index.html'))
    if on_ready:
        try: on_ready(folder/'index.html')
        except Exception: progress('If the browser did not open, open index.html manually.')
    if media_file:
        try:
            if not ad_id:raise ValueError('A saved Library ID or Google creative ID is required.')
            progress('Processing one permitted local image or video frame with the configured AI model, if not cached...')
            _,cached=visual_bridge.review(db,q,r,ranked['ads'],ad_id,media_file,seconds,cloud_authorized=cloud_media_ok)
            status('Visual analysis result','Complete','Reused cached result.' if cached else 'Saved one model-reviewed image/frame in SQLite; verify observations.')
            visual=visual_bridge.saved_reviews(db,q,r,ranked['ads'])
            plan=integrated_strategy.build(q,r,creative,market,visual,brand,feature,offer,verified)
        except Exception as e:status('Visual analysis result','Failed',f'{type(e).__name__}: {str(e)[:250]}')
        save()
    if agent:
        try:
            import research_agent
            result=research_agent.execute(db,q,r,creative,market,captured,visual,cloud_approved=cloud_text_ok,progress=progress)
            plan['agent']=result
            plan['ai_draft']=research_agent.ai_draft(result)
            status('Agent result','Complete' if result['status'] in ('checked_draft','local_only') else 'Partial',result['status']+'; local evidence retained; no publication or spending.')
        except Exception:
            status('Agent result','Failed','Agent could not complete. The previously saved local research remains available.')
        save()
    elif ai:
        try:
            progress('Asking configured AI model for one short draft. Cloud requests have bounded timeouts; optional local mode may be slower.')
            plan['ai_draft']=(integrated_strategy.cloud_draft(q,r,creative,plan) if cloud_text_ok else integrated_strategy.gemma_draft(q,r,creative,plan))
            status('AI text result','Partial' if plan['ai_draft']['truncated'] else 'Complete','Unverified model draft; evidence is linked in strategy JSON.')
        except Exception as e:status('AI text result','Failed',f'{type(e).__name__}: {str(e)[:250]}')
        save()
    progress('Complete. Report: '+str(folder/'index.html'))
    return folder

def cli():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',default=str(DEFAULT_DB));p.add_argument('--query');p.add_argument('--country',default='IN')
    for option in ['out','ad-export','research-json','trends-csv','media-file','ad-id','synonyms']:
        p.add_argument('--'+option)
    p.add_argument('--period',default='User-selected timeframe');p.add_argument('--seconds',type=float,default=0)
    p.add_argument('--brand',default='');p.add_argument('--feature',default='');p.add_argument('--offer',default='')
    for option in ['live','ai','verified','interactive']:p.add_argument('--'+option,action='store_true')
    a=p.parse_args()
    def path(msg):return input(msg).strip().strip('"') or None
    def yes(msg):return input(msg+' [y/N]: ').strip().lower() in ('y','yes')
    if a.interactive:
        print('WEB2SHEET — CONNECTED LOCAL RESEARCH\n')
        if not Path(a.db).is_file():
            a.db=path('Drag your existing research.sqlite into this window: ') or a.db
        a.query=input('Product name (same search used in Web2Sheet): ').strip()
        a.country=input('Country code [IN]: ').strip() or 'IN'
        if yes('Import additional research or authorized visual evidence?'):
            a.ad_export=path('Web2Sheet ad JSON (Enter to skip): ')
            a.research_json=path('Competitor / customer research JSON (Enter to skip): ')
            a.trends_csv=path('Google Trends interest CSV (Enter to skip): ')
            if a.trends_csv:a.period=input('Time range shown in the CSV export: ').strip() or a.period
            a.live=yes('Run configured, approved live API sources?')
            a.media_file=path('Authorized local ad image/video (Enter to skip): ')
            if a.media_file:
                a.ad_id=input('Matching saved ad ID: ').strip()
                if Path(a.media_file).suffix.lower() in visual_bridge.VIDEO:a.seconds=float(input('Frame time in seconds [0]: ') or '0')
        a.ai=yes('Generate one additional AI text draft? This may take several minutes')
    if not a.query:raise ValueError('Enter a product name.')
    folder=run(db=a.db,query=a.query,country=a.country,out=a.out,ad_export=a.ad_export,
               research_json=a.research_json,trends_csv=a.trends_csv,period=a.period,live=a.live,
               media_file=a.media_file,ad_id=a.ad_id,seconds=a.seconds,ai=a.ai,brand=a.brand,feature=a.feature,
               offer=a.offer,verified=a.verified,synonyms=a.synonyms,progress=lambda x:print(x,flush=True),
               on_ready=(lambda p:webbrowser.open(p.resolve().as_uri())) if a.interactive else None)
    if a.interactive and (a.media_file or a.ai):print('Refresh the open report to see the final model results.')

if __name__=='__main__':
    try:cli()
    except KeyboardInterrupt:print('\nStopped. If the base report was already created, it remains available.');sys.exit(130)
    except (ValueError,OSError,sqlite3.Error,TypeError,KeyError) as e:print('Error:',e);sys.exit(1)
