"""Copy installed runtime license texts into the portable distribution."""
import importlib.metadata
import shutil
import sys
import zipfile
from pathlib import Path


def collect(destination):
    destination = Path(destination); destination.mkdir(parents=True, exist_ok=True)
    python_license = Path(sys.base_prefix) / 'LICENSE.txt'
    if not python_license.is_file(): raise RuntimeError('CPython license not found')
    shutil.copyfile(python_license, destination / 'CPython-PSF.txt')
    for package in ('pyinstaller', 'pywin32'):
        distribution = importlib.metadata.distribution(package)
        for item in distribution.files or []:
            if Path(item).name.lower().startswith(('license', 'copying')):
                path = Path(distribution.locate_file(item))
                if path.is_file(): shutil.copyfile(path, destination / f'{package}-{path.name}')
    tcl = Path(sys.base_prefix) / 'tcl'
    found = set()
    for archive in tcl.glob('libt*.zip'):
        with zipfile.ZipFile(archive) as source:
            for name in source.namelist():
                if name.endswith('/license.terms'):
                    label = 'Tcl' if name.startswith('tcl') else 'Tk'
                    (destination / f'{label}-license.txt').write_bytes(source.read(name)); found.add(label)
    for label in ('Tcl', 'Tk'):
        if label not in found:
            for path in tcl.glob(label.lower() + '*/license.terms'):
                shutil.copyfile(path, destination / f'{label}-license.txt'); found.add(label); break
    if found != {'Tcl', 'Tk'}: raise RuntimeError('Tcl/Tk licenses not found')


if __name__ == '__main__': collect(sys.argv[1])
