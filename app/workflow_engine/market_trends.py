"""Import Google Trends Explore 'Interest over time' CSV exports."""
import csv
from datetime import datetime, timezone
import hashlib
import html
import io
import json
import math
import re
from urllib.parse import urlencode

COLORS = ("#2563eb", "#dc2626", "#059669", "#9333ea", "#d97706")

def parse_date(s):
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc).date().isoformat()
        except ValueError:
            pass
    raise ValueError("Unsupported date: " + s[:30])

def parse_csv(content, label, region, period, source_url=""):
    if len(content) > 500000:
        raise ValueError("CSV is too large.")
    rows = list(csv.reader(io.StringIO(content.lstrip("\ufeff"))))
    header_index = next((i for i, row in enumerate(rows)
                         if row and row[0].strip().casefold() in ("date", "week", "day", "month", "year", "time")), None)
    if header_index is None:
        raise ValueError("Expected an Interest over time CSV with a Day, Week, Month or Date column.")
    header = [x.strip() for x in rows[header_index]]
    cols = [(i, h) for i, h in enumerate(header[1:], 1)
            if h and h.casefold().replace("_", "").replace(" ", "") not in ("ispartial", "partial")]
    if not 1 <= len(cols) <= 5:
        raise ValueError("Expected one to five search-term columns.")
    partial = next((i for i,h in enumerate(header) if h.casefold().replace("_","").replace(" ","") in ("ispartial","partial")), None)
    series = [{"name": name, "points": []} for _, name in cols]
    skipped = 0
    for row in rows[header_index+1:]:
        if not row or not any(x.strip() for x in row):
            continue
        if len(row) < len(header):
            raise ValueError("A CSV row has missing columns.")
        if partial is not None and row[partial].strip().casefold() in ("true", "1", "yes"):
            skipped += 1
            continue
        date = parse_date(row[0])
        for series_item, (i, _) in zip(series, cols):
            v = row[i].strip().replace("*", "").strip()
            if v in ("", "<1", "< 1", "–", "-"):
                value = None
            else:
                try:
                    value = float(v)
                except ValueError:
                    raise ValueError("Invalid Trends value: " + v[:25])
                if not math.isfinite(value) or not 0 <= value <= 100:
                    raise ValueError("Trends values must be between 0 and 100.")
            series_item["points"].append([date, value])
        if len(series[0]["points"]) > 5000:
            raise ValueError("Too many data points.")
    if not series[0]["points"] or not any(v is not None for s in series for _,v in s["points"]):
        raise ValueError("No usable completed data points found.")
    for s in series:
        s["points"].sort(key=lambda p: p[0])
    label = label.strip() or ", ".join(s["name"] for s in series)
    region = region.strip() or "Unspecified"
    period = period.strip() or "Unspecified"
    if source_url:
        from urllib.parse import urlsplit
        p = urlsplit(source_url)
        if p.scheme != "https" or p.hostname not in ("trends.google.com", "www.google.com"):
            raise ValueError("Use an HTTPS Google Trends URL.")
    else:
        source_url = "https://trends.google.com/trends/explore?" + urlencode(
            {"q": ",".join(s["name"].split(": (")[0] for s in series), "geo": region if re.fullmatch(r"[A-Z]{2}", region) else ""})
    ident = hashlib.sha256(json.dumps([label, region, period, series], ensure_ascii=False).encode()).hexdigest()
    return dict(source="google_trends", id=ident, url=source_url, title=label,
                text=label, evidence_status="user_imported_google_trends_csv",
                region=region, period=period, series=series, skipped_partial=skipped,
                retrieved_at=datetime.now(timezone.utc).isoformat())

def chart(record):
    esc = lambda x: html.escape(str(x), quote=True)
    series = record["series"]
    dates = sorted({d for s in series for d,v in s["points"]})
    if not dates:
        return ""
    ordinal = {d: datetime.fromisoformat(d).toordinal() for d in dates}
    first, last = ordinal[dates[0]], ordinal[dates[-1]]
    x = lambda d: 50 + 660 * (ordinal[d]-first) / max(1,last-first)
    y = lambda v: 215 - 180*v/100
    parts = ['<svg viewBox="0 0 750 260" role="img" aria-label="Google Trends relative interest over time" style="width:100%;height:auto;background:white">']
    for v in (0,25,50,75,100):
        yy = y(v)
        parts.append(f'<line x1="50" x2="710" y1="{yy}" y2="{yy}" stroke="#dce3eb"/><text x="42" y="{yy+4}" text-anchor="end" font-size="12" fill="#475569">{v}</text>')
    for i in sorted({0,(len(dates)-1)//2,len(dates)-1}):
        d=dates[i]
        parts.append(f'<text x="{x(d)}" y="240" text-anchor="middle" font-size="11" fill="#475569">{esc(d)}</text>')
    for j,s in enumerate(series):
        color=COLORS[j % len(COLORS)]
        segment=[]
        def draw():
            if len(segment)>1:
                pts=" ".join(f"{a:.2f},{b:.2f}" for a,b in segment)
                parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.5"/>')
            elif segment:
                a,b=segment[0]
                parts.append(f'<circle cx="{a}" cy="{b}" r="3" fill="{color}"/>')
        for d,v in s["points"]:
            if v is None:
                draw(); segment=[]
            else:
                segment.append((x(d),y(v)))
                parts.append(f'<circle cx="{x(d):.2f}" cy="{y(v):.2f}" r="3" fill="{color}"><title>{esc(s["name"])} · {esc(d)} · {v:g}</title></circle>')
        draw()
    parts.append("</svg>")
    legend = " · ".join(f'<span style="color:{COLORS[i % len(COLORS)]}">● {esc(s["name"])}</span>' for i,s in enumerate(series))
    return "".join(parts) + f'<p>{legend}</p><p>Region {esc(record["region"])} · Period {esc(record["period"])} · Data source <a href="https://trends.google.com/" rel="noreferrer">Google Trends</a>. Relative interest (0–100), not search counts. Missing and partial values are omitted.</p>'
