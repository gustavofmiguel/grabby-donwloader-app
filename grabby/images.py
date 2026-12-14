"""Local image detection and processing. No uploads or generative restoration."""
import base64
import io
import warnings
from pathlib import Path
from PIL import Image, ImageOps, ImageFilter, ImageEnhance, ImageCms, UnidentifiedImageError

INPUT_FORMATS = ('JPEG', 'PNG', 'WEBP', 'TIFF', 'BMP', 'GIF', 'AVIF')
MAX_PIXELS = 25_000_000
MAX_BYTES = 100 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def checked_open(path):
    if Path(path).stat().st_size > MAX_BYTES:
        raise ValueError('Imagem muito grande: limite de 100 MB.')
    im = Image.open(path, formats=INPUT_FORMATS)
    if im.width * im.height > MAX_PIXELS or max(im.size) > 16384:
        im.close()
        raise ValueError('Imagem muito grande: limite de 25 megapixels e 16384 pixels por lado.')
    return im


FORMATS = {'jpg':'JPEG', 'png':'PNG', 'webp':'WEBP', 'tiff':'TIFF', 'bmp':'BMP'}


def canonical(value):
    value = value.lower().lstrip('.')
    return {'jpeg':'jpg', 'tif':'tiff', 'm4v':'mp4', 'wave':'wav'}.get(value, value)


def _inspect_image(path):
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        try:
            im = Image.open(path, formats=INPUT_FORMATS)
        except UnidentifiedImageError:
            return None
        with im:
            if Path(path).stat().st_size > MAX_BYTES or im.width * im.height > MAX_PIXELS or max(im.size) > 16384:
                raise ValueError('Imagem excede o limite: 100 MB, 25 megapixels ou 16384 pixels por lado.')
            if getattr(im, 'n_frames', 1) > 1:
                raise ValueError('Imagens animadas ou com várias páginas ainda não são suportadas.')
            source_format = canonical(im.format or path.suffix)
            oriented = ImageOps.exif_transpose(im)
            width, height = oriented.size
            preview = oriented.convert('RGBA')
            preview.thumbnail((280, 180), Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            preview.save(buffer, format='PNG')
            return dict(width=width, height=height, format=source_format,
                        alpha='A' in im.getbands() or 'transparency' in im.info,
                        preview='data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii'))


def validate(info, options):
    mode = options.get('mode')
    if mode not in ('image_convert', 'image_compress', 'image_enhance'):
        raise ValueError('Escolha uma ferramenta de imagem.')
    ext = canonical(options.get('format', ''))
    if ext not in FORMATS:
        raise ValueError('Formato de imagem inválido.')
    if mode == 'image_convert' and ext == canonical(info['source_format']):
        raise ValueError('Escolha um formato diferente do original.')
    quality = int(options.get('image_quality', 90))
    maximum = int(options.get('image_max', 0))
    strength = options.get('strength', 'balanced')
    if not 40 <= quality <= 100 or maximum not in (0, 640, 1280, 1920, 2560, 3840):
        raise ValueError('Qualidade ou dimensão inválida.')
    if strength not in ('soft', 'balanced', 'strong'):
        raise ValueError('Intensidade inválida.')
    return ext, quality, maximum, strength


def _process(info, options, target, progress, cancelled):
    ext, quality, maximum, strength = validate(info, options)
    with checked_open(info['path']) as source:
        oriented = ImageOps.exif_transpose(source)
        im = oriented.convert('RGBA')
        icc = source.info.get('icc_profile')
        if icc:
            try:
                profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
                srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB'))
                rgb = ImageCms.profileToProfile(oriented if oriented.mode in ('CMYK', 'LAB', 'RGB') else oriented.convert('RGB'),
                                               profile, srgb, outputMode='RGB')
                rgb.putalpha(im.getchannel('A'))
                im, icc = rgb, srgb.tobytes()
            except (ImageCms.PyCMSError, OSError, ValueError):
                icc = None  # Do not attach an incompatible profile to RGB pixels.
    cancelled()
    progress(20)
    if maximum:
        im.thumbnail((maximum, maximum), Image.Resampling.LANCZOS)
    if options['mode'] == 'image_enhance':
        alpha = im.getchannel('A')
        rgb = im.convert('RGB')
        if options.get('denoise', True):
            filtered = rgb.filter(ImageFilter.MedianFilter(3))
            rgb = Image.blend(rgb, filtered, {'soft':.12,'balanced':.25,'strong':.4}[strength])
        cancelled()
        progress(45)
        if options.get('contrast', True):
            adjusted = ImageOps.autocontrast(rgb, cutoff=.5)
            rgb = Image.blend(rgb, adjusted, {'soft':.2,'balanced':.4,'strong':.6}[strength])
            rgb = ImageEnhance.Color(rgb).enhance({'soft':1.02,'balanced':1.05,'strong':1.08}[strength])
        if options.get('sharpen', True):
            rgb = rgb.filter(ImageFilter.UnsharpMask(radius=1.3, percent={'soft':70,'balanced':110,'strong':160}[strength], threshold=3))
        im = rgb.convert('RGBA')
        im.putalpha(alpha)
    cancelled()
    progress(70)
    save = {}
    if ext in ('jpg','bmp'):
        # Explicit white matte for formats without transparency.
        background = Image.new('RGB', im.size, 'white')
        background.paste(im, mask=im.getchannel('A'))
        im = background
    if ext == 'jpg':
        save.update(quality=quality, optimize=True, subsampling=0 if quality>=95 else 2)
    elif ext == 'webp':
        save.update(quality=quality, method=6, lossless=quality==100)
    elif ext == 'png':
        save.update(optimize=True, compress_level=9)
    elif ext == 'tiff':
        save.update(compression='tiff_deflate')
    if icc and ext != 'bmp':
        save['icc_profile'] = icc
    im.save(target, format=FORMATS[ext], **save)
    cancelled()
    progress(95)


def inspect_image(path):
    from .image_worker import execute
    return execute('inspect', [str(path)])


def process(info, options, target, progress, cancelled):
    from .image_worker import execute
    return execute('process', [info, options, str(target)], progress, cancelled)
