from i18n import t, configure, choose
import re, subprocess, threading, sys, os, shutil, collections, builtins, time, atexit
here=os.path.dirname(os.path.abspath(__file__))
lines=collections.deque(maxlen=10)
lock=threading.RLock()
pct=0; task=t('Preparando'); active=False; last=0

def terminal():
    if not sys.stdout.isatty(): return False
    if os.name=='nt':
        import ctypes
        k=ctypes.windll.kernel32; h=k.GetStdHandle(-11); mode=ctypes.c_ulong()
        return bool(k.GetConsoleMode(h,ctypes.byref(mode)) and k.SetConsoleMode(h,mode.value|4))
    return True

ansi=terminal()
alt=False
COL={'rojo':'91','verde':'92','amarillo':'93','azul':'94','magenta':'95','cian':'96','gris':'90','negrita':'1'}

def color(text,name):
    return f'\x1b[{COL[name]}m{text}\x1b[0m' if ansi else text

def short(x):
    # En pantalla solo se ven nombres de archivo; el log guarda las rutas completas.
    x=re.sub(re.escape(here)+r'[\\/](?:[^\\/\s]+[\\/])*','',x)
    return x.replace(here,'.')

def paint(x,width):
    x=short(x)[:width]; low=x.lower()
    if 'error' in low or 'illegal' in low or 'failed' in low: return color(x,'rojo')
    if 'invalid' in low or 'warn' in low: return color(x,'amarillo')
    if x.startswith('>'): return color(x,'gris')
    if ' ok' in low or 'success' in low or 'written' in low or 'comprobado' in low: return color(x,'verde')
    if x.startswith('[*]'): return color(x,'azul')
    return x

def leave():
    global alt
    if alt:
        alt=False
        sys.stdout.write('\x1b[?1049l'); sys.stdout.flush()
atexit.register(leave)

def draw(force=False):
    with lock: _draw(force)

def _draw(force):
    global last,alt
    if not ansi: return
    now=time.monotonic()
    if not force and now-last<0.08: return
    if not alt:
        alt=True; sys.stdout.write('\x1b[?1049h')   # pantalla aparte: sin historial
    last=now; width=max(20,shutil.get_terminal_size((80,25)).columns-1)
    bar=color('#'*(pct//5),'verde')+color('-'*(20-pct//5),'gris')
    rows=[color('PS3 HEN TOOLKIT V17','magenta'),'',f'[{bar}] '+color(f'{pct:3d}%','amarillo'),
          color(short(task)[:width],'cian'),'',color(t('SALIDA EN DIRECTO'),'negrita'),*[paint(x,width) for x in lines]]
    sys.stdout.write('\x1b[H\x1b[2J'+'\n'.join(rows)+'\n'); sys.stdout.flush()

def output(*args,sep=' ',end='\n',flush=True,**kwargs):
    if not active or not ansi: return builtins.print(*args,sep=sep,end=end,flush=flush,**kwargs)
    with lock:
        for line in sep.join(map(str,args)).splitlines():
            if line.strip(): lines.append(line)
        draw()

def progress(done,total,label):
    global pct,task,active
    active=True; pct=max(0,min(100,int(100*done/max(1,total)))); task=label
    if ansi: draw()
    else: builtins.print(f'[{pct:3d}%] {task}',flush=True)

def finish(failed=False):
    # Sale de la pantalla de progreso. Solo si hubo un fallo se conservan las ultimas lineas.
    global active
    leave()
    if active and ansi:   # borra el menu anterior: solo queda el resultado
        sys.stdout.write('\x1b[H\x1b[2J\x1b[3J'); sys.stdout.flush()
    if active and failed and ansi:
        builtins.print(color(t('Se detuvo al {pct}%: {task}',pct=pct,task=short(task)),'amarillo'))
        for x in lines: builtins.print(paint(x,200))
    active=False; lines.clear()

def clear():
    if ansi: sys.stdout.write('\x1b[H\x1b[2J\x1b[3J'); sys.stdout.flush()
    lines.clear()

def run(args,cwd,log,timeout=600):
    args=list(map(str,args)); line='> '+subprocess.list2cmdline(args)
    output(line); log.write(line+'\n'); log.flush()
    with subprocess.Popen(args,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as p:
        expired=[]
        def stop():
            expired.append(True); p.kill()
        timer=threading.Timer(timeout,stop); timer.start()
        try:
            captured=[]
            for raw in iter(p.stdout.readline,b''):
                msg=raw.decode(errors='replace'); captured.append(msg); output(msg,end=''); log.write(msg); log.flush()
            rc=p.wait()
        finally: timer.cancel()
        if expired: raise RuntimeError(t('Tiempo agotado: ')+args[0])
        if rc: raise RuntimeError(t('ERROR')+f' {rc}: {args[0]}')
        return ''.join(captured)
