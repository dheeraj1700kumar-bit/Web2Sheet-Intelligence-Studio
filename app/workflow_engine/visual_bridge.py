"""Bind a permitted local image or video frame to a saved ad and persist the review."""
import hashlib
import json
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import visual_analysis as vision

VIDEO = {'.mp4', '.mov', '.mkv', '.webm', '.avi'}
NOTICE = ("User-linked local media, not automatically authenticated against the ad. "
          "Model observations are unverified. A frame is not the full video; no audio or performance inspected.")

def review(db, query, country, ads, ad_id, path, seconds=0, analyse=None, cloud_authorized=False):
    matches = [ad for ad in ads if str(ad['id']) == str(ad_id) and ad.get('ad_url')]
    if len(matches) != 1:
        raise ValueError("Choose an unambiguous ID from the saved ads for this product/country.")
    ad = matches[0]
    p = Path(path)
    if p.suffix.lower() in VIDEO:
        with tempfile.TemporaryDirectory() as d:
            data = vision.extract_frame(p, float(seconds), Path(d)/'frame.jpg')
        kind = 'video_frame'
    else:
        data = vision.image_bytes(p)
        kind = 'image'
    digest = hashlib.sha256(data).hexdigest()
    # Hash the actual submitted image/frame. No path, bytes or media copy is persisted.
    key = hashlib.sha256(json.dumps([query.casefold(), country, ad['source'], ad['id'],
                                     digest, kind, seconds if kind=='video_frame' else None,
                                     'cloud-v1' if cloud_authorized else vision.MODEL, vision.PROMPT], sort_keys=True).encode()).hexdigest()
    with sqlite3.connect(db, timeout=15) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS workflow_visual_reviews (
          review_key TEXT PRIMARY KEY, query_key TEXT NOT NULL, region TEXT NOT NULL,
          source TEXT NOT NULL, ad_id TEXT NOT NULL, reviewed_at TEXT NOT NULL, payload TEXT NOT NULL)""")
        prior = c.execute("SELECT payload FROM workflow_visual_reviews WHERE review_key=?", (key,)).fetchone()
    if prior:
        return json.loads(prior[0]), True
    model=vision.MODEL
    if cloud_authorized and analyse is None:
        from ai_gateway import vision_mode
        mode=vision_mode(True)
        if mode=='cloud':
            output=vision.cloud_analyse(data);result=output.text;truncated=False;model=output.model
        else:
            result,truncated=vision.analyse(data)
    else:
        result, truncated = (analyse or vision.analyse)(data)
    if not isinstance(result, str) or not result.strip():
        raise ValueError("Empty visual analysis response.")
    stamp = datetime.now(timezone.utc).isoformat()
    obj = {'source':ad['source'], 'id':ad['id'], 'query':query, 'country':country,
           'ad_url':ad['ad_url'], 'advertiser':ad['advertiser'], 'model':model,
           'reviewed_at':stamp, 'image_sha256':digest, 'input_type':kind,
           'requested_frame_seconds':seconds if kind=='video_frame' else None,
           'analysis':result[:10000], 'output_truncated':bool(truncated),
           'media_association':'user_declared', 'limitations':NOTICE}
    with sqlite3.connect(db, timeout=15) as c:
        c.execute("INSERT OR IGNORE INTO workflow_visual_reviews VALUES (?,?,?,?,?,?,?)",
                  (key, query.casefold(), country, ad['source'], ad['id'], stamp, json.dumps(obj, ensure_ascii=False)))
    return obj, False

def saved_reviews(db, query, country, ads):
    keys = {(ad['source'],str(ad['id'])) for ad in ads}
    with sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro', uri=True, timeout=15) as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_visual_reviews'").fetchone():
            return []
        rows = c.execute("SELECT payload FROM workflow_visual_reviews WHERE query_key=? AND region=? ORDER BY reviewed_at DESC",
                         (query.casefold(), country))
        selected = [json.loads(item[0]) for item in rows]
    return [r for r in selected if (r['source'], str(r['id'])) in keys]
