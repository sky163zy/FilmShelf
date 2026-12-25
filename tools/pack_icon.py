"""Pack AppKit-rendered PNG representations in a Finder icns container."""
import struct
from pathlib import Path

def chunk(key,payload):
    return struct.pack('>4sI',key.encode('ascii'),len(payload)+8)+payload

folder=Path('.build/FilmShelf.iconset')
types={'icp4':16,'icp5':32,'ic07':128,'ic08':256,'ic09':512,
       'ic11':16,'ic12':32,'ic13':128,'ic14':256,'ic10':512}
output=[]
for key,size in types.items():
    retina='@2x' if key in ('ic11','ic12','ic13','ic14','ic10') else ''
    data=(folder/f'icon_{size}x{size}{retina}.png').read_bytes()
    output.append(chunk(key,data))
Path('.build/FilmShelf.icns').write_bytes(chunk('icns',b''.join(output)))
