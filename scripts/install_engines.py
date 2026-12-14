"""Install only pinned Windows engines whose archive and binary hashes match the lock."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from urllib.request import Request, urlopen
import zipfile

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / 'bin'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify(folder, lock):
    for asset in lock['assets']:
        for name, expected in asset['files'].items():
            file = folder / name
            if not file.is_file() or digest(file) != expected:
                raise ValueError(f'Motor ausente ou checksum diferente do lock: {name}')
    for item in lock['licenses']:
        file = folder / item['name']
        if not file.is_file() or digest(file) != item['sha256']:
            raise ValueError(f'Licença ausente ou diferente do lock: {item["name"]}')


def download(url, target):
    print('Baixando:', url, flush=True)
    with urlopen(Request(url, headers={'User-Agent': 'Grabby-build'}), timeout=120) as response, target.open('wb') as out:
        if not response.geturl().startswith('https://'):
            raise ValueError('Download redirecionado para conexão insegura.')
        shutil.copyfileobj(response, out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    lock = json.loads((ROOT / 'engines.lock.json').read_text(encoding='utf-8'))
    if args.verify:
        verify(BIN, lock)
        print('Motores conferidos contra engines.lock.json.')
        return
    BIN.mkdir(exist_ok=True)
    (ROOT / 'build').mkdir(exist_ok=True)
    # Validate everything before replacing any installed engine.
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='engines-') as directory:
        work = Path(directory)
        stage = work / 'verified'
        stage.mkdir()
        manifest = {}
        for index, asset in enumerate(lock['assets']):
            archive = work / f'asset-{index}'
            download(asset['url'], archive)
            if digest(archive) != asset['sha256']:
                raise ValueError('Checksum do download difere do lock: ' + asset['url'])
            if asset['kind'] == 'zip':
                with zipfile.ZipFile(archive) as z:
                    for name in asset['files']:
                        members = [n for n in z.namelist() if n.split('/')[-1] == name]
                        if len(members) != 1:
                            raise ValueError('Conteúdo inesperado no arquivo do motor.')
                        with z.open(members[0]) as src, (stage / name).open('wb') as out:
                            shutil.copyfileobj(src, out)
                    for member in z.namelist():
                        if Path(member).name.lower() in ('license', 'license.txt', 'copying', 'copying.txt'):
                            (stage / asset.get('license', f'engine-{index}-LICENSE.txt')).write_bytes(z.read(member))
            else:
                shutil.copy2(archive, stage / next(iter(asset['files'])))
            for name, expected in asset['files'].items():
                manifest[name] = dict(url=asset['url'], sha256=expected, version=asset['version'])
        for item in lock['licenses']:
            download(item['url'], stage / item['name'])
        verify(stage, lock)
        for file in stage.iterdir():
            shutil.copy2(file, BIN / file.name)
        (BIN / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print('Motores verificados e instalados.')


if __name__ == '__main__':
    main()
