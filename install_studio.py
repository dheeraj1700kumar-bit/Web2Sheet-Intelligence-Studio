"""Per-user Windows installation: preserve existing evidence and reports in place."""
import contextlib,json,os,shutil,sqlite3,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path
from datetime import datetime

HERE=Path(__file__).resolve().parent
def validate_db(db):
    if not db.is_file():raise ValueError('Choose the actual research.sqlite file.')
    with contextlib.closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='observations'").fetchone():
            raise ValueError('That file does not contain Web2Sheet observations.')
    return db.resolve()
def create_or_reuse_local_database(target):
    """Create a new SQLite database only when none exists, never delete evidence."""
    db=target/'data'/'research.sqlite'
    if db.exists():return validate_db(db)
    sys.path.insert(0,str(HERE/'app'))
    try:
        from workflow_engine import engine
        with contextlib.closing(engine.connect(db)) as c:
            c.execute('SELECT count(*) FROM observations')
    finally:sys.path.pop(0)
    return validate_db(db)

def python_ok(p):
    try:
        result=subprocess.run([str(p),'-c','import fastapi, uvicorn, pydantic, PIL, imageio_ffmpeg; assert int(fastapi.__version__.split(".")[1])>=115 and int(pydantic.__version__.split(".")[0])==2'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30)
        return result.returncode==0
    except (OSError,subprocess.TimeoutExpired):return False
def shortcut(path,target,args,cwd,icon):
    path.parent.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,W2S_LINK=str(path),W2S_TARGET=str(target),W2S_ARGS=args,W2S_CWD=str(cwd),W2S_ICON=str(icon))
    code="$w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut($env:W2S_LINK); $s.TargetPath=$env:W2S_TARGET; $s.Arguments=$env:W2S_ARGS; $s.WorkingDirectory=$env:W2S_CWD; if(Test-Path -LiteralPath $env:W2S_ICON){$s.IconLocation=$env:W2S_ICON}; $s.Save()"
    subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],env=env,check=True)
def special_folder(name):
    code=f"(New-Object -ComObject WScript.Shell).SpecialFolders.Item('{name}')"
    return Path(subprocess.check_output(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],text=True).strip())
