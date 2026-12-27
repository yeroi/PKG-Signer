"""Prueba de exportacion para el PKG de desarrollo SLTB00002.
No modifica el PKG, el proyecto, la consola ni los SDAT.
"""
from i18n import t, configure, choose
import argparse
import hashlib
import pathlib
import struct
import subprocess
import sys
import tempfile

CID = b"UP0001-SLTB00002_00-SLENDYTUBBIESV20"
PAIR = ("mscorlib.dll.sprx", "mscorlib.dll.sprx.b.sprx")
FLAGS = [
    "--sce-type=SELF", "--compress-data=TRUE", "--skip-sections=FALSE",
    "--key-revision=0004", "--self-auth-id=1070000052000001",
    "--self-vendor-id=01000002", "--self-type=APP",
    "--self-app-version=0003004000000000",
    "--self-ctrl-flags=4000000000000000000000000000000000000000000000000000000000000000",
    "--self-cap-flags=00000000000000000000000000000000000000000000007B0000000100020000",
]

class DebugPkg:
    def __init__(self, path):
        self.f = path.open("rb")
        h = self.f.read(128)
        if len(h) != 128 or h[:4] != b"\x7fPKG" or h[4:6] != b"\0\0":
            raise ValueError(t('Se necesita el PKG original de desarrollo, no retail.'))
        if not h[48:96].rstrip(b"\0"):
            raise ValueError(t('Content ID vacio.'))
        self.n = struct.unpack_from(">I", h, 20)[0]
        self.base, self.length = struct.unpack_from(">QQ", h, 32)
        if not 0 < self.n <= 10000 or self.base+self.length > path.stat().st_size:
            raise ValueError(t('Cabecera PKG no valida.'))
        self.key = h[96:104]*2+h[104:112]*2+bytes(24)
        self.entries = {}
        table = self.read(0, self.n*32)
        for i in range(self.n):
            no, ns, off, size, kind, _ = struct.unpack_from(">IIQQII", table, i*32)
            if not 0 < ns < 4096 or off+size > self.length:
                raise ValueError(t('Entrada PKG no valida.'))
            name = self.read(no, ns).rstrip(b"\0").decode("utf-8")
            self.entries[name] = (off, size)
    def read(self, off, n):
        if off < 0 or n < 0 or off+n > self.length:
            raise ValueError(t('Lectura fuera del PKG.'))
        a, b = off//16, (off+n+15)//16
        self.f.seek(self.base+a*16)
        enc = self.f.read((b-a)*16)
        stream = b"".join(hashlib.sha1(self.key+i.to_bytes(8,"big")).digest()[:16] for i in range(a,b))
        return bytes(x^y for x,y in zip(enc,stream))[off%16:off%16+n]
    def get(self, name):
        return self.read(*self.entries[name])
    def close(self):
        self.f.close()

def elf_segments(raw):
    if len(raw)<64 or raw[:6]!=b"\x7fELF\x02\x02":
        raise ValueError(t('No es ELF64 big endian.'))
    if struct.unpack_from(">HH", raw, 16)!=(0xffa4, 21):
        raise ValueError(t('No es PRX PowerPC64.'))
    phoff=struct.unpack_from(">Q",raw,32)[0]
    entsize,count=struct.unpack_from(">HH",raw,54)
    if entsize!=56 or not 1<=count<=128 or phoff+count*entsize>len(raw):
        raise ValueError(t('Tabla de segmentos invalida.'))
    result=[]
    for i in range(count):
        fields=struct.unpack_from(">IIQQQQQQ",raw,phoff+i*entsize)
        kind,flags,off,va,pa,size,mem,align=fields
        if off+size>len(raw):
            raise ValueError(t('Segmento ELF truncado.'))
        if kind==1:
            result.append((flags,va,mem,hashlib.sha256(raw[off:off+size]).hexdigest()))
    if not result:
        raise ValueError(t('Sin segmentos cargables.'))
    return result

def original_elf(raw):
    if raw[:4]!=b"SCE\0" or raw[8:10]!=b"\x80\0":
        raise ValueError(t('SPRX no es fSELF de desarrollo.'))
    start, size=struct.unpack_from(">QQ",raw,16)
    if start+size>len(raw):
        raise ValueError(t('fSELF truncado.'))
    elf=raw[start:start+size]
    elf_segments(elf)
    return elf

