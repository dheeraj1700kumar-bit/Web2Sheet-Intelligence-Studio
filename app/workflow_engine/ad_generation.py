"""Generate original copy drafts and static creative concepts from prior research."""
import argparse, json, csv, re, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
# Local copy templates: original, generic, and deliberately non-claiming.
CONCEPTS=[
 {"key":"benefit","name":"Benefit-led","angle":"Comfort or benefit","topic":"Comfort / irritation","hook":"Make the everyday feel more considered.","headline":"Carefully chosen for everyday life.","question":"Looking for a better fit for your routine?","scene":"Show a calm everyday setting with the actual product packaging and a clear label.","test":"Test a benefit-led headline against a neutral product introduction.","color":"#163c50","accent":"#e9b98e"},
 {"key":"feature","name":"Feature transparency","angle":"Material or product feature","topic":"Material / transparency","hook":"Know what you choose.","headline":"The details make the difference.","question":"Good choices begin with clear information.","scene":"Use a close-up of your own pack, then reveal one documented specification.","test":"Test a verified product-detail explanation against a lifestyle-focused version.","color":"#234e46","accent":"#cde2b5"},
 {"key":"problem","name":"Problem awareness","angle":"Problem or pain point","topic":"Leak protection / fit","hook":"Find the right option for your routine.","headline":"Your routine. Your choice.","question":"Different days can call for different products.","scene":"Show a neutral selection moment, then explain an available size or feature without implying a guaranteed outcome.","test":"Test a question-led hook against a straightforward feature-led hook.","color":"#503a61","accent":"#e8bdc8"},
 {"key":"offer","name":"Clear offer","angle":"Offer or pricing","topic":"Affordability / value","hook":"See exactly what is included.","headline":"A clear choice starts here.","question":"Check the product details before you decide.","scene":"Show the actual pack contents and any confirmed price or offer, with conditions visible.","test":"Test a verified bundle or price presentation against a no-price creative.","color":"#233b64","accent":"#f0d27a"},
 {"key":"demo","name":"Product walkthrough","angle":"Demonstration cue","topic":"Ease of use","hook":"Take a closer look.","headline":"Meet the product, up close.","question":"Explore what the product includes and how it is intended to be used.","scene":"Film the actual packaging, instructions and product using an original tabletop composition.","test":"Test a close-up walkthrough against a static product image.","color":"#264b64","accent":"#bcdde2"}
]
def clean(x,n=200):return " ".join(str(x or "").split())[:n]
def read_optional(path):
    p=Path(path)
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.is_file() else None
def scope(q,r):
    q=clean(q,200);r=clean(r,20).upper()
    if not q or not re.fullmatch(r"[A-Z]{2}",r):raise ValueError("Provide product and two-letter country code.")
    return q,r
def research(q,r,creative,market):
    cohorts=[c for c in (creative or {}).get("cohorts",[]) if clean(c.get("query")).casefold()==q.casefold() and clean(c.get("country")).upper()==r]
    if not (market and clean(market.get("query")).casefold()==q.casefold() and clean(market.get("region")).upper()==r):market=None
    counts={a["angle"]:a["copy_groups"] for c in cohorts for a in c.get("angle_counts",[])}
    direct=[a for a in (creative or {}).get("ads",[]) if clean(a.get("query")).casefold()==q.casefold() and clean(a.get("country")).upper()==r and a.get("research_score") is not None]
    return {"ad_count":len(direct),"copy_groups":sum(c.get("distinct_normalized_copy_groups",0) for c in cohorts),"angles":counts,
        "discussion_count":(market or {}).get("customer_discussion_count",0),"customer_topics":(market or {}).get("customer_topic_counts",{}),
        "trend_exports":(market or {}).get("trends_exports",0),"creative_available":bool(cohorts),"market_available":market is not None,
        "links":{k:[e["url"] for e in v if str(e.get("url","")).startswith("https://")] for k,v in (market or {}).get("customer_topic_evidence",{}).items()},
        "evidence_ad_links":{label:[a["ad_url"] for a in direct if a.get("ad_url","").startswith("https://") and label in {x.get("signal") for x in a.get("creative",{}).get("signals",[])}][:3] for label in counts}}