def main():
    if os.name!='nt':raise SystemExit('This installer targets Windows. The local service also supports development on Python.')
    if sys.version_info<(3,10):raise SystemExit('Python 3.10 or newer is required. The existing Web2Sheet backend already used Python.')
    import tkinter as tk
    from tkinter import messagebox,filedialog
    root=tk.Tk();root.withdraw()
    try:
        from socket import socket
        target=Path(os.environ['LOCALAPPDATA'])/'Web2Sheet Studio';target.mkdir(parents=True,exist_ok=True)
        old_config=target/'studio_config.json'
        old=json.loads(old_config.read_text(encoding='utf-8')) if old_config.is_file() else {}
        def busy(port):
            with socket() as sock:
                sock.settimeout(.3);return sock.connect_ex(('127.0.0.1',port))==0
        if busy(8787) or busy(8765):
            try:
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                key=(Path(old['state'])/'api_key.txt').read_text(encoding='utf-8').strip()
                def http(url,post=False):
                    req=urllib.request.Request('http://127.0.0.1:8787'+url,data=b'{}' if post else None,headers={'X-API-Key':key,'Content-Type':'application/json'})
                    with opener.open(req,timeout=3) as r:return json.load(r)
                health=http('/health');settings=http('/desktop/settings')
                if not health.get('desktop') or Path(settings['database_path']).resolve()!=Path(old['database']).resolve():raise ValueError('Not current Studio')
                if not messagebox.askyesno('Update existing Studio','Studio is running. Stop it briefly and install the Decision Studio update? A running research job may be interrupted. Saved data and pairing remain intact.',parent=root,default='yes'):raise SystemExit(1)
                http('/desktop/shutdown',True)
                for _ in range(60):
                    if not busy(8787) and not busy(8765):break
                    time.sleep(.5)
            except Exception:
                raise RuntimeError('Close the OLD SQLite/backend windows or stop Studio using its Start menu shortcut, then try again. No unrelated process was stopped.')
            if busy(8787) or busy(8765):raise RuntimeError('Studio is still stopping. Wait a moment, then run setup again.')
        initial=Path.home()/'Downloads'
        fresh=not bool(old)
        if old.get('database') and Path(old['database']).is_file():
            # Preserve this user's previous DB and reports by default.
            if messagebox.askyesno('Keep your existing research?','Reuse your existing research, workspaces, pairing and report history?\n\n'+old['database'],parent=root,default='yes'):
                path=old['database']
            else:
                path=filedialog.askopenfilename(parent=root,title='Choose another existing research.sqlite',initialdir=str(Path(old['database']).parent),filetypes=[('SQLite database','*.sqlite')])
                if not path:raise SystemExit(1)
            db=validate_db(Path(path))
        elif old:
            # Missing old config path: never silently redirect existing data.
            if not messagebox.askyesno('Existing database missing','The previously configured database is unavailable. Locate your existing database? Cancel to avoid changing your setup.',parent=root,default='yes'):raise SystemExit(1)
            path=filedialog.askopenfilename(parent=root,title='Choose your existing research.sqlite',initialdir=str(initial),filetypes=[('SQLite database','*.sqlite')])
            if not path:raise SystemExit(1)
            db=validate_db(Path(path))
        elif messagebox.askyesno('Welcome to Web2Sheet','Do you already have a Web2Sheet research.sqlite database you want to import?\n\nChoose No for a fresh installation with your own empty database.',parent=root,default='no'):
            path=filedialog.askopenfilename(parent=root,title='Choose existing research.sqlite',initialdir=str(initial),filetypes=[('SQLite database','*.sqlite')])
            if not path:raise SystemExit(1)
            db=validate_db(Path(path))
        else:
            db=create_or_reuse_local_database(target)
        state=Path(old['state']) if old.get('database')==str(db) and old.get('state') else db.parent/'backend'
        if old and not (state/'backend_jobs.sqlite').exists():
            if messagebox.askyesno('Previous backend reports','Did you use a custom backend state folder? Choose Yes to locate your previous backend_jobs.sqlite, or No to use the standard data folder.',parent=root,default='no'):
                selected=filedialog.askdirectory(parent=root,title='Locate previous backend state')
                if not selected:raise SystemExit(1)
                state=Path(selected).resolve()
                if not (state/'backend_jobs.sqlite').is_file():raise ValueError('That folder does not contain the previous backend_jobs.sqlite.')
        # Copy app code into a per-user program directory, not into the evidence directory.
        stage=Path(tempfile.mkdtemp(prefix='.studio-install-',dir=target))
        backup=None
        try:
            shutil.copytree(HERE/'app',stage/'app',ignore=shutil.ignore_patterns('__pycache__','*.pyc','.venv'))
            shutil.copytree(HERE/'extractor_extension',stage/'extractor_extension',ignore=shutil.ignore_patterns('__pycache__','*.pyc','tests'))
            # Reuse installed Python dependencies when available, otherwise make one isolated venv.
            python=Path(sys.executable)
            if not python_ok(python):
                venv=target/'.venv';python=venv/'Scripts'/'python.exe'
                if not python.is_file():
                    print('Creating the local Python environment (one time)...',flush=True)
                    subprocess.run([sys.executable,'-m','venv',str(venv)],check=True)
                if not python_ok(python):
                    print('Installing free backend dependencies. Internet is needed for this one-time setup.',flush=True)
                    subprocess.run([str(python),'-m','pip','install','-r',str(stage/'app'/'requirements.txt')],check=True)
                if not python_ok(python):raise RuntimeError('Python dependencies could not be installed.')
            # Swap only program code; preserve prior install for rollback.
            if (target/'app').exists():
                backup=target/('app_backup_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));(target/'app').rename(backup)
            try:(stage/'app').rename(target/'app')
            except BaseException:
                if backup:backup.rename(target/'app')
                raise
            # Copy the bundled extractor to a stable location. Existing external
            # unpacked copies are untouched; updating this location preserves ID.
            ext=target/'extractor_extension'
            ext_backup=None
            if ext.exists():
                ext_backup=target/('extractor_backup_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
                ext.rename(ext_backup)
            try:(stage/'extractor_extension').rename(ext)
            except BaseException:
                if ext_backup:ext_backup.rename(ext)
                if backup:
                    shutil.rmtree(target/'app')
                    backup.rename(target/'app')
                raise
            cfg={'database':str(db),'state':str(state.resolve())}
            tmp=target/'studio_config.tmp';tmp.write_text(json.dumps(cfg,indent=2),encoding='utf-8');tmp.replace(old_config)
            pyw=python.with_name('pythonw.exe');pyw=pyw if pyw.is_file() else python
            launcher=target/'app'/'desktop_launcher.py';icon=target/'app'/'studio.ico'
            arguments='"'+str(launcher)+'"'
            desktop=special_folder('Desktop');programs=special_folder('Programs')/'Web2Sheet Studio';startup=special_folder('Startup')
            shortcut(desktop/'Web2Sheet Intelligence Studio.lnk',pyw,arguments+' --app-window',target,icon)
            shortcut(programs/'Web2Sheet Intelligence Studio.lnk',pyw,arguments+' --app-window',target,icon)
            shortcut(programs/'Open Studio in an app window.lnk',pyw,arguments+' --app-window',target,icon)
            shortcut(programs/'Stop Web2Sheet Studio.lnk',pyw,arguments+' --stop',target,icon)
            if messagebox.askyesno('Start at Windows sign-in?','Automatically start the LOCAL receiver and research backend when you sign in to Windows? This avoids starting SQLite or a command prompt by hand. You can still stop it from the Start menu.',parent=root,default='yes' if (startup/'Web2Sheet Studio background.lnk').exists() else 'no'):
                shortcut(startup/'Web2Sheet Studio background.lnk',pyw,arguments+' --background',target,icon)
            else:(startup/'Web2Sheet Studio background.lnk').unlink(missing_ok=True)
            setup=target/'app'/'ai_setup.py'
            shortcut(programs/'AI Provider Setup.lnk',pyw,'"'+str(setup)+'"',target,icon)
            shortcut(programs/'Install Web2Sheet Extractor.lnk',pyw,'"'+str(target/'app'/'extension_setup.py')+'"',target,icon)
            messagebox.showinfo('Installation complete','Web2Sheet Intelligence Studio and its extractor are installed. Existing evidence and keys, if any, are preserved. For a new browser connection choose Install Web2Sheet Extractor in the Start menu.',parent=root)
            subprocess.Popen([str(pyw),str(launcher),'--app-window'],cwd=str(target))
            if fresh:
                subprocess.Popen([str(pyw),str(target/'app'/'extension_setup.py')],cwd=str(target))
        finally:shutil.rmtree(stage,ignore_errors=True)
    except Exception as exc:
        messagebox.showerror('Studio setup stopped',str(exc),parent=root)
        sys.exit(1)
    finally:root.destroy()
if __name__=='__main__':main()
