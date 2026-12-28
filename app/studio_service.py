"""Single loopback application process, no manual bridge/server commands."""
import argparse,logging,sys,traceback
from pathlib import Path

def run():
    p=argparse.ArgumentParser()
    p.add_argument('--db',required=True);p.add_argument('--state',required=True)
    p.add_argument('--web-port',type=int,default=8787);p.add_argument('--bridge-port',type=int,default=8765)
    a=p.parse_args()
    import uvicorn
    from api import create_app
    from desktop_runtime import DesktopRuntime
    from jobs import key_file
    db=Path(a.db).resolve();state=Path(a.state).resolve()
    if not db.is_file():raise SystemExit('Selected research.sqlite is missing. Run setup again; no new database was substituted.')
    from workflow_engine import winning_ads
    # Validate the schema before creating any tables or starting a receiver.
    import sqlite3,contextlib
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='observations'").fetchone():
            raise ValueError('Selected database is not the existing Web2Sheet evidence database.')
    key=key_file(state);runtime=DesktopRuntime(db,key,a.bridge_port,a.web_port)
    app=create_app(db,state,api_key=key,desktop=runtime)
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=a.web_port,access_log=False,log_level='warning'))
    runtime.stop_callback=lambda:setattr(server,'should_exit',True)
    server.run()

if __name__=='__main__':
    try:run()
    except BaseException:
        traceback.print_exc();sys.exit(1)
