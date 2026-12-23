"""Build the separate Orbita Git checkout for the /orbit/ route of ORP."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path, help='Local Orbita repository with npm dependencies installed')
    args = parser.parse_args()
    source = args.source.resolve()
    root = Path(__file__).resolve().parents[1]
    destination = root / 'dist' / 'orbit'
    vite = source / 'node_modules' / 'vite' / 'bin' / 'vite.js'
    node = shutil.which('node')
    if not node or not vite.is_file() or not (source / 'src.jsx').is_file():
        parser.error('Node.js and an Orbita checkout with installed npm dependencies are required.')
    # Vite does not empty an output directory outside the source root by default.
    subprocess.run([node, str(vite), 'build', '--base=/orbit/', '--outDir', str(destination)],
                   cwd=source, check=True)
    commit = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    (destination / 'build-source.json').write_text(json.dumps({'commit': commit, 'base': '/orbit/'}, indent=2), encoding='utf8')
    print('Orbita built for /orbit/ from', commit)


if __name__ == '__main__':
    main()
