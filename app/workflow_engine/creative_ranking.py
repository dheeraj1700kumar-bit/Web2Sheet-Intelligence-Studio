"""Read-only ad research ranking. Standard library, no network calls or media downloads."""
import argparse
import collections
import csv
import hashlib
import html
import json
import re
import sqlite3
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit,parse_qs

HERE=Path(__file__).resolve().parent
MISSING={"","not disclosed in captured evidence","n/a (displayed)","n/a","unknown"}
PRESETS={"sanitary pads":{
    "direct":["sanitary pad","sanitary pads","sanitary napkin","sanitary napkins","comfort pads","xl pads","cotton pads","absorbent pads","organic pad","period pads"],
    "related":["period panty","period panties","period care","period product","period products","period","menstrual","menstruation","പീരീഡ്","पीरियड","pads"],
    "adjacent":["period panty","period panties","period care panty","period care panties","period underwear","menstrual cup"],
    "exclude":["ivf","fertility clinic","beauty haul","brightening roll on"],
}}
ANGLES={
    "Comfort / softness":["comfort","comfortable","soft","softness","cotton"],
    "Irritation / rash concerns":["rash","irritation","irritating","itch","fragrance"],
    "Leak protection":["leak","leakage","absorbent","absorbency","flow"],
    "Offer / pricing":["discount","deal","offer","code","₹","rs.","% off","buy any"],
    "Convenience / accessibility":["blinkit","delivery","delivered","disposable","doorstep"],
    "Natural material positioning":["organic","plant-based","natural","cotton"],
    "Social proof / community":["customers","community","reviews","testimonial"],
}
def present(v):return v is not None and str(v).strip().casefold() not in MISSING
def terms(text,items):
    matches=[]
    for word in items:
        # Letter/number boundary only on alphanumeric endpoints, preserving currency symbols.
        w=word.casefold().strip()
        if not w:continue
        pattern=(r"(?<!\w)" if w[0].isalnum() else "")+re.escape(w)+(r"(?!\w)" if w[-1].isalnum() else "")
        if re.search(pattern,text.casefold()):matches.append(word)
    return matches
def text_key(text):
    # Exact normalized full captured text only; does not assert same creative artwork.
    return " ".join(re.sub(r"^\s*track\s+","",text,flags=re.I).casefold().split())
def get_relevance(row,q,config):
    text=" ".join(str(row.get(k) or "") for k in ("advertiser","text","title","description"))
    preset=config.get(q.casefold(),{})
    direct=preset.get("direct",[q] if q else [])
    related=preset.get("related",[])
    excluded=terms(text,preset.get("exclude",[]))
    d=terms(text,direct); r=terms(text,related)
    # A manually specified exclusion is a review aid, not an assertion of intent.
    if excluded and not d:return "likely unrelated",excluded
    adjacent=terms(text,preset.get("adjacent",[]))
    if adjacent and (not d or min(text.casefold().find(w.casefold()) for w in adjacent)<min(text.casefold().find(w.casefold()) for w in d)):
        return "related category",adjacent
    if d:return "direct match",d
    if r:return "related category",r
    return "manual review",[]
def safe_ad_url(row):
    u=str(row.get("url") or ""); p=urlsplit(u); ident=str(row.get("id") or "")
    if p.scheme!="https" or p.username or p.password:return ""
    if row.get("source")=="meta_ad_library" and p.hostname in {"facebook.com","www.facebook.com","m.facebook.com"} and p.path.rstrip("/") == "/ads/library" and re.fullmatch(r"\d{5,}",ident) and parse_qs(p.query).get("id")==[ident]:
        return "https://www.facebook.com/ads/library/?id="+ident
    if row.get("source")=="google_ads_transparency" and p.hostname=="adstransparency.google.com" and re.fullmatch(r"CR\d+",ident) and re.fullmatch(r"/advertiser/AR\d+/creative/"+ident+r"/?",p.path):
        return p.scheme+"://"+p.hostname+p.path
    return ""
def load_snapshot(db):
    # Read-only connection; use the observations schema from the existing local engine.
    uri=Path(db).resolve().as_uri()+"?mode=ro"
    with sqlite3.connect(uri,uri=True,timeout=10) as con:
        import scope_assignments
        assigned=scope_assignments.load(con)
        return [scope_assignments.apply(json.loads(v[0]),assigned) for v in con.execute("SELECT payload FROM observations ORDER BY captured_at DESC,evidence_hash DESC")]
def select_latest(rows,query=None,region=None):
    seen={}; histories=collections.defaultdict(list)
    # latest within observed query/region scope, not all global ads
    for r in rows:
        if not isinstance(r,dict) or not r.get("source") or not r.get("id"):continue
        if query and str(r.get("query") or "").casefold()!=query.casefold():continue
        if region and str(r.get("country") or "").upper()!=region.upper():continue
        k=(r["source"],str(r["id"]))
        histories[k].append(r)
        if k not in seen or str(r.get("retrieved_at",""))>str(seen[k].get("retrieved_at","")):seen[k]=r
    return list(seen.values()),histories