def sign(exe, cwd, raw, target, scratch, log):
    infile=scratch/"original.prx"
    check=scratch/"check.prx"
    candidate=scratch/"candidate.sprx"
    for p in (infile,check,candidate):
        if p.exists(): p.unlink()
    infile.write_bytes(raw)
    for args in ([*FLAGS,"--encrypt",str(infile),str(candidate)], ["--decrypt",str(candidate),str(check)]):
        from progress import run
        run([exe,*args],cwd,log,timeout=120)
    signed=candidate.read_bytes()
    if signed[:4]!=b"SCE\0" or signed[8:10]==b"\x80\0":
        raise ValueError(t('Salida no es un SELF firmado.'))
    ai=struct.unpack_from(">Q",signed,40)[0]
    if struct.unpack_from(">I",signed,ai+12)[0]!=4:
        raise ValueError(t('Salida no es APP.'))
    if elf_segments(check.read_bytes())!=elf_segments(raw):
        raise ValueError(t('Los segmentos cargables no coinciden. No se entrega este SPRX.'))
    target.write_bytes(signed)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pkg",type=pathlib.Path,nargs="?")
    parser.add_argument("--scetool",type=pathlib.Path,help=t('Ruta a scetool.exe de tu propio TrueAncestor'))
    parser.add_argument("--cwd",type=pathlib.Path,help=t('Carpeta que contiene data/ de scetool'))
    parser.add_argument("--output",type=pathlib.Path,default=pathlib.Path("SL1_HEN_PRUEBA"))
    parser.add_argument("--all-managed",action="store_true",help=t('Solo tras validar la pareja inicial'))
    args=parser.parse_args(configure(sys.argv[1:]))
    pkg=(args.pkg or pathlib.Path(input(t('Ruta al PKG original: ')).strip().strip('"'))).resolve()
    exe=args.scetool.resolve() if args.scetool else None
    if exe:
        cwd=(args.cwd or (exe.parent.parent if (exe.parent.parent/"data").is_dir() else exe.parent)).resolve()
        if not exe.is_file() or not (cwd/"data").is_dir():
            raise ValueError(t('No se encuentra scetool o su carpeta data. Usa --cwd.'))
    out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=False)
    archive=DebugPkg(pkg)
    try:
        names=sorted(n for n in archive.entries if n.startswith("USRDIR/Media/Managed/") and n.endswith(".sprx") and (args.all_managed or pathlib.PurePosixPath(n).name in PAIR))
        if not names or not set(PAIR).issubset({pathlib.PurePosixPath(n).name for n in names}):
            raise ValueError(t('No se encuentra la pareja mscorlib original.'))
        with (out/"informe.txt").open("w",encoding="utf-8") as log, tempfile.TemporaryDirectory() as work:
            scratch=pathlib.Path(work)
            for name in names:
                data=archive.get(name)
                raw=original_elf(data)
                leaf=pathlib.PurePosixPath(name).name
                log.write(f"{leaf}: original={len(data)} bytes; ELF={len(raw)} bytes; SHA256 ELF={hashlib.sha256(raw).hexdigest()}\n")
                if exe:
                    target=out/"para_probar"/pathlib.Path(name)
                    target.parent.mkdir(parents=True,exist_ok=True)
                    sign(exe,cwd,raw,target,scratch,log)
                    log.write(t("APP verificado: ")+f"{target.name} ({target.stat().st_size} bytes)\n")
                else:
                    log.write(t("Solo diagnostico: no se ha firmado ni generado un SPRX.")+"\n")
                print("OK:",leaf)
        print(t('Resultado:'),out)
        if not exe: print(t('Solo diagnostico. Usa --scetool para generar la prueba APP.'))
        else: print(t('Archivos de prueba generados; NO instalados. No se ha comprobado el arranque en PS3.'))
    finally:
        archive.close()

if __name__=="__main__":
    try:
        main()
    except Exception as e:
        print(t('ERROR:'),e,file=sys.stderr)
        sys.exit(1)
