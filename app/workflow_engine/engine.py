"""Local Web2Sheet evidence processor. Python 3.10+, standard library only."""
import argparse
import hashlib
import json
import re
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "data" / "research.sqlite"
SOURCES = {"Meta Ad Library": "meta_ad_library", "Google Ads Transparency Center": "google_ads_transparency"}
MISSING = {"", "not disclosed in captured evidence", "n/a (displayed)", "n/a", "unknown", "not disclosed"}
METRIC_FIELDS = {"spend":"Ad spend (as displayed)", "reach":"Reach (as displayed)", "potential_reach":"Potential reach (as displayed)", "impressions":"Impressions (as displayed)", "eu_reach":"EU reach (as displayed)", "eu_impressions":"EU impressions (as displayed)"}
CURRENCY = {"₹":"INR","€":"EUR","£":"GBP","¥":None,"$":None,"RS":"INR","RS.":"INR"}
NUM = r"(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3}|\d+)(?:\.\d+)?(?:\s*[kmb])?"
CURRENCIES = r"INR|USD|EUR|GBP|CAD|AUD|PHP|JPY|BRL|Rs\.?|[₹€£$¥]"
def val(x):
    if x is None: return None
    s = str(x).strip()
    return None if s.casefold() in MISSING else s
def canonical(obj): return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False)
def now(): return datetime.now(timezone.utc).isoformat()
def timestamp(s):
    try:
        d=datetime.fromisoformat(str(s).replace("Z","+00:00"))
        if d.tzinfo is None: raise ValueError()
        return d.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError): raise ValueError("Captured at must contain a valid timestamp with timezone.")
def parsed_date(raw):
    if not val(raw): return None
    s=str(raw).strip()
    for fmt in ("%Y-%m-%d","%d %B %Y","%d %b %Y","%B %d, %Y","%b %d, %Y","%B %d %Y","%b %d %Y"):
        try: return datetime.strptime(s, fmt).date()
        except ValueError: pass
    # Some source labels append a time; only accept a recognizable complete English date prefix.
    m=re.match(r"^(\d{1,2} [A-Za-z]+ \d{4}|[A-Za-z]+ \d{1,2}, \d{4}|\d{4}-\d{2}-\d{2})\b",s)
    return parsed_date(m[0]) if m and m[0]!=s else None
def number(s):
    s=s.replace(",","").replace(" ","").lower()
    scale={"k":1000,"m":1000000,"b":1000000000}
    return float(s[:-1])*scale[s[-1]] if s[-1:] in scale else float(s)
def metric(raw):
    """No midpoint or extrapolation. Unknown notation stays raw with null values."""
    s=val(raw); result={"raw":raw, "kind":"unavailable","minimum":None,"maximum":None,"exact":None}
    if s is None:
        if str(raw).strip().lower() in {"n/a (displayed)","n/a"}: result["kind"]="displayed_na"
        return result
    clean=re.sub(CURRENCIES,"",s,flags=re.I).strip()
    clean=re.sub(r"\s+(?:people|accounts|impressions|views|times)$","",clean,flags=re.I)
    if re.fullmatch(NUM,clean,re.I):
        n=number(clean); result.update(kind="exact", minimum=n, maximum=n, exact=n)
    elif m:=re.fullmatch(rf"({NUM})\s*(?:-|–|—|to)\s*({NUM})",clean,re.I):
        a,b=number(m[1]),number(m[2])
        if a<=b: result.update(kind="range",minimum=a,maximum=b)
        else: result["kind"]="unparsed"
    elif m:=re.fullmatch(rf"(?:<|≤|under|less than|up to)\s*({NUM})",clean,re.I):
        result.update(kind="upper_bound",maximum=number(m[1]))
    elif m:=re.fullmatch(rf"(?:>|≥|over|more than|at least)\s*({NUM})|({NUM})\s*\+",clean,re.I):
        result.update(kind="lower_bound",minimum=number(m[1] or m[2]))
    else: result["kind"]="unparsed"
    return result