def age(row):
    try:
        start=date.fromisoformat(row["start_date"])
        observed=date.fromisoformat(str(row.get("status_observed_at") or row["retrieved_at"])[:10])
        return (observed-start).days if start<=observed else None
    except (ValueError,TypeError,KeyError):return None
def analyze(rows,query=None,region=None,config=None):
    config=PRESETS if config is None else config
    latest,histories=select_latest(rows,query,region); result=[]
    for r in latest:
        raw=r.get("original_evidence") or {}; state=r.get("status") or "unknown"
        a=age(r);q=query or str(r.get("query") or "")
        relevance,matched=get_relevance(r,q,config)
        k=(r["source"],str(r["id"]));history=histories[k]
        active_dates={str(x.get("status_observed_at") or "")[:10] for x in history if x.get("status")=="active" and x.get("status_observed_at")}
        versions=r.get("multiple_versions")
        group=re.search(r"\b(\d+) ads? use this creative and text\b",str(raw.get("Raw visible evidence","")),re.I)
        available={k:present(v) for k,v in raw.items()}
        key=text_key(str(r.get("text") or ""))
        # No cross-brand group and no visual equivalence claim.
        fingerprint=hashlib.sha256((str(r.get("advertiser") or "").casefold()+"|"+key).encode()).hexdigest()[:16] if key and r.get("advertiser") else None
        tags=[name for name,keywords in ANGLES.items() if terms(str(r.get("text") or ""),keywords)]
        eligible=state=="active" and a is not None and relevance in ("direct match","related category") and bool(safe_ad_url(r))
        result.append({"source":r["source"],"id":str(r["id"]),"query":q,"country":r.get("country"),"advertiser":r.get("advertiser"),"ad_url":safe_ad_url(r),
            "start_date":r.get("start_date"),"observed_at":r.get("status_observed_at") or r.get("retrieved_at"),"status":state,
            "age_days":a,"research_score":round(min(a,180)/180*100) if eligible else None,"relevance":relevance,"matched_terms":matched,
            "multiple_versions":versions if present(versions) else None,"reported_shared_creative_count":int(group[1]) if group else None,
            "distinct_active_observation_dates_in_scope":len(active_dates),"observations_in_input":len(history),
            "creative_media":raw.get("Creative media observed") if present(raw.get("Creative media observed")) else None,
            "copy_group":fingerprint,"copy_angle_signals":tags,"fields_present":sum(available.values()),"fields_in_record":len(available),
            "metric_availability":{k:v.get("kind") for k,v in (r.get("metrics") or {}).items()}})
    counts=collections.Counter((r["query"].casefold(),r["country"],r["copy_group"]) for r in result if r["copy_group"])
    result.sort(key=lambda x:(x["query"].casefold(),str(x["country"] or ""),{"direct match":0,"related category":1,"manual review":2,"likely unrelated":3}[x["relevance"]],x["research_score"] is None,-(x["age_days"] if x["age_days"] is not None else -1),x["id"]))
    ranks=collections.Counter()
    for r in result:
        r["same_normalized_copy_count_in_scope"]=counts[(r["query"].casefold(),r["country"],r["copy_group"])] if r["copy_group"] else None
        if r["research_score"] is not None:
            key=(r["query"].casefold(),r["country"],r["relevance"]);ranks[key]+=1;r["rank_in_relevance_group"]=ranks[key]
        else:r["rank_in_relevance_group"]=None
    fields=sorted({k for r in latest for k in (r.get("original_evidence") or {})})
    return {"query_filter":query,"country_filter":region,"unique_ads":len(result),"input_observations_in_scope":sum(map(len,histories.values())),
        "advertisers":dict(collections.Counter(str(r.get("advertiser") or "Unknown") for r in result).most_common()),
        "relevance_counts":dict(collections.Counter(r["relevance"] for r in result)),
        "status_counts":dict(collections.Counter(r["status"] for r in result)),
        "age_buckets":dict(collections.Counter("unknown" if r["age_days"] is None else "90+" if r["age_days"]>=90 else "30–89" if r["age_days"]>=30 else "0–29" for r in result)),
        "coverage":{k:sum(present((r.get("original_evidence") or {}).get(k)) for r in latest) for k in fields},
        "method":"Rank active observed ads separately by saved query, region, relevance and elapsed calendar age. Research score = min(age/180, 1) × 100, rounded; age breaks score ties. Not a probability of success or profitability. No spend/ROAS inference. Text groups are exact normalized captured copy, not identical media. Keyword matches and excludes require human review.",
        "ads":result}
