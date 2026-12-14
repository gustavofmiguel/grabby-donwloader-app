"""Keep frontend and backend on the same platform catalog."""
import argparse
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
parser=argparse.ArgumentParser()
parser.add_argument('--check', action='store_true')
args=parser.parse_args()
data=json.loads((ROOT/'ui/platforms.json').read_text(encoding='utf-8'))
text="'use strict';\n// Generated from platforms.json by scripts/sync_platforms.py.\nconst PLATFORMS = "+json.dumps(data,ensure_ascii=False,separators=(',', ':'))+";\n"
target=ROOT/'ui/platforms.js'
if args.check:
    if target.read_text(encoding='utf-8') != text:
        raise SystemExit('Execute scripts/sync_platforms.py para atualizar o catálogo da interface.')
else:
    target.write_text(text,encoding='utf-8')