def normalize(row):
    if not isinstance(row,dict): raise ValueError("Each row must be an object.")
    source=SOURCES.get(row.get("Source"))
    if not source: raise ValueError("Only Meta and Google ad rows are accepted.")
    ident=str(row.get("Library ID") if source=="meta_ad_library" else row.get("Creative ID") or row.get("Ad ID"))
    url=str(row.get("Ad URL","")); u=urlsplit(url)
    if u.scheme!="https" or u.username or u.password: raise ValueError("Invalid ad URL.")
    if source=="meta_ad_library":
        if not re.fullmatch(r"\d{5,}",ident) or u.hostname not in {"facebook.com","www.facebook.com","m.facebook.com"} or u.path.rstrip("/")!="/ads/library" or parse_qs(u.query).get("id")!=[ident]:
            raise ValueError("Meta Library ID and ad URL must agree.")
    elif not re.fullmatch(r"CR\d+",ident) or u.hostname!="adstransparency.google.com" or not re.fullmatch(r"/advertiser/AR\d+/creative/"+ident+r"/?",u.path):
        raise ValueError("Google creative ID and ad URL must agree.")
    captured=timestamp(row.get("Captured at"))
    status=str(row.get("Status","")).lower()
    if status not in {"active","inactive"}: status="unknown"
    status_at=timestamp(row.get("Status observed at")) if status!="unknown" and val(row.get("Status observed at")) else None
    started=parsed_date(val(row.get("Start date (as displayed)")) or row.get("First shown (as displayed)"))
    ended=parsed_date(row.get("End date (as displayed)"))
    obs=date.fromisoformat((status_at or captured)[:10])
    age=(obs-started).days if started and obs>=started else None
    if status=="inactive" and ended and started and started<=ended<=obs: duration=(ended-started).days
    else: duration=None
    values={k:metric(row.get(v)) for k,v in METRIC_FIELDS.items()}
    for k,v in values.items():
        at=val(row.get({"spend":"Ad spend observed at","reach":"Reach observed at","potential_reach":"Potential reach observed at","impressions":"Impressions observed at"}.get(k,"")))
        v["observed_at"]=timestamp(at) if at else None
    rawcurrency=val(row.get("Ad spend currency (as displayed)"))
    token=rawcurrency.upper() if rawcurrency else ""
    currency=token if token in {"INR","USD","EUR","GBP","CAD","AUD","PHP","JPY","BRL"} else CURRENCY.get(token)
    if not currency:
        hit=re.search(CURRENCIES,str(row.get(METRIC_FIELDS["spend"],"")),re.I)
        if hit:
            token=hit[0].upper(); currency=CURRENCY.get(token,token) if token not in {"$","¥"} else None
    # Strictly separate observed time from time the ad ran; no continuous-running assumption.
    calculated={"ad_age_days_at_observation":age,"known_start_to_end_days":duration,"cpm":None,"average_daily_spend":None,"frequency":None,"cost_per_1000_reached":None,"ratio_basis":"Unavailable: comparable reporting period and scope not confirmed."}
    # Only an explicit, reviewed annotation may attest the same reporting period/scope.
    pstart=parsed_date(row.get("Metric reporting period start")); pend=parsed_date(row.get("Metric reporting period end"))
    scope=val(row.get("Metric scope"))
    if row.get("Metrics comparable")=="Yes" and scope and pstart and pend and pstart<=pend<=date.fromisoformat(captured[:10]):
        n=(pend-pstart).days+1
        # Values must all be from this capture, not older merged fields.
        def exact(k):
            v=values[k]
            return v["exact"] if v["observed_at"]==captured else None
        spend,reach,imps=exact("spend"),exact("reach"),exact("impressions")
        calculated["ratio_basis"]="User-confirmed same reporting period and scope; source values not independently verified."
        if spend is not None and currency:
            calculated["average_daily_spend"]=round(spend/n,4)
            if imps: calculated["cpm"]=round(spend/imps*1000,4)
            if reach: calculated["cost_per_1000_reached"]=round(spend/reach*1000,4)
        if imps is not None and reach: calculated["frequency"]=round(imps/reach,4)
    source_url=str(row.get("Source URL") or url)
    query=parse_qs(urlsplit(source_url).query)
    return {"source":source,"id":ident,"url":url,"advertiser":val(row.get("Advertiser")),"text":val(row.get("Ad text")),
            "title":val(row.get("Headline")),"description":val(row.get("Description")),"cta":val(row.get("CTA")),
            "country":query.get("country",[None])[0],"query":query.get("q",[None])[0],
            "status":status,"status_observed_at":status_at,"observed_date":captured[:10],"retrieved_at":captured,
            "start_date":started.isoformat() if started else None,"end_date":ended.isoformat() if ended else None,
            "platforms":val(row.get("Platforms (as displayed)")),"multiple_versions":val(row.get("Multiple versions")),
            "currency":currency,"metrics":values,"calculated":calculated,
            "evidence_status":"web2sheet_displayed_unverified","source_url":source_url,"original_evidence":row}
