"""Stage only the five authorized skills; no network or submission actions."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT.parents[1] / 'outputs' / 'cugb-five-rebuild-20261202'
NAMES = ['biological-pathway-diagram', 'apparatus-route-diagram',
         'adapt-academic-deck-template', 'research-schematic', 'graphical-abstract']

if __name__ == '__main__':
    for name in NAMES:
        source = ROOT / '.claude' / 'skills' / name
        target = DEST / 'skills' / name
        if target.exists():
            raise SystemExit(f'Staging already exists: {name}; compare before refreshing')
        shutil.copytree(source, target, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    print('Staged five skill directories')