def write_outputs(report,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    (out/"winning_ads.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    cols=["rank_in_relevance_group","query","country","relevance","advertiser","id","research_score","age_days","status","start_date","observed_at","ad_url","multiple_versions","reported_shared_creative_count","same_normalized_copy_count_in_scope","creative_media","copy_angle_signals","matched_terms"]
    def cell(v):
        s=" | ".join(v) if isinstance(v,list) else "" if v is None else str(v)
        return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s
    with (out/"winning_ads.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(cols);w.writerows([cell(r.get(k)) for k in cols] for r in report["ads"])
    esc=lambda x:html.escape(str(x if x is not None else "—"),quote=True)
    rows=[]
    for r in report["ads"]:
        link=f'<a href="{esc(r["ad_url"])}" target="_blank" rel="noopener noreferrer">View ad</a>' if r["ad_url"] else "Unavailable"
        rows.append(f'<tr><td>{esc(r["rank_in_relevance_group"])}</td><td>{esc(r["advertiser"])}</td><td>{esc(r["query"])} / {esc(r["country"])}</td><td>{esc(r["relevance"])}</td><td>{esc(r["age_days"])}</td><td>{esc(r["research_score"])}</td><td>{esc(r["status"])}</td><td>{esc(r["creative_media"])}</td><td>{esc(", ".join(r["copy_angle_signals"]))}</td><td>{link}</td></tr>')
    coverage="".join(f"<tr><td>{esc(k)}</td><td>{v} / {report['unique_ads']}</td></tr>" for k,v in report["coverage"].items())
    stats="".join(f"<div><strong>{v}</strong><span>{esc(k)}</span></div>" for k,v in report["relevance_counts"].items())
    content=f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Ad research report</title><style>
    body{{font:15px system-ui;color:#172033;max-width:1200px;margin:32px auto;padding:0 20px;background:#f7f8fc}}h1{{font-size:32px;margin-bottom:4px}}p{{line-height:1.55;color:#475569}}.stats{{display:flex;gap:12px;flex-wrap:wrap;margin:22px 0}}.stats div{{background:white;border:1px solid #e1e5eb;padding:15px 22px;border-radius:10px;min-width:130px}}.stats strong{{display:block;font-size:27px;color:#194e9f}}.stats span{{color:#475569}}section{{background:white;border:1px solid #e1e5eb;border-radius:10px;margin:20px 0;padding:18px;overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:13px}}th,td{{text-align:left;border-bottom:1px solid #e1e5eb;padding:10px;vertical-align:top}}th{{background:#edf2fa;color:#1e3a5f}}a{{color:#1756ad}}.small{{font-size:13px}} </style></head><body>
    <h1>Winning ad intelligence</h1><p>{esc(report["query_filter"] or "All saved queries")} · {esc(report["country_filter"] or "All regions")} · {report["unique_ads"]} unique ad IDs. Scores are research priorities, not verified performance.</p>
    <div class="stats">{stats}</div><section><h2>Research candidates & review queue</h2><p>{esc(report["method"])}</p><table><thead><tr><th>Rank within group</th><th>Advertiser</th><th>Search / region</th><th>Relevance</th><th>Age (days)</th><th>Score / 100</th><th>Observed status</th><th>Media references</th><th>Copy signals</th><th>Evidence</th></tr></thead><tbody>{"".join(rows)}</tbody></table></section>
    <section><h2>Extraction coverage</h2><table><thead><tr><th>Field</th><th>Present</th></tr></thead><tbody>{coverage}</tbody></table><p class="small">Missing metrics do not indicate zero. Source URLs and copy signals are from captured records and are not independently verified. Ads are not fetched or played by this report.</p></section></body></html>"""
    (out/"winning_ads_report.html").write_text(content,encoding="utf-8")
def main():
    p=argparse.ArgumentParser();p.add_argument("--db",default=str(HERE/"data/research.sqlite"));p.add_argument("--json");p.add_argument("--query");p.add_argument("--country");p.add_argument("--rules");p.add_argument("--interactive",action="store_true");p.add_argument("--out",default=str(HERE/"data/winning_ads"))
    a=p.parse_args()
    if a.interactive:
        a.query=input("Enter same product search used in Meta (blank for all): ").strip() or None
        a.country=input("Enter country code e.g. IN (blank for all): ").strip() or None
    rows=json.loads(Path(a.json).read_text(encoding="utf-8-sig")) if a.json else load_snapshot(a.db)
    config=dict(PRESETS)
    if a.rules:config.update(json.loads(Path(a.rules).read_text(encoding="utf-8-sig")))
    report=analyze(rows,a.query,a.country,config)
    write_outputs(report,a.out);print(json.dumps({k:v for k,v in report.items() if k not in {"ads","coverage","advertisers"}},ensure_ascii=False,indent=2));print("Report:",Path(a.out)/"winning_ads_report.html")
if __name__=="__main__":main()
