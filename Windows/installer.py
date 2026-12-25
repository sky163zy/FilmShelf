"""Create a per-user, offline Windows x64 MSI from a FilmShelf build ZIP."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
import uuid
from xml.etree.ElementTree import Element, ElementTree, SubElement as add
from zipfile import ZipFile

from build import VERSION


def author(app, private, source):
    name = 'FilmShelf Full' if private else 'FilmShelf'
    namespace = uuid.uuid5(uuid.NAMESPACE_URL, 'https://github.com/sky163zy/FilmShelf/' + name)
    wix = Element('Wix', xmlns='http://schemas.microsoft.com/wix/2006/wi')
    product = add(wix, 'Product', Id='*', Name=name, Version=VERSION, Language='1033',
                  Manufacturer='FilmShelf', UpgradeCode=str(namespace))
    add(product, 'Package', InstallerVersion='500', InstallScope='perUser',
        InstallPrivileges='limited', Compressed='yes')
    add(product, 'MajorUpgrade', DowngradeErrorMessage='A newer version of [ProductName] is installed.')
    add(product, 'MediaTemplate', EmbedCab='yes', CompressionLevel='medium')
    add(product, 'Icon', Id='AppIcon.exe', SourceFile=str(app / 'FilmShelf.exe'))
    add(product, 'Property', Id='ARPPRODUCTICON', Value='AppIcon.exe')
    target = add(product, 'Directory', Id='TARGETDIR', Name='SourceDir')
    menu = add(target, 'Directory', Id='ProgramMenuFolder')
    local = add(target, 'Directory', Id='LocalAppDataFolder')
    programs = add(local, 'Directory', Id='ProgramsDir', Name='Programs')
    install = add(programs, 'Directory', Id='INSTALLDIR', Name=name)
    feature = add(product, 'Feature', Id='Complete', Title=name, Level='1')
    dirs = {app: install}

    def component(parent, key):
        guid = uuid.uuid5(namespace, key)
        cid = 'C' + guid.hex
        add(feature, 'ComponentRef', Id=cid)
        return add(parent, 'Component', Id=cid, Guid=str(guid), Win64='yes')

    for path in sorted(app.rglob('*')):
        parent = dirs[path.parent]
        key = path.relative_to(app).as_posix()
        ident = uuid.uuid5(namespace, key).hex
        if path.is_dir():
            dirs[path] = add(parent, 'Directory', Id='D' + ident, Name=path.name)
        else:
            comp = component(parent, key)
            add(comp, 'File', Id='F' + ident, Name=path.name, Source=str(path), KeyPath='yes')
    shortcut = component(menu, 'StartMenuShortcut')
    add(shortcut, 'Shortcut', Id='Launch', Name=name, WorkingDirectory='INSTALLDIR',
        Target='[INSTALLDIR]FilmShelf.exe', Icon='AppIcon.exe')
    add(shortcut, 'RegistryValue', Root='HKCU', Key='Software\\' + name,
        Name='Shortcut', Type='integer', Value='1', KeyPath='yes')
    ElementTree(wix).write(source, encoding='utf-8', xml_declaration=True)


def build_msi(archive, wix):
    target = archive.with_suffix('.msi')
    with tempfile.TemporaryDirectory(dir=archive.parent) as tmp:
        stage = Path(tmp)
        with ZipFile(archive) as package:
            package.getinfo('FilmShelf/FilmShelf.exe')
            package.getinfo('FilmShelf/recipes.sqlite')
            private = 'FilmShelf/PRIVATE.txt' in package.namelist()
            expected = f'FilmShelf-{VERSION}-Windows-x64' + ('-PRIVATE' if private else '')
            if archive.stem != expected:
                raise ValueError('Filename does not match the version or library edition')
            package.extractall(stage)
        author(stage / 'FilmShelf', private, stage / 'app.wxs')
        subprocess.run([wix / 'candle.exe', '-nologo', '-arch', 'x64', 'app.wxs'],
                       cwd=stage, check=True)
        subprocess.run([wix / 'light.exe', '-nologo', '-sval', '-out', target.name, 'app.wixobj'],
                       cwd=stage, check=True)
        (stage / target.name).replace(target)
    digest = sha256(target.read_bytes()).hexdigest()
    target.with_suffix('.msi.sha256').write_bytes(f'{digest}  {target.name}\n'.encode('ascii'))
    print(target, digest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--wix', type=Path, required=True, help='WiX 3 directory with candle.exe and light.exe')
    args = parser.parse_args()
    build_msi(args.archive.resolve(), args.wix.resolve())
