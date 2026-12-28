"""Run the backend on localhost only. Opens the local test console."""
import argparse
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn
from api import create_app
from jobs import key_file

ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--db',default=str(ROOT.parent/'data'/'research.sqlite'))
    p.add_argument('--state')
    p.add_argument('--port',type=int,default=8787)
    p.add_argument('--open-browser',action='store_true')
    a=p.parse_args()
    if not 1024<=a.port<=65535:raise SystemExit('Choose a port from 1024 to 65535.')
    db=Path(a.db).resolve();state=Path(a.state).resolve() if a.state else db.parent/'backend'
    key=key_file(state)
    app=create_app(db,state,api_key=key)
    print('\nWEB2SHEET LOCAL BACKEND',flush=True)
    print(f'Console: http://127.0.0.1:{a.port}/',flush=True)
    print('Database: '+str(db),flush=True)
    print('Backend API key (paste into console; keep private):\n'+key,flush=True)
    print('Leave this window running. Ctrl+C stops the backend.\n',flush=True)
    if a.open_browser:
        def open_when_ready():
            for _ in range(50):
                try:
                    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    with opener.open(f'http://127.0.0.1:{a.port}/health',timeout=1) as r:
                        if r.status==200:
                            webbrowser.open(f'http://127.0.0.1:{a.port}/');return
                except OSError:time.sleep(.2)
        threading.Thread(target=open_when_ready,daemon=True).start()
    uvicorn.run(app,host='127.0.0.1',port=a.port,workers=1,access_log=False)

if __name__=='__main__':main()
