"""Windows configuration utility. All credentials remain on the user's device."""
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
import webbrowser
import io

from workflow_engine.ai_gateway import (
    Gateway, GatewayError, MODELS, defaults, settings, save_settings, configured,
)

def main():
    root = tk.Tk()
    root.title('Web2Sheet | AI Provider Setup')
    root.geometry('760x820')
    root.minsize(560, 600)
    root.configure(background='#f5f2ed')
    s=ttk.Style(root)
    s.configure('Title.TLabel',font=('Segoe UI',20,'bold'))
    s.configure('TLabel',font=('Segoe UI',10))
    s.configure('TCheckbutton',font=('Segoe UI',10))
    frame=ttk.Frame(root,padding=20)
    frame.pack(fill='both',expand=True)
    try:
        cfg=settings()
    except GatewayError:
        cfg=defaults()
        messagebox.showwarning('Settings','Existing provider settings cannot be opened. Enter fresh keys to replace them.')
    ttk.Label(frame,text='AI Provider Setup',style='Title.TLabel').pack(anchor='w')
    ttk.Label(frame,text='Connect cloud models without downloading model weights. Keys are encrypted for this Windows account. No automatic paid model routing.',wraplength=590).pack(anchor='w',pady=(5,14))
    keys={}
    for provider,field,url in [('OpenRouter','openrouter_key','https://openrouter.ai/keys'),('Google AI Studio','google_key','https://aistudio.google.com/apikey')]:
        line=ttk.Frame(frame);line.pack(fill='x')
        ttk.Label(line,text=provider+' API key').pack(side='left')
        ttk.Button(line,text='Get API key',command=lambda u=url:webbrowser.open(u)).pack(side='right')
        var=tk.StringVar(value=cfg.get(field,''));keys[field]=var
        ent=ttk.Entry(frame,textvariable=var,show='•');ent.pack(fill='x',pady=(2,10))
    vars={}
    for name,label in [
        ('google_unbilled','I confirm this Google API project is Free Tier with billing disabled.'),
        ('public_text','Allow opt-in cloud research on reviewed public, non-personal text.'),
        ('allow_free_router','Allow OpenRouter to select any available free text model for approved public text.'),
        ('public_media','Allow separately approved cloud image/frame analysis (Google only).'),
        ('local_fallback','Keep local Gemma available for explicitly local tasks (may be slow).'),
    ]:
        var=tk.BooleanVar(value=cfg.get(name,False));vars[name]=var
        ttk.Checkbutton(frame,text=label,variable=var).pack(anchor='w',pady=3)
    ttk.Label(frame,wraplength=590,text='Free cloud inputs may be used to improve providers’ services. Never submit personal, sensitive or confidential information, faces, voices or material you have no permission to transmit. Google’s project billing status cannot be verified by this app.').pack(anchor='w',pady=(8,10))
    # Keep a small intentional test menu; older fixed routes remain internal
    # fallbacks but are not individually promoted after prior availability errors.
    test_options={'OpenRouter Free Router — text':('free_router','text'),
                  'Gemini Flash-Lite — vision (optional)':('flash','vision'),
                  'Gemini Flash-Lite — text (optional)':('flash','text')}
    selector=tk.StringVar(value=next(iter(test_options)))
    ttk.Label(frame,text='Choose a single connection test (Free Router recommended):').pack(anchor='w')
    choice=ttk.Combobox(frame,values=list(test_options),textvariable=selector,state='readonly')
    choice.pack(fill='x',pady=(1,8))
    buttons=ttk.Frame(frame);buttons.pack(fill='x')
    output=tk.Text(frame,height=11,wrap='word',font=('Consolas',10),state='disabled',background='#ffffff',relief='solid',borderwidth=1)
    output.pack(fill='both',expand=True,pady=(12,0))
    def show(msg):
        output.configure(state='normal');output.insert('end',msg+'\n');output.see('end');output.configure(state='disabled')
    def snapshot():
        return {**{k:v.get().strip() for k,v in keys.items()},**{k:v.get() for k,v in vars.items()}}
    def save():
        try:
            save_settings(snapshot())
            show('Saved: encrypted settings. No request made.')
            return True
        except GatewayError as e:
            messagebox.showerror('Setup not saved',str(e))
            return False
        except OSError:
            messagebox.showerror('Setup not saved','Cannot write local settings. Check the Windows user folder.')
            return False
    def run_tests():
        if not save():return
        c=snapshot()
        chosen=test_options[selector.get()]
        tests=[chosen]
        tasks=[]
        for alias,kind in tests:
            provider,model,_=MODELS[alias]
            if alias=='free_router' and not c.get('allow_free_router'):
                show('Enable the separate OpenRouter free-model selection permission to test the router.');continue
            if not configured(c,provider):
                show(model+' '+kind+': not configured');continue
            if not c['public_media' if kind=='vision' else 'public_text']:
                show(model+' '+kind+': permission not enabled');continue
            tasks.append((alias,kind))
        if not tasks:
            show('No selected test is configured. Check key and permission settings.')
            return
        if not messagebox.askyesno('Run synthetic cloud test(s)',
                f'Send {len(tasks)} approved synthetic test(s) to configured free providers? Only a test prompt or blue rectangle is sent. Each attempted model consumes quota. No ads or customer information are sent.'):
            return
        test_btn.configure(state='disabled');save_btn.configure(state='disabled');choice.configure(state='disabled')
        def work():
            def post(msg):root.after(0,show,msg)
            try:
                gateway=Gateway()
                for alias,kind in tasks:
                    provider,model,_=MODELS[alias]
                    post('Testing '+model+' '+kind+' ...')
                    try:
                        if kind=='text':
                            result=gateway.complete('strategy','Follow the requested output exactly.',
                                'Synthetic connectivity test. Reply with the single word READY.',
                                override_model=alias,public_approved=True,cache=False,max_tokens=1024,
                                validate=lambda t:'READY' in t.upper())
                        else:
                            from PIL import Image
                            im=Image.new('RGB',(80,80),'blue');stream=io.BytesIO();im.save(stream,format='PNG')
                            result=gateway.complete('vision','Describe only visible color.',
                                'What is the dominant color? Reply with the color name.',
                                image=stream.getvalue(),override_model=alias,public_approved=True,
                                cache=False,max_tokens=1024,validate=lambda t:'blue' in t.lower())
                        post(f'{model} {kind}: PASS — actual model: {result.model} ({result.elapsed_ms/1000:.1f}s)')
                    except GatewayError as exc:post(model+' '+kind+': '+str(exc))
                post('Local usage (rolling 24 hours): '+str(gateway.usage()))
                post('PASS means connectivity, not proof of strategy quality. Model choice can be benchmarked with separately approved research.')
            except Exception:
                post('Setup test could not complete. Check local Python and connectivity.')
            finally:
                root.after(0,lambda:(test_btn.configure(state='normal'),save_btn.configure(state='normal'),choice.configure(state='readonly')))
        threading.Thread(target=work,daemon=True).start()
    save_btn=ttk.Button(buttons,text='Save settings',command=save);save_btn.pack(side='left')
    test_btn=ttk.Button(buttons,text='Save & test selection',command=run_tests);test_btn.pack(side='left',padx=8)
    ttk.Button(buttons,text='Close',command=root.destroy).pack(side='right')
    show('Ready. Existing keys stay encrypted. Test Free Router for text. Optional Google vision requires working access. Review decisions directly in a product report.')
    root.mainloop()
if __name__=='__main__':main()
