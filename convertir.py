from i18n import t, configure, choose
import io, os, concurrent.futures as cf
import argparse, builtins, time, sys, pathlib, tempfile, subprocess, struct, hashlib, re, traceback, shutil
from SL1_HEN_prueba import DebugPkg, original_elf, sign, FLAGS
from SL1_comprobar import mvid
from pkgbuild import build
P=pathlib.Path
ROOT=P(__file__).resolve().parent
TOOLS=ROOT/'tools'; TA=TOOLS/'TrueAncestor'; SCE=TA/'tool'/'scetool.exe'
from progress import run, progress, output as print, finish, clear, color

def metadata(raw):
    if raw[:4]!=b'\0PSF': raise ValueError(t('PARAM.SFO invalido'))
    keys, values, count=struct.unpack_from('<III',raw,8)
    result={}
    for i in range(count):
        k,fmt,n,cap,v=struct.unpack_from('<HHIII',raw,20+i*16)
        key=raw[keys+k:raw.index(b'\0',keys+k)].decode('ascii')
        if fmt==0x0204: result[key]=raw[values+v:values+v+n].rstrip(b'\0').decode('utf8')
    return result

def safe(s):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', s).strip(' .')[:100] or 'Unknown'

def extract(src, game, report=None):
    game.mkdir(parents=True,exist_ok=True)
    cid=src.open("rb").read(96)[48:96].rstrip(b"\0").decode("ascii")
    pkg=DebugPkg(src)
    try:
        for i,(name,(off,size)) in enumerate(pkg.entries.items(),1):
            if report: report(i,len(pkg.entries),name)
            else: progress(i-1,len(pkg.entries),t('Extrayendo ')+name)
            parts=name.split('/')
            if any(x in ('','..','.') or ':' in x or '\\' in x for x in parts): raise ValueError(t('Ruta PKG no segura: ')+name)
            dest=game.joinpath(*parts)
            if size==0: continue
            dest.parent.mkdir(parents=True,exist_ok=True); dest.write_bytes(pkg.get(name))
        print(t('PKG extraido:'),cid,flush=True)
    finally: pkg.close()

# El EBOOT de desarrollo sin firmar da 80010009 en consola.
FIRMAR_EBOOT=True
JOBS=max(1,min(8,os.cpu_count() or 1))
FTP=False

