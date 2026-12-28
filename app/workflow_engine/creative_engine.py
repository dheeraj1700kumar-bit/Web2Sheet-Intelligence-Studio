"""Evidence-based creative review. No network, no automatic downloading, no invented claims."""
import argparse, collections, csv, html, json, re
from pathlib import Path
import creative_ranking as rank

HERE=Path(__file__).resolve().parent
RULES={
 "Problem or pain point":["problem","tired of","struggle","irritation","irritating","rash","leak","leaks","leakage","stress","worries","discomfort","sticky"],
 "Comfort or benefit":["comfortable","comfort","soft","softness","cotton","absorbent","protection","confidence","secure","breathable","convenient"],
 "Material or product feature":["cotton","organic","plant-based","reusable","disposable","honeycomb","adjustable","waterproof","fragrance","fragrances"],
 "Offer or pricing":["offer","discount","sale","deal","code","buy any","buy 3","₹","rs.","% off","free shipping"],
 "Social proof claim":["customers","customer","reviews","review","testimonial","women love","trust","community","certified"],
 "Convenience or retail":["delivered","delivery","doorstep","blinkit","minutes","on the go","travel","portable"],
 "Demonstration cue":["watch","see how","demonstration","before and after","how to","try it"],
 "Urgency cue":["limited time","today only","hurry","last chance","don't miss out","now only"],
 "Lifestyle / aspiration":["confidence","travel","everyday","life","journey","freedom","on the go","peace of mind"],
}
CLAIM_TERMS=["certified","dermatologically","clinically","100%","zero irritation","rash-free","never leaks","customers","women love","trust","toxic-free","guarantee","guaranteed"]
ACTIONS={"Problem or pain point":"Test a clearly stated customer problem paired with an honest explanation of the product benefit.",
"Comfort or benefit":"Test a benefit-led opening, using a demonstrable product feature as support.",
"Material or product feature":"Show the genuine material or feature in a close-up; substantiate any material claims.",
"Offer or pricing":"Test a clear, real offer and transparent price; do not imply a discount that is unavailable.",
"Social proof claim":"Use authentic, consented reviews or independently verified evidence rather than invented endorsements.",
"Convenience or retail":"Show a realistic use case and only claim delivery or availability that can be fulfilled.",
"Demonstration cue":"Test a short, original product demonstration with clearly explained conditions.",
"Urgency cue":"Use urgency only when a real deadline or stock limit exists.",
"Lifestyle / aspiration":"Test an original lifestyle scene tied to a specific, observable product benefit."}
def text(v):return str(v).strip() if rank.present(v) else ""
def get_copy(row):
    raw=row.get("original_evidence") or {}; lines=str(raw.get("Raw visible evidence") or "").splitlines()
    sponsored=next((i for i,l in enumerate(lines) if l.strip().lower()=="sponsored"),None)
    # Use only displayed post-Sponsored evidence, removing obvious interface elements.
    out=[]
    if sponsored is not None:
        for v in lines[sponsored+1:]:
            l=" ".join(v.replace("\u200b","").split())
            if not l or l.lower() in {"track","see more","see less","see ad details","see summary details","open drop-down","sponsored"}:continue
            if re.fullmatch(r"\d+:\d+\s*/\s*\d+:\d+",l) or re.fullmatch(r"[\w.-]+\.(?:com|in|org|net)",l,re.I):break
            if text(row.get("cta")) and l.casefold()==text(row.get("cta")).casefold():break
            out.append(l)
        if out:return "\n".join(out)[:8000],"Rendered lines after Sponsored (copy candidate)"
    fallback=re.sub(r"^\s*track\s+","",text(row.get("text")),flags=re.I)
    fallback=re.split(r"\b\d+:\d+\s*/\s*\d+:\d+\b",fallback,maxsplit=1)[0].strip()
    return fallback[:8000],"Captured ad text candidate"
def evidence_snippet(body,word):
    p=re.search(re.escape(word),body,re.I)
    if not p:return ""
    return body[max(0,p.start()-35):min(len(body),p.end()+55)].strip()
def hook(body):
    line=next((x.strip() for x in body.splitlines() if x.strip()),"")
    if not line:return None
    # first displayed sentence or first line, not the video's timed opening hook
    return re.split(r"(?<=[.!?])\s+",line,maxsplit=1)[0][:240]
