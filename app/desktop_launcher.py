"""Windows shortcut entry point. Starts one local service and opens its dashboard."""
import argparse, json, os, socket, subprocess, sys, time, urllib.request, urllib.error, webbrowser
from pathlib import Path
ROOT=Path(__file__).resolve().parent
CONFIG=ROOT.parent/'studio_config.json'
BASE='http://127.0.0.1:8787'
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def http(path,key=None,body=None,timeout=3):
    h={'Accept':'application/json'}
    if key:h['X-API-Key']=key
    if body is not None:h['Content-Type']='application/json'
    req=urllib.request.Request(BASE+path,data=None if body is None else json.dumps(body).encode(),headers=h)
    with OPENER.open(req,timeout=timeout) as r:return json.load(r)
def health():
    try:return http('/health',timeout=1.5)
    except (OSError,ValueError):return None
def port_busy(port):
    with socket.socket() as s:s.settimeout(.4);return s.connect_ex(('127.0.0.1',port))==0
def message(text,error=False,confirm=False):
    try:
        import tkinter as tk
        from tkinter import messagebox
        root=tk.Tk();root.withdraw()
        try:
            if confirm:return messagebox.askyesno('Web2Sheet Studio',text,parent=root,default='no')
            (messagebox.showerror if error else messagebox.showinfo)('Web2Sheet Studio',text,parent=root)
        finally:root.destroy()
    except Exception:
        if confirm:return False
        print(text,file=sys.stderr)
def python_console():
    p=Path(sys.executable)
    if os.name=='nt' and p.name.lower()=='pythonw.exe' and p.with_name('python.exe').is_file():return p.with_name('python.exe')
    return p
def settings(cfg):
    db=Path(cfg['database']);state=Path(cfg['state'])
    if not db.is_file():raise RuntimeError('Your research database cannot be found. Run setup again and reuse or select your database.')
    return db,state
def key(state):return (state/'api_key.txt').read_text(encoding='utf-8').strip()
def ensure_started(db,state):
    h=health()
    if h:
        if not h.get('desktop'):raise RuntimeError('The old Web2Sheet backend is running. Close its command prompt and the old SQLite receiver once, then open Studio again.')
    else:
        if port_busy(8787) or port_busy(8765):
            # If two shortcuts launched at once, allow the first instance a short time to initialize.
            for _ in range(12):
                time.sleep(.5);h=health()
                if h:break
            if not h:raise RuntimeError('Port 8787 or 8765 is busy. Close the old SQLite/backend command prompt. Studio will not stop an unrelated program.')
            if not h.get('desktop'):raise RuntimeError('The old backend is running; close it before opening Studio.')
        if not h:
            logs=ROOT.parent/'logs';logs.mkdir(exist_ok=True)
            logfile=logs/'studio.log'
            # Keep one previous log; no user capture content or credentials are put on command lines.
            if logfile.exists() and logfile.stat().st_size>2*1024*1024:
                logfile.replace(logs/'studio.previous.log')
            with logfile.open('ab') as out:
                opts={'creationflags':subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
                proc=subprocess.Popen([str(python_console()),str(ROOT/'studio_service.py'),'--db',str(db),'--state',str(state)],cwd=str(ROOT),stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,**opts)
                for _ in range(80):
                    time.sleep(.35);h=health()
                    if h and h.get('desktop') and h.get('database_ready') and h.get('extension_receiver'):break
                    if proc.poll() is not None:break
            if not (h and h.get('desktop') and h.get('extension_receiver')):
                raise RuntimeError('Studio could not start. Close old Web2Sheet windows and reopen the shortcut. Diagnostic log: '+str(logfile))
    if not h.get('database_ready') or not h.get('extension_receiver'):raise RuntimeError('Studio is running but the evidence database or receiver is unavailable.')
    # Verify the existing service is using exactly the selected evidence file.
    try:s=http('/desktop/settings',key(state))
    except Exception as e:raise RuntimeError('A different Studio instance may already be running. Stop it using its own shortcut before switching databases.') from e
    if Path(s['database_path']).resolve()!=db.resolve():raise RuntimeError('A different research database is open. Stop Studio first.')
def open_dashboard(state,app_window=False):
    t=http('/desktop/ticket',key(state),{})
    url=BASE+'/#launch='+t['ticket']
    # The launch credential is short-lived, single-use, and removed from the URL by JS.
    if app_window and os.name=='nt':
        for base in (os.environ.get('ProgramFiles(x86)'),os.environ.get('ProgramFiles'),os.environ.get('LOCALAPPDATA')):
            if base:
                edge=Path(base)/'Microsoft'/'Edge'/'Application'/'msedge.exe'
                if edge.is_file():
                    subprocess.Popen([str(edge),'--app='+url],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    return
    if not webbrowser.open(url):raise RuntimeError('Could not open the browser. Reopen the desktop shortcut.')
def main():
    p=argparse.ArgumentParser();p.add_argument('--background',action='store_true');p.add_argument('--stop',action='store_true');p.add_argument('--app-window',action='store_true');a=p.parse_args()
    cfg=json.loads(CONFIG.read_text(encoding='utf-8'));db,state=settings(cfg)
    if a.stop:
        h=health()
        if not h or not h.get('desktop'):message('Studio is not running.');return
        if message('Stop Studio? Pending research may be interrupted. Your evidence and completed reports remain saved.',confirm=True):
            http('/desktop/shutdown',key(state),{});message('Studio is shutting down. Reopen the desktop shortcut when you need it.')
        return
    ensure_started(db,state)
    if not a.background:open_dashboard(state,a.app_window)
if __name__=='__main__':
    try:main()
    except Exception as e:message(str(e),error=True);sys.exit(1)