def convert(src):
    src=src.resolve()
    if not src.is_file(): raise ValueError(t('PKG no encontrado'))
    cid=src.open('rb').read(96)[48:96].rstrip(b'\0').decode('ascii')
    if not re.fullmatch(r'[A-Z0-9]{6}-[A-Z0-9]{9}_[0-9]{2}-[A-Z0-9]{16}',cid): raise ValueError(t('Content ID invalido'))
    exports=ROOT/'exports'; temp=ROOT/'temp'
    exports.mkdir(exist_ok=True); temp.mkdir(exist_ok=True)
    archive=DebugPkg(src)
    try:
        if archive.get('USRDIR/EBOOT.BIN')[8:10]!=b'\x80\0':
            raise ValueError(t('Este PKG no es el original de desarrollo (su EBOOT ya esta firmado o es comercial)'))
        meta=metadata(archive.get('PARAM.SFO'))
    finally: archive.close()
    folder=exports/safe(meta.get('TITLE',cid))/safe(meta.get('APP_VER',meta.get('VERSION','Unknown')))
    folder.mkdir(parents=True,exist_ok=True)
    out=folder/(src.stem+'_SIGNED.pkg'); logpath=folder/(src.stem+'_conversion.log')
    compatible=TOOLS/'make_npdata_compatible.exe'
    if not compatible.is_file():
        raise RuntimeError(t('Falta tools/make_npdata_compatible.exe'))
    with logpath.open('w',encoding='utf8') as log, tempfile.TemporaryDirectory(prefix='unityhen_', dir=temp) as tmp:
        scratch=P(tmp); game=scratch/'game'; game.mkdir(); work=scratch/'work'; work.mkdir(); packages=scratch/'packages'; packages.mkdir()
        progress(0,100,t('Extrayendo PKG'))
        extract(src,game,lambda i,n,name: progress((i-1)*20/n,100,t('Extrayendo ')+name))
        sdats=sorted(game.rglob('*.sdat')); modules=sorted(game.rglob('*.sprx'))
        progress(20,100,t('Recursos SDAT'))
        if not (game/'PARAM.SFO').is_file(): raise ValueError(t('Falta PARAM.SFO'))
        def do_sdat(f,work,log):
            raw=f.read_bytes(); flags,block,size=struct.unpack_from('>IIQ',raw,128)
            if raw[:4]!=b'NPD\0': raise ValueError(t('SDAT invalido: ')+str(f))
            if not flags&0x80000000: return
            plain=work/'plain'; candidate=work/'new.sdat'; check=work/'check'
            for x in (plain,candidate,check): x.unlink(missing_ok=True)
            if not flags&1 and flags&0x20 and block==16384:
                pos=256; data=bytearray()
                while len(data)<size:
                    pos+=32; n=min(block,size-len(data)); data.extend(raw[pos:pos+n]); pos+=n
                    if pos>len(raw): raise ValueError(t('SDAT truncado'))
                plain.write_bytes(data)
            else:
                run([compatible,'-d',f,plain,'0'],TOOLS,log)
            if not plain.is_file() or plain.stat().st_size!=size: raise ValueError(t('SDAT no descifrado: ')+f.name)
            if f.name.endswith('.dll.sdat'):
                dll=f.with_suffix(''); module=dll.with_name(dll.name+'.sprx')
                if not module.is_file() or mvid(plain.read_bytes()).encode() not in original_elf(module.read_bytes()).upper(): raise ValueError(t('DLL/AOT no coinciden: ')+dll.name)
                shutil.copyfile(plain,dll)
                # En la instalacion que funciona, estos SDAT se quedan como estan:
                # la consola no los abre y Unity usa la .dll de al lado.
                return
            # formato 0=SDAT, data 1=no depuracion, version 3, sin compresion, bloque 16 KB
            run([compatible,'-e',plain,candidate,'0','1','3','0','16'],TOOLS,log)
            header=candidate.read_bytes()[:144] if candidate.is_file() else b''
            if len(header)<144 or header[:4]!=b'NPD\0' or header[128:132].hex()!='0100003c':
                raise ValueError(t("SDAT no verificado: ")+f"{f.name}; flags="+(header[128:132].hex() or t("sin archivo")))
            check.unlink(missing_ok=True)
            run([compatible,'-d',candidate,check,'0'],TOOLS,log)
            if not check.is_file() or hashlib.sha256(check.read_bytes()).digest()!=hashlib.sha256(plain.read_bytes()).digest(): raise ValueError(t('SDAT no coincide: ')+f.name)
            shutil.copyfile(candidate,f); print('SDAT OK:',f.name,flush=True)
        def do_sprx(f,work,log):
            raw=f.read_bytes()
            if raw[:10]==b'SCE\0\0\0\0\2\x80\0':
                sign(SCE,TA,original_elf(raw),f,work,log); print('SPRX OK:',f.name,flush=True)
        def parallel(job,files,start,end,label):
            # cada archivo trabaja en su propia carpeta y escribe su propio trozo de log
            def one(n,f):
                d=work/f'{label}{n}'; d.mkdir(); buf=io.StringIO()
                try: job(f,d,buf); return buf.getvalue(),None
                except Exception as exc: return buf.getvalue(),exc
                finally: shutil.rmtree(d,ignore_errors=True)
            with cf.ThreadPoolExecutor(JOBS) as pool:
                pending={pool.submit(one,n,f):f for n,f in enumerate(files)}
                for done,fut in enumerate(cf.as_completed(pending),1):
                    text,exc=fut.result(); log.write(text); log.flush()
                    if exc:
                        pool.shutdown(cancel_futures=True)
                        raise ValueError(pending[fut].name+': '+str(exc))
                    progress(start+(end-start)*done/max(1,len(files)),100,label+' '+pending[fut].name)
        # los SPRX se leen antes de firmarlos: los SDAT de las DLL comparan con el original
        parallel(do_sdat,sdats,20,55,'SDAT')
        parallel(do_sprx,modules,55,85,'SPRX')
        # EBOOT de desarrollo: extraer ELF y firmar como NPDRM libre, experimental.
        progress(85,100,'EBOOT')
        e=game/'USRDIR'/'EBOOT.BIN'; raw=e.read_bytes()
        if FIRMAR_EBOOT and raw[:4]==b'SCE\0' and raw[8:10]==b'\x80\0':
            start,size=struct.unpack_from('>QQ',raw,16); elf=raw[start:start+size]
            if len(elf)!=size or elf[:4]!=b'\x7fELF': raise ValueError(t('EBOOT fSELF invalido'))
            inp=work/'eboot.elf'; candidate=work/'EBOOT.BIN'; check=work/'eboot.check'; inp.write_bytes(elf)
            # Parametros habituales de un EBOOT de juego (no los de los SPRX).
            game_flags={'--self-auth-id':'1010000001000003','--self-app-version':'0001000000000000',
                '--self-ctrl-flags':'4'+'0'*62+'2',
                '--self-cap-flags':'00000000000000000000000000000000000000000000007B0000000100000000'}
            game_flags['--key-revision']='0001'   # como el EBOOT que arranca en consola
            opts=[x.split('=')[0]+'='+game_flags.get(x.split('=')[0],x.split('=')[1]) for x in FLAGS if not x.startswith('--self-type=')]
            run([SCE,*opts,'--self-type=NPDRM','--np-license-type=FREE','--np-app-type=EXEC','--np-content-id='+cid,'--np-real-fname=EBOOT.BIN','--encrypt',inp,candidate],TA,log)
            run([SCE,'--decrypt',candidate,check],TA,log)
            def segments(b):
                off=struct.unpack_from('>Q',b,32)[0]; es,n=struct.unpack_from('>HH',b,54); result=[]
                for i in range(n):
                    k,fl,o,v,p,s,m,a=struct.unpack_from('>IIQQQQQQ',b,off+i*es)
                    if k==1: result.append((fl,v,m,hashlib.sha256(b[o:o+s]).digest()))
                return result
            if segments(elf)!=segments(check.read_bytes()): raise ValueError(t('EBOOT no coincide'))
            shutil.copyfile(candidate,e)
        log.write('EBOOT: '+(t('refirmado NPDRM') if FIRMAR_EBOOT else t('original, sin cambios'))+'\n'); log.flush()
        if FTP:   # opcional: copia para subir por FTP a /dev_hdd0/game/
            ftp=folder/'para_FTP'/cid[7:16]
            if ftp.exists(): shutil.rmtree(ftp)
            shutil.copytree(game,ftp)
            print(t('Carpeta FTP: ')+str(ftp),flush=True)
        progress(90,100,t('Reconstruyendo PKG (puede tardar)'))
        built=packages/'out.pkg'
        build(src,game,cid,built)
        print(t('PKG releido y comprobado archivo por archivo'),flush=True)
        shutil.copyfile(built,out)
        progress(100,100,t('Finalizado'))
    finish()
    builtins.print(color(t('PKG CREADO'),'verde'), t('(sin probar en PS3)'))
    builtins.print(color(t('Juego: '),'cian')+meta.get('TITLE',cid))
    builtins.print(color('PKG:   ','cian')+str(out.relative_to(ROOT)))
    builtins.print(color('Log:   ','cian')+str(logpath.relative_to(ROOT)))
