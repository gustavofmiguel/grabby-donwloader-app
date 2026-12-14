"""Check a real link from the user's network, preserving the yt-dlp error output."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from grabby.core import Config, Engine, validate_url

parser = argparse.ArgumentParser(description='Verifica acesso e seleção de formato sem baixar o vídeo.')
parser.add_argument('url')
args = parser.parse_args()
config = Config(ROOT/'dist/Grabby' if (ROOT/'dist/Grabby/config.json').exists() else ROOT).data
command = Engine(ROOT).command(validate_url(args.url), config['options'], config, ROOT/'output/diagnostic')
command = command[:-2] + ['--simulate', '--print', 'Formato selecionado: %(format_id)s | %(ext)s | %(resolution)s',
                         '--', validate_url(args.url)]
raise SystemExit(subprocess.call(command))
