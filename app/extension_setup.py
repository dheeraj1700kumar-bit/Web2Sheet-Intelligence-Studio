"""First-run extractor installation guidance. Never silently changes browser settings."""
import os
import subprocess
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox

ROOT=Path(__file__).resolve().parent.parent
EXT=ROOT/'extractor_extension'

def browser_extensions():
    for exe,rel,url in [('chrome','Google/Chrome/Application/chrome.exe','chrome://extensions'),('edge','Microsoft/Edge/Application/msedge.exe','edge://extensions')]:
        for base in (os.environ.get('ProgramFiles'),os.environ.get('ProgramFiles(x86)'),os.environ.get('LOCALAPPDATA')):
            if base:
                browser=Path(base)/rel
                if browser.is_file():
                    subprocess.Popen([str(browser),url],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    return
    messagebox.showinfo('Open Extensions','Open Chrome and type chrome://extensions in the address bar.')

def main():
    root=tk.Tk();root.title('Web2Sheet — Install Extractor');root.geometry('740x460');root.minsize(620,410)
    try:root.iconbitmap(str(ROOT/'app'/'studio.ico'))
    except tk.TclError:pass
    root.configure(bg='#f3f0e9')
    frame=ttk.Frame(root,padding=22);frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='Connect the Web2Sheet extractor',font=('Segoe UI',19,'bold')).pack(anchor='w')
    ttk.Label(frame,text='The included Chrome extension is already copied to a stable folder. Chrome must be configured manually for this early-access unpacked build.',wraplength=660).pack(anchor='w',pady=(8,12))
    if not (EXT/'manifest.json').is_file():
        ttk.Label(frame,text='Extension folder is missing. Run Web2Sheet setup again.').pack(anchor='w');root.mainloop();return
    for msg in ('1. Open Chrome extensions and enable Developer mode. If an old Web2Sheet is working, you may keep it.','2. Select Load unpacked. Paste the extractor folder path below and select the folder.','3. In Studio, choose Extension connection → Reveal pairing code. Paste it in the extension’s Local database panel, then Connect SQLite.'):
        ttk.Label(frame,text=msg,wraplength=660).pack(anchor='w',pady=5)
    path=tk.StringVar(value=str(EXT))
    ttk.Entry(frame,textvariable=path,state='readonly').pack(fill='x',pady=12)
    def copy():
        root.clipboard_clear();root.clipboard_append(str(EXT));status.set('Extractor folder path copied.')
    buttons=ttk.Frame(frame);buttons.pack(fill='x')
    ttk.Button(buttons,text='Copy folder path',command=copy).pack(side='left')
    ttk.Button(buttons,text='Open extension folder',command=lambda:os.startfile(str(EXT))).pack(side='left',padx=8)
    ttk.Button(buttons,text='Open browser extensions',command=browser_extensions).pack(side='left')
    status=tk.StringVar(value='No Chrome account or API token is required for local capture.')
    ttk.Label(frame,textvariable=status,wraplength=660).pack(anchor='w',pady=8)
    ttk.Label(frame,text='Use only one extractor copy at a time; do not remove an existing extension until you have backed up saved captures.',wraplength=660).pack(anchor='w')
    root.mainloop()
if __name__=='__main__':main()