def originals(inbox):
    return sorted(f for f in inbox.glob('*.pkg') if not f.stem.upper().endswith('_SIGNED'))

def run_once(argv):
    inbox=ROOT/'input'; inbox.mkdir(exist_ok=True)
    temp=ROOT/'temp'; temp.mkdir(exist_ok=True)
    parser=argparse.ArgumentParser(add_help=False,description='PS3 HEN Toolkit V17')
    parser.add_argument('-h','-help','--help',action='help')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('-file','--file',type=P)
    group.add_argument('-all','--all',action='store_true')
    group.add_argument('-extract','--extract',type=P)
    group.add_argument('-check','--check',action='store_true')
    group.add_argument('-clean','--clean',action='store_true')
    parser.add_argument('-ftp','--ftp',action='store_true',help=t('crear tambien la carpeta para FTP'))
    parser.add_argument('paths',nargs='*',type=P)
    args=parser.parse_args(argv)
    global FTP
    FTP=args.ftp
    paths=args.paths
    if args.file: paths=[args.file]
    if args.all: paths=originals(inbox)
    if args.check:
        missing=False
        for f in [TOOLS/'make_npdata_compatible.exe',SCE,TA/'data'/'keys']:
            print(color('OK','verde') if f.is_file() else color(t('FALTA'),'rojo'),f); missing |= not f.is_file()
        return int(missing)
    if args.clean:
        for f in temp.glob('unityhen_*'):
            if f.is_dir() and not f.is_symlink(): shutil.rmtree(f)
        print(t('Temporales de conversion eliminados')); return 0
    if not any([args.file,args.all,args.extract,args.paths]):
        clear()
        print(color('=== PS3 HEN TOOLKIT V17 ===','magenta'))
        for num,label in [('1',t('Elegir PKG de input')),('2',t('Convertir todos')),('3',t('Ruta personalizada')),('4',t('Solo extraer')),('5',t('Comprobar herramientas')),('6',t('Limpiar temporales')),('7',t('Cambiar idioma'))]:
            print(color(num+'.','amarillo'),color(label,'cian'))
        print(color('0.','amarillo'),color(t('Salir'),'rojo'))
        choice=input(t('Opcion: ')).strip()
        if choice=='0': return None
        if choice=='7':
            choose(); return run_once([])
        if choice in ('5','6'):
            clear(); return run_once(['-check' if choice=='5' else '-clean'])
        if choice in ('1','2'):
            paths=originals(inbox)
            if choice=='1' and paths:
                for i,f in enumerate(paths,1): print(color(str(i)+'.','amarillo'),f.name)
                n=int(input(t('Numero: ')));
                if not 1<=n<=len(paths): raise ValueError(t('Numero invalido'))
                paths=[paths[n-1]]
        elif choice in ('3','4'):
            f=P(input(t('Ruta PKG: ')).strip().strip(chr(34)))
            if choice=='4': args.extract=f
            else: paths=[f]
        else: raise ValueError(t('Opcion invalida'))
    if args.extract:
        src=args.extract.resolve(); dest=ROOT/'exports'/'extracted'/safe(src.stem)
        dest.mkdir(parents=True,exist_ok=False); extract(src,dest); finish(); print(dest); return 0
    if not paths: raise ValueError(t('No hay PKG en input'))
    failed=False; summary=[]; t0=time.monotonic()
    for path in paths:
        started=time.monotonic()
        try: convert(path); summary.append(('OK',path.name,time.monotonic()-started))
        except Exception as exc:
            finish(True); failed=True; summary.append(('ERROR',path.name+': '+str(exc),time.monotonic()-started))
            logs=ROOT/'logs'; logs.mkdir(exist_ok=True)
            report=logs/time.strftime('error_%Y%m%d_%H%M%S.log')
            report.write_text(traceback.format_exc(),encoding='utf8')
            builtins.print(color(t('ERROR: ')+str(exc),'rojo'))
            builtins.print(color(t('Detalle: ')+str(report.relative_to(ROOT)),'gris'))
        finally: finish()
    if len(summary)>1:
        builtins.print(color('\n'+t('Resumen')+f' ({time.monotonic()-t0:.0f} s)','magenta'))
        for state,name,secs in summary:
            builtins.print(color(t('ERROR') if state=='ERROR' else state,'verde' if state=='OK' else 'rojo'),f'{name}  ({secs:.0f} s)')
    return int(failed)

def main():
    argv=configure(sys.argv[1:])
    # Con comandos (-file, -all...) se ejecuta y sale. Sin ellos, o arrastrando un PKG, vuelve al menu.
    if argv and argv[0].startswith('-'): return run_once(argv)
    while True:
        try:
            if run_once(argv) is None: return 0
        except (KeyboardInterrupt, EOFError): return 0
        except Exception as exc:
            finish(True); builtins.print(color(t('ERROR: ')+str(exc),'rojo'))
        argv=[]
        try: input(color('\n'+t('Pulsa Enter para volver al menu...'),'amarillo'))
        except (KeyboardInterrupt, EOFError): return 0

if __name__=='__main__':
    try: sys.exit(main())
    except Exception:
        traceback.print_exc(); sys.exit(1)