def analyze_copy(row):
    body,basis=get_copy(row)
    found=[]
    for label,words in RULES.items():
        hits=rank.terms(body,words)
        if hits:found.append({"signal":label,"matched_terms":hits,"evidence_excerpt":evidence_snippet(body,hits[0])})
    prices=list(dict.fromkeys(re.findall(r"(?:₹\s*|\b(?:INR|Rs\.?)\s*)\d[\d,]*(?:\.\d{1,2})?|\b\d+(?:\.\d+)?\s*%\s*off\b",body,re.I)))[:10]
    claims=[{"matched_term":w,"evidence_excerpt":evidence_snippet(body,w)} for w in rank.terms(body,CLAIM_TERMS)]
    return {"copy_basis":basis,"copy_opening_candidate":hook(body),"copy_length_words":len(body.split()) if body else None,
        "cta":text(row.get("cta")) or None,"separate_headline":text(row.get("title")) or None,
        "separate_description":text(row.get("description")) or None,"signals":found,
        "visible_price_or_discount_candidates":prices,"claim_flags":claims,
        "claim_status":"Advertiser text; not independently verified.",
        "video_opening_hook":None,"visual_storytelling":None,"visuals_status":"Not inspected — local media review required."}
def analyze(rows,query=None,country=None,rules=None):
    ranking=rank.analyze(rows,query,country,rules)
    latest,_=rank.select_latest(rows,query,country);by_id={(r["source"],str(r["id"])):r for r in latest}
    result=[]
    for r in ranking["ads"]:
        row=by_id[(r["source"],r["id"])]
        result.append({**{k:r[k] for k in ("source","id","advertiser","query","country","ad_url","status","age_days","research_score","relevance","rank_in_relevance_group","creative_media","copy_group","same_normalized_copy_count_in_scope")},"creative":analyze_copy(row)})
    # Aggregate only ranked research candidates; count once per normalized advertiser-copy group per cohort.
    eligible=[r for r in result if r["research_score"] is not None]
    by_cohort={}
    for r in eligible:by_cohort.setdefault((r["query"],r["country"]),[]).append(r)
    insights=[]
    for (q,c),items in by_cohort.items():
        groups={}
        for r in items:
            key=r["copy_group"] or (r["source"],r["id"])
            groups.setdefault(key,set()).update(x["signal"] for x in r["creative"]["signals"])
        count=collections.Counter(s for g in groups.values() for s in g)
        insights.append({"query":q,"country":c,"eligible_ads":len(items),"distinct_normalized_copy_groups":len(groups),
            "angle_counts":[{"angle":a,"copy_groups":n,"test_hypothesis":ACTIONS[a]} for a,n in count.most_common()],
            "note":"Keyword signals across distinct observed copy groups, not market share or verified winning patterns. Groups may contain multiple creatives."})
    return {"unique_ads":len(result),"eligible_ads":len(eligible),"relevance_counts":ranking["relevance_counts"],"cohorts":insights,
            "visuals_reviewed":0,"method":"Text heuristics plus optional user-selected offline visual review. No videos or images fetched, no ad performance inferred.", "ads":result}
def write(report,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    (out/"creative_intelligence.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    cols=["advertiser","id","query","country","relevance","age_days","research_score","copy_opening_candidate","cta","signals","visible_price_or_discount_candidates","claim_flags","ad_url"]
    def export_cell(x):
        s=" | ".join(str(v) for v in x) if isinstance(x,list) else "" if x is None else str(x)
        return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s
    with (out/"creative_intelligence.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(cols)
        for r in report["ads"]:
            c=r["creative"];d={**r,**c,"signals":[s["signal"] for s in c["signals"]],"claim_flags":[s["matched_term"] for s in c["claim_flags"]]}
            w.writerow([export_cell(d.get(k)) for k in cols])
    template=(HERE/"creative_report_template.html").read_text(encoding="utf-8")
    data=json.dumps(report,ensure_ascii=True).replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    js=(HERE/"visual_review.js").read_text(encoding="utf-8")
    (out/"creative_report.html").write_text(template.replace("/*__VISUAL_JS__*/",js).replace("__REPORT_JSON__",data),encoding="utf-8")
def main():
    p=argparse.ArgumentParser();p.add_argument("--db",default=str(HERE/"data/research.sqlite"));p.add_argument("--json");p.add_argument("--query");p.add_argument("--country");p.add_argument("--rules");p.add_argument("--out",default=str(HERE/"data/creative_intelligence"));p.add_argument("--interactive",action="store_true");a=p.parse_args()
    if a.interactive:
        a.query=input("Product search used in Meta (blank for all): ").strip() or None;a.country=input("Country code e.g. IN (blank for all): ").strip() or None
    rows=json.loads(Path(a.json).read_text(encoding="utf-8-sig")) if a.json else rank.load_snapshot(a.db)
    rules=dict(rank.PRESETS)
    if a.rules:rules.update(json.loads(Path(a.rules).read_text(encoding="utf-8-sig")))
    result=analyze(rows,a.query,a.country,rules);write(result,a.out)
    print(f"Creative analysis: {result['unique_ads']} ads; {result['eligible_ads']} ranked research candidates. Actual media reviewed: 0.")
    print("Report:",Path(a.out)/"creative_report.html")
if __name__=="__main__":main()