def generate(q,r,brand,feature,offer,verified,creative=None,market=None):
    q,r=scope(q,r);brand=clean(brand,70);feature=clean(feature,180);offer=clean(offer,120)
    # Only explicitly confirmed user-supplied product facts are used in copy; never transfer competitor claims/prices.
    if not verified:feature="";offer=""
    ev=research(q,r,creative,market)
    label=f"{brand} · {q}" if brand else q
    generated=[]
    for c in CONCEPTS:
        n=ev["angles"].get(c["angle"],0);d=ev["customer_topics"].get(c["topic"],0)
        reason=f"{n} distinct observed copy groups with this angle; {d} selected customer discussions with this topic." if ev["creative_available"] or ev["market_available"] else "General creative hypothesis; aligned research unavailable."
        product_line=f"Explore {label}." if not brand else f"Explore {brand}'s {q}."
        body=c["question"]+" "+product_line
        if feature and c["key"] in {"benefit","feature","problem","demo"}:body+=" Product detail: "+feature.rstrip(".")+"."
        if offer and c["key"]=="offer":body+=" Current offer: "+offer.rstrip(".")+". Check the terms."
        if c["key"]=="offer" and not offer:body+=" See current pricing and pack details."
        body+=" View product information."
        headline=c["headline"]
        if c["key"]=="offer" and offer:headline="Explore the current offer."
        prompt=f"Create an ORIGINAL silent static advertising visual for {label}. {c['scene']} Use a distinct, uncluttered design, no competitor artwork, logos, packaging or copied slogans. If no user-owned photo is supplied, use a neutral background and leave the product area empty for the real product photograph. Do not render fictional product packaging, unsupported results, false pricing, endorsements or claims. Leave space for user-approved copy and a CTA."
        script=[{"time":"0–3 sec","visual":c["scene"],"overlay":c["hook"]},
                {"time":"3–7 sec","visual":"Show the actual product and packaging from a new camera angle.","overlay":feature or "Explore the product details"},
                {"time":"7–11 sec","visual":"Show an accurate specification or use case; avoid simulated outcomes and unverified benefits.","overlay":offer if c["key"]=="offer" and offer else "Know what is included"},
                {"time":"11–15 sec","visual":"Clean product end card with brand only if provided.","overlay":"View product"}]
        generated.append({"concept":c["name"],"key":c["key"],"research_angle":c["angle"],"customer_topic":c["topic"],"evidence_group_count":n,"discussion_count":d,
            "research_basis":reason,"source_urls":ev["evidence_ad_links"].get(c["angle"],[])+ev["links"].get(c["topic"],[]),
            "hook":c["hook"],"headline":headline,"primary_text":body,"cta":"View product","static_product_label":label,"verified_feature":feature or None,"verified_offer":offer if c["key"]=="offer" and offer else None,
            "visual_direction":c["scene"],"image_prompt":prompt,"silent_storyboard":script,"test_hypothesis":c["test"],"palette":[c["color"],c["accent"]]})
    # Evidence supported candidates come first, but angle groups and discussion counts are not comparable performance measures.
    generated.sort(key=lambda x:(-x["evidence_group_count"],-x["discussion_count"],x["key"]))
    return {"query":q,"country":r,"brand":brand or None,"user_confirmed_facts":bool(verified),"feature":feature or None,"offer":offer or None,
            "research":ev,"concepts":generated,"method":"Original rule-based concept drafts prioritized by observed copy-group count and then discussion count. Not a conversion forecast. Product-specific claims only from user-confirmed inputs; confirm before publishing. No image or video model called."}
def write(rep,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    (out/"ad_concepts.json").write_text(json.dumps(rep,ensure_ascii=False,indent=2),encoding="utf-8")
    fields=["concept","research_angle","customer_topic","evidence_group_count","discussion_count","hook","headline","primary_text","cta","visual_direction","test_hypothesis","image_prompt"]
    def csvcell(v):
        s=str(v or "");return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s
    with (out/"ad_concepts.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(fields);w.writerows([csvcell(c.get(k)) for k in fields] for c in rep["concepts"])
    (out/"creative_briefs.txt").write_text("\n\n".join(f"{c['concept']}\nHook: {c['hook']}\nHeadline: {c['headline']}\nPrimary text: {c['primary_text']}\nCTA: {c['cta']}\nVisual prompt: {c['image_prompt']}\nSilent video storyboard:\n"+"\n".join(f"{s['time']}: {s['visual']} | {s['overlay']}" for s in c["silent_storyboard"]) for c in rep["concepts"]),encoding="utf-8")
    data=json.dumps(rep,ensure_ascii=True).replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    template=(HERE/"ad_studio_template.html").read_text(encoding="utf-8")
    (out/"ad_studio.html").write_text(template.replace("__REPORT_JSON__",data).replace("/*__STUDIO_JS__*/",(HERE/"ad_studio.js").read_text(encoding="utf-8")),encoding="utf-8")
def main():
    p=argparse.ArgumentParser();p.add_argument("--query");p.add_argument("--country");p.add_argument("--brand",default="");p.add_argument("--feature",default="");p.add_argument("--offer",default="");p.add_argument("--verified",action="store_true");p.add_argument("--creative",default=str(HERE/"data/creative_intelligence/creative_intelligence.json"));p.add_argument("--market",default=str(HERE/"data/market_intelligence/market_intelligence.json"));p.add_argument("--out",default=str(HERE/"data/ad_generation"));p.add_argument("--interactive",action="store_true");a=p.parse_args()
    if a.interactive:
        a.query=input("Product search used in earlier reports: ").strip();a.country=input("Country code e.g. IN: ").strip()
        a.brand=input("Your brand name (optional, blank for generic concept): ").strip()
        a.feature=input("One verified product detail (optional): ").strip();a.offer=input("Actual price or offer with terms (optional): ").strip()
        if a.feature or a.offer:a.verified=input("Are these your own confirmed product facts? Type YES to include: ").strip().upper()=="YES"
    rep=generate(a.query,a.country,a.brand,a.feature,a.offer,a.verified,read_optional(a.creative),read_optional(a.market));write(rep,a.out)
    print(f"Created {len(rep['concepts'])} original concept drafts. Research candidates used: {rep['research']['ad_count']}.")
    print("Open:",Path(a.out)/"ad_studio.html")
if __name__=="__main__":
    try:main()
    except (ValueError,OSError,json.JSONDecodeError) as exc:print("Advertisement Generation:",exc);sys.exit(1)
