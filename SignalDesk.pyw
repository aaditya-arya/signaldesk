"""Windows desktop controls. Opening this window never starts the engine."""
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import tkinter as tk
from tkinter import messagebox
from urllib.request import urlopen
import webbrowser

ROOT=Path(__file__).resolve().parent


def run_control(name):
    """Wait for the controller, not for inherited stdout pipes in its children."""
    command=['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'tools'/f'{name}-SignalDesk.ps1')]
    if name=='Start':command+=['-OpenDashboard']
    folder=ROOT/'runtime/logs';folder.mkdir(parents=True,exist_ok=True)
    logfile=folder/f'control-{name.lower()}-{time.time_ns()}.log'
    # PIPE + communicate() can wait for EOF from a detached descendant even
    # after PowerShell has exited. A file does not have that EOF dependency.
    with logfile.open('w',encoding='utf-8') as stream:
        process=subprocess.Popen(command,cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:code=process.wait(timeout=180)
        except subprocess.TimeoutExpired:
            process.kill();process.wait(timeout=10)
            try:
                with urlopen('http://127.0.0.1:3000/api/system/status',timeout=3) as response:value=json.load(response)
                running=bool(value.get('running'))
            except Exception:running=False
            state='The backend is responding; do not click Start again.' if running else 'The backend is not responding.'
            return 1,f'The {name.lower()} controller exceeded 180 seconds. {state}\nReview {logfile}. Background services were not assumed to be stopped.'
    return code,logfile.read_text(encoding='utf-8',errors='replace').strip()


def main():
    app=tk.Tk();app.title('SignalDesk Control');app.geometry('530x400');app.minsize(480,390)
    app.configure(bg='#edf2f4');events=queue.Queue();busy=False
    frame=tk.Frame(app,bg='#edf2f4',padx=30,pady=25);frame.pack(fill='both',expand=True)
    tk.Label(frame,text='SignalDesk.',font=('Segoe UI',26,'bold'),fg='#23435d',bg='#edf2f4').pack(anchor='w')
    tk.Label(frame,text='Your local financial intelligence workspace',font=('Segoe UI',11),fg='#61758a',bg='#edf2f4').pack(anchor='w',pady=(3,20))
    status=tk.Label(frame,text='Checking system status…',font=('Segoe UI',13,'bold'),fg='#526b82',bg='#edf2f4');status.pack(anchor='w')
    detail=tk.Label(frame,text='Opening this control window does not start SignalDesk.',font=('Segoe UI',10),fg='#61758a',bg='#edf2f4',wraplength=460,justify='left');detail.pack(anchor='w',pady=(8,22))
    buttons=tk.Frame(frame,bg='#edf2f4');buttons.pack(fill='x')

    def action(name):
        nonlocal busy
        if busy:return
        busy=True;status.configure(text='Starting system…' if name=='Start' else 'Stopping system…',fg='#8c681e')
        for button in (start,stop):button.configure(state='disabled')
        def work():
            try:
                code,text=run_control(name)
                events.put(('action',code,text))
            except Exception as exc:events.put(('action',1,str(exc)))
        threading.Thread(target=work,daemon=True).start()

    def check():
        def work():
            try:
                with urlopen('http://127.0.0.1:3000/api/system/status',timeout=1.5) as response:value=json.load(response)
                events.put(('status',bool(value.get('running')),None))
            except Exception:events.put(('status',False,None))
        threading.Thread(target=work,daemon=True).start();app.after(4000,check)

    start=tk.Button(buttons,text='▶  Start system',command=lambda:action('Start'),bg='#245d75',fg='white',font=('Segoe UI',11,'bold'),relief='flat',padx=18,pady=12,cursor='hand2');start.pack(side='left',fill='x',expand=True,padx=(0,7))
    stop=tk.Button(buttons,text='■  Stop system',command=lambda:action('Stop'),bg='#dce5ed',fg='#34526b',font=('Segoe UI',11,'bold'),relief='flat',padx=18,pady=12,cursor='hand2');stop.pack(side='left',fill='x',expand=True,padx=(7,0))
    tk.Button(frame,text='Open dashboard  ↗',command=lambda:webbrowser.open('http://127.0.0.1:3000/#commodities'),bg='#edf2f4',fg='#315d9c',font=('Segoe UI',11),relief='flat',cursor='hand2').pack(anchor='w',pady=(18,0))
    tk.Button(frame,text='View logs',command=lambda:os.startfile(str(ROOT/'runtime/logs')),bg='#edf2f4',fg='#61758a',font=('Segoe UI',10),relief='flat',cursor='hand2').pack(anchor='w')
    tk.Label(frame,text='Closing this window leaves background services as they are.\nUse Stop system to end collection, research and delivery.',font=('Segoe UI',9),fg='#61758a',bg='#edf2f4',justify='left').pack(anchor='w',pady=(12,0))

    def receive():
        nonlocal busy
        try:
            while True:
                kind,code,text=events.get_nowait()
                if kind=='action':
                    busy=False
                    for button in (start,stop):button.configure(state='normal')
                    if code:status.configure(text='Action needs attention',fg='#a44361');messagebox.showerror('SignalDesk',text[-5000:],parent=app)
                    else:detail.configure(text='Action completed. Saved research and queues are retained. Informational alert levels follow your existing settings.')
                elif not busy:
                    status.configure(text='●  System running' if code else '○  System stopped / backend unavailable',fg='#277d65' if code else '#61758a')
        except queue.Empty:pass
        app.after(150,receive)
    check();receive();app.mainloop()


if __name__=='__main__':main()
