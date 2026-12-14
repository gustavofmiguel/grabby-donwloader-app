"""Exercise actual yt-dlp/FFmpeg binaries with generated media, without social networks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from grabby.core import DEFAULT_OPTIONS, Engine
from grabby.app import App, HIDDEN

with tempfile.TemporaryDirectory(prefix='grabby-pipeline-') as directory:
    root = Path(directory)
    media = root / 'fixture.mp4'
    subprocess.run([str(ROOT/'bin/ffmpeg.exe'), '-hide_banner', '-loglevel', 'error', '-f', 'lavfi',
                    '-i', 'color=c=blue:s=320x240:d=0.5', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=0.5',
                    '-c:v', 'libx264', '-c:a', 'aac', '-shortest', str(media)], check=True, creationflags=HIDDEN)
    webm = root / 'fixture.webm'
    subprocess.run([str(ROOT/'bin/ffmpeg.exe'), '-hide_banner', '-loglevel', 'error', '-i', str(media),
                    '-c:v', 'libvpx-vp9', '-cpu-used', '8', '-c:a', 'libopus', str(webm)],
                   check=True, creationflags=HIDDEN)
    # Intentionally omit height to reproduce social extractors with incomplete metadata.
    info = root / 'fixture.info.json'
    info.write_text(json.dumps(dict(id='fixture', title='Local media', extractor='generic',
        webpage_url='https://example.com/fixture', formats=[dict(format_id='mp4', url=media.as_uri(),
        ext='mp4', vcodec='h264', acodec='aac', protocol='file'),
        dict(format_id='webm', url=webm.as_uri(), ext='webm', vcodec='vp9', acodec='opus', protocol='file')])), encoding='utf-8')
    for mode, fmt, separate in [('video','mp4',True), ('video','mkv',False), ('video','webm',False), ('audio','best',False), ('audio','mp3',False), ('audio','m4a',False)]:
        app = App(root)
        app.engine = Engine(ROOT)
        command = app.engine.command
        app.engine.command = lambda url, options, config, dest: command(url,options,config,dest)[:-2] + [
            '--enable-file-urls', '--load-info-json', str(info)]
        app.config.data['destination'] = str(root / (mode+'-'+fmt))
        app.start('https://www.instagram.com/reels/fixture/', {**DEFAULT_OPTIONS, 'mode':mode,'format':fmt,'separate':separate})
        app.thread.join(60)
        if app.thread.is_alive():
            app.cancel()
            raise RuntimeError('Pipeline timed out')
        result = app.snapshot()
        if result['status'] != 'success':
            print(result['log'].encode('ascii','backslashreplace').decode())
            raise RuntimeError(result['error'])
        for file in result['files']:
            check = subprocess.run([str(ROOT/'bin/ffprobe.exe'), '-v','error','-show_entries','format=format_name',
                                    '-of','json',file], capture_output=True,text=True,check=True,creationflags=HIDDEN)
            assert json.loads(check.stdout)['format']['format_name']
        print(f'OK: {mode} {fmt}, separate={separate}, {len(result["files"])} valid files')
