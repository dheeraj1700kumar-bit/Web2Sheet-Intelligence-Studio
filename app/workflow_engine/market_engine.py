"""Market intelligence companion to Web2Sheet's existing SQLite database."""
import argparse, collections, hashlib, html, json, os, re, sqlite3, sys
from datetime import datetime,timezone,date
from pathlib import Path
from urllib.parse import urlencode,urlsplit,urlunsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
import market_trends as trends
import market_ranking as rank

HERE=Path(__file__).resolve().parent
TOPICS={
 "Comfort / irritation":["comfort","uncomfortable","rash","irritation","itch","soft","rough"],
 "Leak protection / fit":["leak","leakage","absorbent","absorbency","heavy flow","wings","fit","overnight"],
 "Affordability / value":["price","expensive","affordable","budget","cost","value","discount","pricing"],
 "Material / transparency":["cotton","fragrance","scented","material","ingredients","transparency","organic"],
 "Availability / convenience":["available","availability","stock","delivery","disposal","portable","convenience"],
 "Durability / quality":["durability","durable","break","quality","battery","sturdy"],
 "Ease of use":["easy to use","difficult","setup","cleaning","maintenance"],
 "Compatibility / sizing":["size","compatible","compatibility","fit","sizing"],
}
KINDS={"reddit":"Customer discussion","competitor":"Competitor product page","web_candidate":"Web search candidate","customer_other":"Other customer evidence","google_trends":"Google Trends CSV"}
def now():return datetime.now(timezone.utc).isoformat()
def canon(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def safe_url(url):
    u=urlsplit(str(url).strip())
    if u.scheme!="https" or not u.hostname or u.username or u.password:raise ValueError("Evidence URL must be HTTPS without credentials.")
    if u.hostname in {"localhost","127.0.0.1","::1"}:raise ValueError("Use a public evidence URL.")
    return urlunsplit((u.scheme,u.netloc,u.path,u.query,""))
def validate_scope(query,region):
    q=str(query).strip();r=str(region).strip().upper()
    if not q or len(q)>200 or not re.fullmatch(r"[A-Z]{2}",r):raise ValueError("Enter a product query and two-letter country code.")
    return q,r
def connect(db):
    if not Path(db).is_file():raise ValueError("Existing research.sqlite not found. Start your Web2Sheet database once.")
    c=sqlite3.connect(db,timeout=15)
    c.executescript("""CREATE TABLE IF NOT EXISTS market_evidence (
    query_key TEXT NOT NULL,region TEXT NOT NULL,source TEXT NOT NULL,evidence_hash TEXT NOT NULL,retrieved_at TEXT NOT NULL,payload TEXT NOT NULL,
    PRIMARY KEY(query_key,region,source,evidence_hash));
    CREATE TABLE IF NOT EXISTS market_runs (id INTEGER PRIMARY KEY,query_key TEXT NOT NULL,region TEXT NOT NULL,retrieved_at TEXT NOT NULL,payload TEXT NOT NULL);""")
    return c
def normalize(item,q,r):
    if not isinstance(item,dict):raise ValueError("Each evidence record must be an object.")
    kind=str(item.get("source",""))
    if kind not in KINDS or kind=="google_trends":raise ValueError("Import Trends using a CSV; unsupported evidence type.")
    url=safe_url(item.get("url",""));host=urlsplit(url).hostname
    if kind=="reddit" and not (host=="reddit.com" or host.endswith(".reddit.com")):raise ValueError("Reddit evidence must link to Reddit.")
    # Normalize discussion URLs so tracking params and comment-specific URLs don't double-count a thread.
    if kind=="reddit":
        m=re.match(r"^/r/([^/]+)/comments/([a-z0-9]+)",urlsplit(url).path,re.I)
        if m:url=f"https://www.reddit.com/r/{m[1]}/comments/{m[2]}/"
    summary=str(item.get("summary") or "").strip()[:1600]
    if not summary:raise ValueError("Evidence needs a non-empty factual summary.")
    stamp=str(item.get("retrieved_at") or now())
    try:datetime.fromisoformat(stamp.replace("Z","+00:00"))
    except ValueError:raise ValueError("Evidence retrieval date must be ISO formatted.")
    supplied=str(item.get("evidence_status") or "user_imported")[:80]
    # An imported/importable record is not independently verified by the local engine.
    if supplied not in {"search_index_summary","user_imported","authorized_api_candidate","authorized_search_candidate"}:supplied="user_imported"
    return {"source":kind,"query":q,"region":r,"url":url,"title":str(item.get("title") or "Source")[:240],
        "summary":summary,"brand":str(item.get("brand") or "").strip()[:100] or None,"retrieved_at":stamp,
        "evidence_status":supplied,"region_basis":"Research query scope; not proof of each author's geography."}
def store(db,q,r,items):
    q,r=validate_scope(q,r)
    with connect(db) as c:
        inserted=0
        for item in items:
            # Each query/region/source/version is isolated. Repeat identical evidence is idempotent.
            fingerprint=hashlib.sha256(canon({k:v for k,v in item.items() if k!="retrieved_at"}).encode()).hexdigest()
            inserted+=c.execute("INSERT OR IGNORE INTO market_evidence VALUES(?,?,?,?,?,?)",(q.casefold(),r,item["source"],fingerprint,item["retrieved_at"],canon(item))).rowcount
    return inserted
def audit(db,q,r,status):
    with connect(db) as c:c.execute("INSERT INTO market_runs(query_key,region,retrieved_at,payload) VALUES(?,?,?,?)",(q.casefold(),r,now(),canon(status)))
def evidence(db,q,r):
    with connect(db) as c:
        values=[json.loads(v[0]) for v in c.execute("SELECT payload FROM market_evidence WHERE query_key=? AND region=? ORDER BY retrieved_at DESC,rowid DESC",(q.casefold(),r))]
        runs=[json.loads(v[0]) for v in c.execute("SELECT payload FROM market_runs WHERE query_key=? AND region=? ORDER BY id DESC LIMIT 8",(q.casefold(),r))]
    # Latest per URL except Trends, where each export is distinct and must not be merged.
    unique={}
    for v in values:
        key=(v["source"],v["url"] if v["source"]!="google_trends" else v["id"])
        unique.setdefault(key,v)
    return list(unique.values()),runs
def import_json(db,q,r,path):
    obj=json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(obj,dict) or not isinstance(obj.get("records"),list):raise ValueError("Expected a research JSON object with records.")
    if str(obj.get("query","")).casefold()!=q.casefold() or str(obj.get("region","")).upper()!=r:raise ValueError("Import query/region doesn't match this report.")
    if len(obj["records"])>500:raise ValueError("Max 500 records per import.")
    records=[normalize(x,q,r) for x in obj["records"]]
    n=store(db,q,r,records);audit(db,q,r,[{"source":"external research import","status":"imported","records":len(records),"new":n}]);return n
def import_trends(db,q,r,path,period,source_url=""):
    record=trends.parse_csv(Path(path).read_text(encoding="utf-8-sig"),q,r,period,source_url)
    # Distinct dates only. A malformed export must not create duplicate observations.
    for s in record["series"]:
        if len({d for d,v in s["points"]})!=len(s["points"]):raise ValueError("Duplicate dates in Trends export.")
    record.update(query=q,region=r,region_basis="User-declared export region; check the CSV column labels.")
    n=store(db,q,r,[record]);audit(db,q,r,[{"source":"Google Trends CSV","status":"imported","records":1,"new":n}]);return n
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def request_json(url,headers):
    with build_opener(NoRedirect()).open(Request(url,headers=headers),timeout=20) as resp:
        data=resp.read(4*1024*1024+1)
        if len(data)>4*1024*1024:raise ValueError("Source response too large.")
        return json.loads(data)
def collect_authorized(db,q,r):
    """Optional real network adapters. Requires explicit environment setup and menu choice."""
    statuses=[];items=[]
    base=os.environ.get("SEARXNG_URL","").strip()
    token=os.environ.get("REDDIT_ACCESS_TOKEN","").strip();agent=os.environ.get("REDDIT_USER_AGENT","").strip()
    def attempt(name,configured,func):
        if not configured:statuses.append({"source":name,"status":"not configured","records":0});return
        try:
            found=func();new=store(db,q,r,found);items.extend(found)
            statuses.append({"source":name,"status":"success","records":len(found),"new":new})
        except (HTTPError,URLError,TimeoutError,ValueError,OSError,TypeError,KeyError) as exc:
            statuses.append({"source":name,"status":"error","records":0,"reason":f"HTTP {exc.code}" if isinstance(exc,HTTPError) else type(exc).__name__})
    def web():
        u=urlsplit(base)
        if u.scheme not in {"https","http"} or not u.hostname or u.username or u.password:raise ValueError("Invalid configured search endpoint.")
        records=[]
        for term in [f"{q} {r} brands buy product",f"{q} {r} customer problems"]:
            payload=request_json(base.rstrip("/")+"/search?"+urlencode({"q":term,"format":"json"}),{"Accept":"application/json","User-Agent":"Web2SheetMarketIntelligence/1.0"})
            for row in payload.get("results",[])[:20]:
                if not row.get("url") or not row.get("content"):continue
                # Do not treat indexed snippets as verified competitor pages.
                try:records.append(normalize({"source":"web_candidate","url":row["url"],"title":row.get("title"),"summary":row["content"],"evidence_status":"authorized_search_candidate"},q,r))
                except ValueError:continue
        return list({(x["url"],x["source"]):x for x in records}.values())
    def reddit():
        data=request_json("https://oauth.reddit.com/search?"+urlencode({"q":q,"limit":25,"sort":"relevance","type":"link","raw_json":1}),{"Authorization":"Bearer "+token,"User-Agent":agent,"Accept":"application/json"})
        found=[]
        for child in data.get("data",{}).get("children",[]):
            d=child.get("data",{});link=str(d.get("permalink",""))
            if not link.startswith("/r/"):continue
            body=str(d.get("title",""))+" "+str(d.get("selftext",""))
            tags=[label for label,keys in TOPICS.items() if rank.terms(body,keys)]
            # No usernames, full post bodies, or personal sensitive details retained.
            found.append(normalize({"source":"reddit","url":"https://www.reddit.com"+link,"title":"Relevant Reddit discussion","summary":"Detected discussion topics: "+(", ".join(tags) if tags else "Manual relevance and topic review required"),"evidence_status":"authorized_api_candidate"},q,r))
        return found
    attempt("Authorized web search",bool(base) and os.getenv("SEARXNG_APPROVED","").lower()=="true",web)
    attempt("Authorized Reddit API",bool(token and agent) and os.getenv("REDDIT_APPROVED","").lower()=="true",reddit)
    statuses.append({"source":"Google Trends","status":"CSV import required","records":0})
    audit(db,q,r,statuses);return statuses
def report(db,q,r,ad_override=None):
    items,runs=evidence(db,q,r)
    ads=ad_override if ad_override is not None else rank.load_snapshot(db)
    ranked=rank.analyze(ads,q,r)
    counts=collections.Counter();topic_evidence=collections.defaultdict(list)
    discussions=[v for v in items if v["source"] in {"reddit","customer_other"}]
    for row in discussions:
        for label,words in TOPICS.items():
            if rank.terms(row["summary"],words):
                counts[label]+=1;topic_evidence[label].append({"url":row["url"],"summary":row["summary"]})
    competitors=[x for x in items if x["source"]=="competitor"]
    competitor_counts=collections.Counter(x["brand"] or urlsplit(x["url"]).hostname for x in competitors)
    series=[x for x in items if x["source"]=="google_trends"]
    trend_stats=[]
    for export in series:
        for term in export["series"]:
            usable=[(d,v) for d,v in term["points"] if v is not None]
            if not usable:continue
            first,last=usable[0],usable[-1];peak=max(usable,key=lambda v:v[1])
            trend_stats.append({"export_id":export["id"],"period":export["period"],"term":term["name"],"valid_points":len(usable),"first_date":first[0],"first_index":first[1],"latest_date":last[0],"latest_index":last[1],"change_index_points":round(last[1]-first[1],2),"peak_date":peak[0],"peak_index":peak[1]})
    return {"query":q,"region":r,"generated_at":now(),"ad_snapshot_count":ranked["unique_ads"],"advertiser_counts":ranked["advertisers"],
            "source_counts":dict(collections.Counter(x["source"] for x in items)),"customer_discussion_count":len(discussions),
            "customer_topic_counts":dict(counts.most_common()),"customer_topic_evidence":dict(topic_evidence),"competitor_pages":len(competitors),"competitor_brand_counts":dict(competitor_counts),
            "trends_exports":len(series),"trend_statistics":trend_stats,"recent_collection_runs":runs,"evidence":items,
            "limitations":"Observed advertising count is not market share. Discussion topics are heuristic signals from a small selected sample, not prevalence or medical facts. Indexed snippets are not verified full pages. Trends scores are relative within each export, not search volume or sales. No missing values are invented."}
def links(q,r):
    return {"Google Trends (past 12 months)":"https://trends.google.com/trends/explore?"+urlencode({"q":q,"geo":r,"date":"today 12-m"}),
    "Google competitor search":"https://www.google.com/search?"+urlencode({"q":f"{q} {r} brands buy official product"}),
    "Google customer discussion search":"https://www.google.com/search?"+urlencode({"q":f"site:reddit.com {q} {r} complaints recommendations"}),
    "Reddit search":"https://www.reddit.com/search/?"+urlencode({"q":q})}
def brief(q,r):
    return f"""Research {q} for market {r} using permitted public web search. Find actual official competitor pages and public customer discussions. Include URLs, factual paraphrases, retrieval dates and brand name when applicable. Do not scrape restricted endpoints or invent demand metrics. No usernames or personal details. Do not treat search snippets as full-page verification. Return a downloadable JSON object exactly in this shape (records can be empty if none verified):
{json.dumps({"query":q,"region":r,"records":[{"source":"competitor OR reddit OR web_candidate OR customer_other","url":"https://example.com","title":"Source description","summary":"Brief evidence-backed paraphrase","brand":None,"retrieved_at":"ISO date","evidence_status":"search_index_summary"}]},indent=2)}
Use separate Google Trends CSV export for interest data; never fabricate numeric series."""
def write(rep,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    q,r=rep["query"],rep["region"]
    (out/"market_intelligence.json").write_text(json.dumps(rep,ensure_ascii=False,indent=2),encoding="utf-8")
    (out/"research_prompt.txt").write_text(brief(q,r),encoding="utf-8")
    esc=lambda x:html.escape(str(x),quote=True)
    def table(d):return "<table><tbody>"+("".join(f"<tr><td>{esc(k)}</td><td>{esc(v)}</td></tr>" for k,v in d.items()) or "<tr><td>No evidence yet.</td></tr>")+"</tbody></table>"
    source_links="".join(f'<li><a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(name)}</a></li>' for name,url in links(q,r).items())
    charts=[]
    for e in rep["evidence"]:
        if e["source"]=="google_trends":charts.append(trends.chart(e))
    trend_html="".join(charts) or "<p>No real trend series imported. Download the Interest over time CSV from Google Trends, then use menu option 2.</p>"
    trend_table="".join(f"<tr><td>{esc(t['term'])}</td><td>{esc(t['period'])}</td><td>{esc(t['latest_date'])}</td><td>{esc(t['latest_index'])}</td><td>{esc(t['change_index_points'])}</td><td>{esc(t['peak_index'])}</td></tr>" for t in rep["trend_statistics"])
    if trend_table:trend_html+="<table><thead><tr><th>Term</th><th>Period</th><th>Latest date</th><th>Latest index</th><th>Change in index points (first to last)</th><th>Peak index</th></tr></thead><tbody>"+trend_table+"</tbody></table><p>Compare only series from the same jointly scaled export; index changes are not changes in sales or absolute demand.</p>"
    evidence_links="".join("<h3>"+esc(k)+"</h3><ul>"+"".join(f'<li><a href="{esc(e["url"])}" target="_blank" rel="noopener noreferrer">Discussion evidence</a> — {esc(e["summary"])}</li>' for e in group)+"</ul>" for k,group in rep["customer_topic_evidence"].items())
    records="".join(f'<tr><td>{esc(KINDS[e["source"]])}</td><td>{esc(e.get("brand") or e.get("title") or "")}</td><td>{esc(e.get("summary") or e.get("period") or "")}</td><td>{esc(e["evidence_status"])}<br>{esc(e["retrieved_at"])}</td><td><a href="{esc(e["url"])}" target="_blank" rel="noopener noreferrer">Source</a></td></tr>' for e in rep["evidence"])
    statuses="".join(f'<li>{esc(x["source"])}: {esc(x["status"])} ({esc(x.get("records",0))} records)</li>' for x in (rep["recent_collection_runs"][0] if rep["recent_collection_runs"] else []))
    html_report=f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Market intelligence</title><style>
    body{{font:15px/1.6 system-ui;background:#f5f7fa;color:#19283d;max-width:1200px;margin:32px auto;padding:0 22px}}h1{{font-size:34px;line-height:1.2;margin-bottom:6px}}p{{color:#46576d}}section{{background:white;border:1px solid #dce3eb;border-radius:12px;padding:20px;margin:16px 0;overflow:auto}}.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}.stat{{padding:16px;background:white;border:1px solid #dce3eb;border-radius:10px}}.stat strong{{font-size:29px;display:block;color:#174b98}}table{{border-collapse:collapse;width:100%}}td,th{{padding:9px;text-align:left;border-bottom:1px solid #e5e9ef;vertical-align:top}}th{{background:#edf2f8}}a{{color:#235bb1}}@media(max-width:600px){{.grid{{grid-template-columns:1fr}}}}
    </style><h1>Market intelligence</h1><p>{esc(q)} · {esc(r)} · {esc(rep["generated_at"][:10])}</p>
    <div class="grid"><div class="stat"><strong>{rep["ad_snapshot_count"]}</strong>Observed ads</div><div class="stat"><strong>{rep["customer_discussion_count"]}</strong>Customer discussions</div><div class="stat"><strong>{rep["competitor_pages"]}</strong>Competitor pages</div></div>
    <section><h2>Search interest over time</h2>{trend_html}</section><section><h2>Customer discussion signals</h2>{table(rep["customer_topic_counts"])}<p>Counts are distinct discussion sources containing topic signals, not percentages of customers.</p>{evidence_links}</section>
    <section><h2>Competitor product pages</h2>{table(rep["competitor_brand_counts"])}</section><section><h2>Observed advertiser counts</h2>{table(rep["advertiser_counts"])}</section>
    <section><h2>Evidence and source links</h2><table><thead><tr><th>Source type</th><th>Name</th><th>Summary</th><th>Evidence status</th><th>Link</th></tr></thead><tbody>{records or '<tr><td>No imported evidence yet.</td></tr>'}</tbody></table><p>{esc(rep["limitations"])}</p></section>
    <section><h2>Research sources</h2><ul>{source_links}</ul><p>Latest collection/import status</p><ul>{statuses or '<li>No recent collection run.</li>'}</ul><p>For a new search, open the sources or use research_prompt.txt with a web-enabled assistant; import its JSON. Authorized APIs are optional.</p></section>"""
    (out/"market_report.html").write_text(html_report,encoding="utf-8")
def main():
    p=argparse.ArgumentParser();p.add_argument("--db",default=str(HERE/"data/research.sqlite"));p.add_argument("--query");p.add_argument("--country");p.add_argument("--out",default=str(HERE/"data/market_intelligence"));p.add_argument("--import-json");p.add_argument("--trends-csv");p.add_argument("--period",default="User-selected timeframe");p.add_argument("--source-url",default="");p.add_argument("--collect-authorized",action="store_true");p.add_argument("--interactive",action="store_true");a=p.parse_args()
    if a.interactive:
        a.query=input("Product searched in Web2Sheet: ").strip();a.country=input("Country code (e.g. IN): ").strip()
    q,r=validate_scope(a.query or "",a.country or "")
    def path_prompt(msg):return input(msg).strip().strip('"')
    if a.interactive:
        print("\n1. View report from saved evidence\n2. Import Google Trends CSV\n3. Import web research JSON\n4. Run configured authorized live sources\n5. Import supplied sanitary pads India research snapshot")
        choice=input("Choose 1–5: ").strip()
        if choice=="2":a.trends_csv=path_prompt("CSV file path (drag file into this window): ");a.period=input("Time range shown in Trends: ").strip() or a.period
        elif choice=="3":a.import_json=path_prompt("Research JSON file path (drag file here): ")
        elif choice=="4":a.collect_authorized=True
        elif choice=="5":a.import_json=str(HERE/"sanitary_pads_IN_research.json")
        elif choice!="1":raise ValueError("Choose an option from 1 to 5.")
    if a.import_json:print("New evidence",import_json(a.db,q,r,a.import_json))
    if a.trends_csv:print("New Trends exports",import_trends(a.db,q,r,a.trends_csv,a.period,a.source_url))
    if a.collect_authorized:print(json.dumps(collect_authorized(a.db,q,r),indent=2))
    rep=report(a.db,q,r);write(rep,a.out)
    print(f"Report includes {rep['ad_snapshot_count']} ads, {rep['customer_discussion_count']} discussions, {rep['competitor_pages']} pages, {rep['trends_exports']} Trends exports.")
    print("Report:",Path(a.out)/"market_report.html")
if __name__=="__main__":
    try:main()
    except (ValueError,OSError,sqlite3.Error,json.JSONDecodeError) as exc:print("Market Intelligence:",exc);sys.exit(1)
