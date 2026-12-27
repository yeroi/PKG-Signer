"""Crea un PKG de desarrollo (sin finalizar) conservando el orden y los tipos del original.
Formato basado en tools/ps3py/pkg.py de PSL1GHT. No modifica el contenido de ningun archivo."""
from i18n import t, configure, choose
import hashlib, struct
from SL1_HEN_prueba import DebugPkg

def crypt(digest, data, start=0):
    key = digest[:8]*2 + digest[8:16]*2 + bytes(24)
    out = bytearray(len(data))
    for pos in range(0, len(data), 0x10000):
        part = data[pos:pos+0x10000]
        first = start + pos//16
        stream = b''.join(hashlib.sha1(key + ((first+i) & 0xFFFFFFFFFFFFFFFF).to_bytes(8, 'big')).digest()[:16]
                          for i in range((len(part)+15)//16))[:len(part)]
        out[pos:pos+len(part)] = (int.from_bytes(part, 'big') ^ int.from_bytes(stream, 'big')).to_bytes(len(part), 'big')
    return bytes(out)

def entries(source):
    """[(nombre, flags)] en el orden del PKG original."""
    pkg = DebugPkg(source)
    try:
        table = pkg.read(0, pkg.n*32)
        result = []
        for i in range(pkg.n):
            no, ns, off, size, flags, _ = struct.unpack_from('>IIQQII', table, i*32)
            result.append((pkg.read(no, ns).rstrip(b'\0').decode('utf-8'), flags))
        return result
    finally:
        pkg.close()

def build(source, folder, cid, out):
    items = entries(source)
    known = {n for n, _ in items}
    for f in sorted(folder.rglob('*')):   # archivos nuevos, por ejemplo las DLL
        name = f.relative_to(folder).as_posix()
        if name not in known:
            items.append((name, 0x80000004 if f.is_dir() else 0x80000003))
    if 'USRDIR/EBOOT.BIN' not in {n for n, _ in items} or not (folder/'USRDIR'/'EBOOT.BIN').is_file():
        raise ValueError(t('Falta USRDIR/EBOOT.BIN'))
    blobs = []
    for name, flags in items:
        f = folder.joinpath(*name.split('/'))
        blobs.append(f.read_bytes() if (flags & 0xFF) != 4 and f.is_file() else b'')
    pad = lambda n: (n+15) & ~15
    names = [n.encode('utf-8') for n, _ in items]
    name_off = 32*len(items)
    data_off = name_off + sum(pad(len(n)) for n in names)
    table = bytearray(); offsets_name = name_off; offset = data_off
    for (_, flags), name, blob in zip(items, names, blobs):
        table += struct.pack('>IIQQII', offsets_name, len(name), offset, len(blob), flags, 0)
        offsets_name += pad(len(name)); offset += pad(len(blob))
    head = bytes(table) + b''.join(n.ljust(pad(len(n)), b'\0') for n in names)
    data = head + b''.join(b.ljust(pad(len(b)), b'\0') for b in blobs)
    def header(content=b'', qa=bytes(16), klic=bytes(16)):
        return struct.pack('>IIIIIIQQQ48s16s16s', 0x7F504B47, 1, 0xC0, 5, 0x80, len(items),
                           len(data)+0x1A0, 0x140, len(data), content, qa, klic)
    sha = hashlib.sha1()
    for blob in blobs: sha.update(blob)
    sha.update(header()); sha.update(head)
    qa = sha.digest()[:16]
    klic = crypt(qa, bytes(16), 0xFFFFFFFFFFFFFFFF)
    top = header(cid.encode('ascii'), qa, klic)
    head_sha = hashlib.sha1(top).digest()[3:19]
    meta = struct.pack('>11I2H3I2H', 1, 4, 3, 2, 4, 5, 3, 4, 0xE, 4, 8, 0, (len(data) >> 32) & 0xFFFF,
                       len(data) & 0xFFFFFFFF, 5, 4, 0x1061, 0)
    meta_sha = hashlib.sha1(meta).digest()[3:19]
    meta_pad = crypt(meta_sha, bytes(0x30))
    with open(out, 'wb') as fp:
        for part in (top, head_sha, crypt(head_sha, meta_pad), meta, meta_sha, meta_pad, crypt(qa, data), bytes(0x60)):
            fp.write(part)
    verify(out, items, blobs)

def verify(out, items, blobs):
    pkg = DebugPkg(out)
    try:
        if list(pkg.entries) != [n for n, _ in items]: raise ValueError(t('La lista del PKG no coincide'))
        for (name, _), blob in zip(items, blobs):
            if pkg.get(name) != blob: raise ValueError(t('Contenido distinto en el PKG: ')+name)
    finally:
        pkg.close()
