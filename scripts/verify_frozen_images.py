"""Exercise image subprocesses from the actual frozen executable, without user data."""
import json
import multiprocessing
from pathlib import Path
import sys
import tempfile
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    from PIL import Image
    from grabby import images
    executable = Path(sys.argv[1]).resolve(strict=True)
    # Match the launch protocol and module search path used by a frozen parent.
    import multiprocessing.spawn
    multiprocessing.set_executable(str(executable))
    original_prepare = multiprocessing.spawn.get_preparation_data
    def prepare(name):
        data = original_prepare(name)
        data.pop('init_main_from_path', None)
        data.pop('init_main_from_name', None)
        data['sys_path'] = [str(executable.parent / '_internal' / 'base_library.zip'),
                            str(executable.parent / '_internal')]
        return data
    multiprocessing.spawn.get_preparation_data = prepare
    sys.frozen = True
    with tempfile.TemporaryDirectory(prefix='grabby-frozen-test-') as folder:
        source = Path(folder) / 'source.png'
        target = Path(folder) / 'result.jpg'
        Image.new('RGBA', (160, 90), (40, 80, 200, 180)).save(source)
        info = images.inspect_image(source)
        assert info['format'] == 'png' and info['width'] == 160
        progress = []
        images.process({'path':str(source), 'source_format':'png'},
                       {'mode':'image_convert', 'format':'jpg'}, target,
                       progress.append, lambda:None)
        with Image.open(target) as result:
            assert result.format == 'JPEG' and result.size == (160, 90)
        assert progress and source.exists()
    print(json.dumps({'ok':True, 'executable':str(executable),
                      'checks':['frozen spawn', 'image detection', 'conversion', 'progress', 'original preserved']}))


if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