def connect(db):
    db=Path(db);db.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(db,timeout=15)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS observations (source TEXT NOT NULL,id TEXT NOT NULL,captured_at TEXT NOT NULL,evidence_hash TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(source,id,evidence_hash));
    CREATE INDEX IF NOT EXISTS observation_date ON observations(source,id,captured_at);
    CREATE TABLE IF NOT EXISTS records (source TEXT,id TEXT,payload TEXT,PRIMARY KEY(source,id));
    """)
    return c
def ingest(db,rows):
    if not isinstance(rows,list) or not 1<=len(rows)<=100: raise ValueError("Provide 1–100 ad rows per batch.")
    records=[normalize(row) for row in rows]
    inserted=0
    with connect(db) as c:
        for r in records:
            digest=hashlib.sha256(canonical(r["original_evidence"]).encode()).hexdigest()
            cur=c.execute("INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?)",(r["source"],r["id"],r["retrieved_at"],digest,canonical(r)))
            inserted+=cur.rowcount
            latest=c.execute("SELECT payload FROM observations WHERE source=? AND id=? ORDER BY captured_at DESC,evidence_hash DESC LIMIT 1",(r["source"],r["id"])).fetchone()[0]
            existing=c.execute("SELECT payload FROM records WHERE source=? AND id=?",(r["source"],r["id"])).fetchone()
            if existing and not str(json.loads(existing[0]).get("evidence_status","")).startswith("web2sheet_"):
                # Keep independently acquired evidence in records intact; live observations remain available.
                continue
            c.execute("INSERT OR REPLACE INTO records VALUES(?,?,?)",(r["source"],r["id"],latest))
        total=c.execute("SELECT count(*) FROM (SELECT DISTINCT source,id FROM observations)").fetchone()[0]
        count=c.execute("SELECT count(*) FROM observations").fetchone()[0]
    return {"accepted":len(records),"new_observations":inserted,"unique_ads":total,"observations":count}
def history(db,source=None,ident=None):
    with connect(db) as c:
        q="SELECT payload FROM observations"; args=[]
        if source and ident: q+=" WHERE source=? AND id=?";args=[source,ident]
        return [json.loads(r[0]) for r in c.execute(q+" ORDER BY captured_at DESC,evidence_hash DESC",args)]
def latest(db):
    seen={}
    for record in history(db): seen.setdefault((record["source"],record["id"]),record)
    return list(seen.values())
def summary(db):
    from collections import Counter
    rows=latest(db)
    return {"unique_ads":len(rows),"observations":len(history(db)),"last_observed_status_counts":dict(Counter(r["status"] for r in rows)),
            "platform_counts":dict(Counter(p.strip() for r in rows for p in (r["platforms"] or "").split("|") if p.strip())),
            "note":"Latest observed status is not verified current status; ads missing from a scan are not inferred inactive."}
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--db",default=str(DEFAULT_DB));ap.add_argument("action",choices=["import","summary","export","history"]);ap.add_argument("file",nargs="?");a=ap.parse_args()
    if a.action=="import":
        rows=json.loads(Path(a.file).read_text(encoding="utf-8-sig"));result=[ingest(a.db,rows[i:i+100]) for i in range(0,len(rows),100)]
    elif a.action=="summary":result=summary(a.db)
    else:result=latest(a.db) if a.action=="export" else history(a.db)
    output=json.dumps(result,ensure_ascii=False,indent=2)
    if a.action in {"export","history"} and a.file:Path(a.file).write_text(output,encoding="utf-8")
    else:print(output)
