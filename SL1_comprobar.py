"""Comprueba que cada DLL corresponde a su modulo AOT original (fSELF).
Va junto a SL1_HEN_prueba.py. No modifica nada.

  py -3 SL1_comprobar.py "carpeta_con_SPRX_originales" "carpeta_con_DLL"
"""
from i18n import t, configure, choose
import pathlib
import struct
import sys
import uuid

from SL1_HEN_prueba import original_elf


def mvid(data):
    """GUID unico de una compilacion .NET (primer GUID del heap #GUID)."""
    root = data.index(b"BSJB")
    pos = root + 16 + struct.unpack_from("<I", data, root + 12)[0]
    count = struct.unpack_from("<H", data, pos + 2)[0]
    pos += 4
    for _ in range(count):
        off = struct.unpack_from("<I", data, pos)[0]
        end = data.index(b"\0", pos + 8)
        name = data[pos + 8:end]
        pos += 8 + ((len(name) + 4) & ~3)
        if name == b"#GUID":
            return str(uuid.UUID(bytes_le=data[root + off:root + off + 16])).upper()
    raise ValueError(t('DLL sin #GUID'))


def main():
    sys.argv[1:] = configure(sys.argv[1:])
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sprx, dlls = map(pathlib.Path, sys.argv[1:])
    bad = 0
    files = sorted(dlls.glob("*.dll"))
    if not files:
        sys.exit(t('No hay DLL en esa carpeta.'))
    for dll in files:
        module = sprx / (dll.name + ".sprx")
        if not module.is_file():
            print(t('FALTA    '), module.name)
            bad += 1
            continue
        ok = mvid(dll.read_bytes()).encode() in original_elf(module.read_bytes()).upper()
        bad += not ok
        print("OK       " if ok else t('NO CASA  '), dll.name)
    print(t('{good} de {total} correctas',good=len(files)-bad,total=len(files)))


if __name__ == "__main__":
    main()
