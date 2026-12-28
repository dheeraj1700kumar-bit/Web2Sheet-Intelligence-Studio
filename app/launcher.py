"""Windows-friendly setup, using existing packages or an isolated virtual environment."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent
def main():
    if sys.version_info<(3,10):raise SystemExit('Install Python 3.10 or later.')
    db=ROOT.parent/'data'/'research.sqlite'
    if not db.is_file():
        print('Could not find the existing SQLite database beside the backend folder.')
        path=input('Drag your research.sqlite file here and press Enter: ').strip().strip('"')
        if not path or not Path(path).is_file():raise SystemExit('Database not found. Start Web2Sheet SQLite Engine first, then try again.')
        db=Path(path).resolve()
    # Reuse installed compatible dependencies if present; otherwise install into .venv once.
    try:
        import fastapi,pydantic,uvicorn
        if int(fastapi.__version__.split('.')[0])>=1 or int(pydantic.__version__.split('.')[0])!=2 or int(fastapi.__version__.split('.')[1])<115:
            raise ImportError('Incompatible dependencies')
        python=Path(sys.executable)
    except (ImportError,ValueError,AttributeError):
        env=ROOT/'.venv'
        python=env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
        if not python.is_file():
            print('Creating an isolated Python environment for the backend...',flush=True)
            subprocess.run([sys.executable,'-m','venv',str(env)],check=True)
        ready=subprocess.run([str(python),'-c','import fastapi,uvicorn,pydantic'],capture_output=True).returncode==0
        if not ready:
            print('Installing free Python backend dependencies. Internet connection required once.',flush=True)
            subprocess.run([str(python),'-m','pip','install','-r',str(ROOT/'requirements.txt')],check=True)
    subprocess.run([str(python),str(ROOT/'serve.py'),'--db',str(db),'--open-browser'],check=True)
if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('Backend stopped.')
    except (OSError,subprocess.CalledProcessError) as exc:print('Unable to start backend:',exc);sys.exit(1)
