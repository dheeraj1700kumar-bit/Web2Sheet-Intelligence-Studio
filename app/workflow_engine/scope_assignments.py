"""Explicit product/country associations for captures without a complete source scope."""
import contextlib
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

COUNTRY=re.compile(r'^[A-Za-z]{2}$')
def valid_query(v):return isinstance(v,str) and 0<len(v)<=200 and v==v.strip() and not any(ord(c)<32 for c in v)
def valid_country(v):return isinstance(v,str) and bool(COUNTRY.fullmatch(v))
def scope(q,c):
    return (q.casefold(),c.upper()) if valid_query(q) and valid_country(c) else None
def compatible(q,c,aq,ac):
    return not scope(q,c) and (not q or (valid_query(q) and q.casefold()==aq.casefold())) and (not c or (valid_country(c) and c.upper()==ac.upper()))
def initialize(db):
    with contextlib.closing(sqlite3.connect(db,timeout=15)) as conn,conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS studio_scope_assignments (
          source TEXT NOT NULL, ad_id TEXT NOT NULL, query TEXT NOT NULL,
          country TEXT NOT NULL, assigned_at TEXT NOT NULL,
          PRIMARY KEY(source,ad_id))""")
def load(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_scope_assignments'").fetchone():return {}
    return {(s,i):(q,c,t) for s,i,q,c,t in conn.execute("SELECT source,ad_id,query,country,assigned_at FROM studio_scope_assignments")}
def apply(row,assignments):
    q,c=row.get('query'),row.get('country');a=assignments.get((row.get('source'),str(row.get('id'))))
    if a and compatible(q,c,a[0],a[1]):
        return dict(row,query=a[0],country=a[1],scope_basis='User-assigned product/country for an incomplete source scope.',scope_assigned_at=a[2])
    return row
def assign(db,query,country,keys):
    if not scope(query,country):raise ValueError('Enter a plain product name and two-letter country code.')
    if not 1<=len(keys)<=100:raise ValueError('Choose between 1 and 100 unassigned ads.')
    initialize(db)
    import json
    with contextlib.closing(sqlite3.connect(Path(db),timeout=15)) as conn,conn:
        conn.execute('BEGIN IMMEDIATE')
        assignments=load(conn);rows=[]
        for source,ident in keys:
            data=[json.loads(r[0]) for r in conn.execute("SELECT payload FROM observations WHERE source=? AND id=?",(source,ident))]
            if not data or not any(compatible(x.get('query'),x.get('country'),query,country) for x in data):raise ValueError('Selected capture does not have an incomplete scope compatible with this product/country.')
            if (source,ident) in assignments:
                old=assignments[(source,ident)]
                if scope(old[0],old[1])!=scope(query,country):raise ValueError('This capture already has a different explicit assignment.')
                continue
            rows.append((source,ident,query,country.upper(),datetime.now(timezone.utc).isoformat()))
        conn.executemany('INSERT INTO studio_scope_assignments VALUES (?,?,?,?,?)',rows)
    return len(rows)
