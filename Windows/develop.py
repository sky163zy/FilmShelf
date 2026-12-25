"""Local photo processing for FilmShelf.

LibRaw supplies the as-shot neutral frame. The color transforms mirror
App/Develop.swift and simulate looks in display sRGB. Capture-only settings
such as ISO, physical filters, flash and a second exposure are left alone.
Only the thumbnail strip can use a RAF's embedded JPEG.
"""
from __future__ import annotations

from base64 import b64encode
from functools import lru_cache
from io import BytesIO
import math
import os
from pathlib import Path
import struct
import sys

# The Windows LibRaw wheel can produce different X-Trans pixels on successive
# OpenMP decodes of the same RAF. Set this in the app worker before loading
# rawpy so a matching preview and export start from identical pixels.
if sys.platform == 'win32':
    os.environ['OMP_NUM_THREADS'] = '1'

import numpy as np
from PIL import Image, ImageChops, ImageCms, ImageFilter, ImageOps
import rawpy


class DevelopError(Exception):
    def __init__(self, zh, en):
        self.zh, self.en = zh, en
        super().__init__(en)


_SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB'))
_ICC = _SRGB.tobytes()
_BAD_RAW = ('无法读取 RAF 原始数据。请确认文件完整且机型受支持。',
            'Could not read RAF sensor data. Check the file and camera support.')
_BAD_SIZE = ('照片尺寸无效。', 'Invalid image dimensions.')


def _validate(edge, max_width=0, max_height=0, quality=92):
    if any(type(v) is not int or not 0 <= v <= 65535 for v in (edge, max_width, max_height)):
        raise DevelopError(*_BAD_SIZE)
    if type(quality) is not int or not 1 <= quality <= 100:
        raise DevelopError('JPEG 质量应为 1 至 100。', 'JPEG quality must be between 1 and 100.')


def _size(width, height, edge, max_width, max_height):
    # Match App/photos.js, including its integer long edge and round-half-up.
    if min(width, height) < 1 or max(width, height) > 65535 or width * height > 200_000_000:
        raise DevelopError(*_BAD_SIZE)
    full = max(width, height)
    target = max(1, min(full, edge or full,
                        full * max_width // width if max_width else full,
                        full * max_height // height if max_height else full))
    return tuple(max(1, (2 * dim * target + full) // (2 * full)) for dim in (width, height))


def _temperature(raw):
    """Estimate a correlated color temperature from the as-shot neutral."""
    # LibRaw's three-channel camera matrix maps XYZ to camera primaries.
    try:
        wb = np.asarray(raw.camera_whitebalance[:3], dtype=float)
        if not np.all(wb > 0) or not raw.color_desc.startswith(b'RGB'):
            return 5500
        xyz = np.linalg.solve(raw.rgb_xyz_matrix[:3], 1.0 / wb)
        if not np.all(xyz > 0):
            return 5500
        x, y, _ = xyz / xyz.sum()
        if abs(0.1858 - y) < 0.001:
            return 5500
        n = (x - 0.3320) / (0.1858 - y)
        cct = ((449*n + 3525)*n + 6823.3)*n + 5520.33
        return round(cct) if 1800 <= cct <= 18000 else 5500
    except (np.linalg.LinAlgError, TypeError, ValueError):
        return 5500


def _raster(source, limits):
    formats = ['JPEG', 'PNG', 'TIFF']
    if 'HEIF' in Image.OPEN:
        formats.append('HEIF')
    with Image.open(source, formats=formats) as original:
        _size(*original.size, *limits)
        image = ImageOps.exif_transpose(original)
        full = image.size
        if 'A' in image.getbands() or 'transparency' in image.info:
            rgba = image.convert('RGBA')
            image = Image.new('RGB', full, 'white')
            image.paste(rgba, mask=rgba.getchannel('A'))
        elif image.mode not in ('CMYK', 'RGB', 'L', 'LAB'):
            image = image.convert('RGB')
        profile = original.info.get('icc_profile')
        if profile:
            try:
                image = ImageCms.profileToProfile(image, BytesIO(profile), _SRGB, outputMode='RGB')
            except (ImageCms.PyCMSError, OSError, ValueError):
                pass  # A malformed embedded profile cannot supply a transform.
        if image.mode != 'RGB':
            image = image.convert('RGB')
        target = _size(*full, *limits)
        if image.size != target:
            image = image.resize(target, Image.Resampling.LANCZOS)
        return image, full, 5500


def _raf(path, limits, thumb):
    # Reject a truncated sensor block even when its preview still decodes.
    with path.open('rb') as stream:
        header = stream.read(108)
        if len(header) != 108 or not header.startswith(b'FUJIFILMCCD-RAW '):
            raise DevelopError(*_BAD_RAW)
        size = stream.seek(0, 2)
        start, length = struct.unpack_from('>II', header, 100)
        if start < 108 or not length or start + length > size:
            raise DevelopError(*_BAD_RAW)
        if thumb:
            pos, count = struct.unpack_from('>II', header, 84)
            if 108 <= pos and 0 < count < 32_000_000 and pos + count <= size:
                stream.seek(pos)
                try:
                    return _raster(BytesIO(stream.read(count)), limits)
                except (DevelopError, ValueError, OSError):
                    pass
        stream.seek(0)
        # The stream API also handles Windows paths outside the system code page.
        with rawpy.imread(stream) as raw:
            width, height = raw.sizes.width, raw.sizes.height
            # X-T3 X-Trans files expose a narrow sensor border in LibRaw.
            if (width, height) == (6246, 4170):
                width, height = 6240, 4160
            full = (height, width) if raw.sizes.flip in (5, 6) else (width, height)
            target = _size(*full, *limits)
            half = max(target) * 2 <= max(full)
            neutral = _temperature(raw)
            rgb = raw.postprocess(use_camera_wb=True, half_size=half, output_bps=8,
                                  output_color=rawpy.ColorSpace.sRGB, gamma=(2.4, 12.92))
    image = Image.fromarray(rgb)
    del rgb
    visible = tuple((dim + 1) // 2 for dim in full) if half else full
    if visible != image.size and all(a >= b for a, b in zip(image.size, visible)):
        left, top = ((a-b)//2 for a, b in zip(image.size, visible))
        image = image.crop((left, top, left + visible[0], top + visible[1]))
    if target != image.size:
        image = image.resize(target, Image.Resampling.LANCZOS)
    return image, full, neutral


def _load(path, edge, max_width=0, max_height=0, thumb=False):
    suffix = path.suffix.lower()
    limits = (edge, max_width, max_height)
    try:
        if suffix == '.raf':
            return _raf(path, limits, thumb)
        if suffix in ('.heic', '.heif'):
            try:
                from pillow_heif import register_heif_opener
            except ImportError as exc:
                raise DevelopError('此版本未安装 HEIF 解码组件。', 'HEIF decoding is unavailable.') from exc
            register_heif_opener()
        elif suffix not in ('.jpg', '.jpeg', '.tif', '.tiff', '.png'):
            raise DevelopError('不支持此图像格式。', 'Unsupported image format.')
        return _raster(path, limits)
    except (OSError, ValueError, SyntaxError, RuntimeError, rawpy.LibRawError, Image.DecompressionBombError) as exc:
        if suffix == '.raf':
            raise DevelopError(*_BAD_RAW) from exc
        raise DevelopError('无法解码照片，请检查文件是否完整。', 'Could not decode the photo. Check its contents.') from exc


# Saturation, contrast, toe and RGB lift, shared with App/Develop.swift.
_COLOR = {
    'Classic Chrome': (0.80, 1.10, .022, (-.011, .006, .020)),
    'Classic Neg.': (0.87, 1.22, .012, (0, 0, 0)),
    'Nostalgic Neg.': (0.98, 1.055, .026, (0, 0, 0)),
    'Reala Ace': (.985, 1.085, .006, (0, 0, 0)),
    'Provia': (1.025, 1.025, 0, (0, 0, 0)),
    'Velvia': (1.31, 1.18, 0, (0, .006, -.009)),
    'Forte Chrome': (1.39, 1.235, 0, (.014, .001, -.006)),
    'Astia': (1.08, .97, .009, (.017, .002, -.008)),
    'PRO Neg. Hi': (.96, 1.09, 0, (.008, -.003, -.003)),
    'PRO Neg. Std': (.90, .94, .015, (.009, .003, -.006)),
    'Eterna': (.70, .86, .037, (-.009, .004, .009)),
    'Eterna Bleach Bypass': (.50, 1.28, .007, (-.009, .005, .008)),
}
_MONO = {'Acros', 'Monochrome', 'Sepia'}
_WEIGHTS = {'R': (.57, .39, .04), 'G': (.13, .79, .08), 'Ye': (.38, .57, .05)}
_WB = {'Daylight': (5300, 0), 'Shade': (7600, 0), 'Incandescent': (2950, 0),
       'Underwater': (7700, .049), 'Fluorescent 1': (6400, .029),
       'Fluorescent 2': (4850, .042), 'Fluorescent 3': (3900, .034)}


def _num(settings, key):
    try:
        value = float(settings.get(key, 0))
        return max(-9, min(9, value)) if math.isfinite(value) else 0
    except (TypeError, ValueError):
        return 0


def _strength(setting):
    return {'Strong': 1, 'Weak': .52}.get(setting, 0)


def _gains(s, neutral):
    wb = s.get('whiteBalance', '')
    target, magenta = _WB.get(wb, (neutral, 0))
    if wb == 'Auto Ambience Priority':
        target += (5500-neutral)*.35
    elif wb == 'Auto White Priority':
        target = max(2000, neutral+(neutral-5500)*.12)
    elif wb.endswith('K') and wb[:-1].isdigit() and 2000 <= int(wb[:-1]) <= 12000:
        target = int(wb[:-1])
    warm = max(-.30, min(.30, (1/neutral-1/target)*1250))
    shift = np.array([warm+.023*_num(s, 'wbRed')+magenta, -magenta,
                      -warm*1.17+.024*_num(s, 'wbBlue')+magenta], dtype=np.float32)
    return 1 + shift - .7*(shift @ np.array([.24, .66, .10], dtype=np.float32))


@lru_cache(maxsize=4)
def _cube(parameters, neutral):
    # Pillow traverses a flattened 3D cube with red as its fastest axis.
    s = dict(parameters)
    name = s.get('filmSimulation', '')
    family, _, modifier = name.partition('+')
    mono = family in _MONO
    if name not in _COLOR and not (mono and (not modifier or modifier in _WEIGHTS)):
        raise DevelopError('无法识别配方中的胶片模拟。', 'Unknown film simulation in this recipe.')
    sat, slope, toe, tint = _COLOR.get(name, (1, 1, 0, (0, 0, 0)))
    weights = (.24, .66, .10)
    if family == 'Acros':
        slope, toe, weights = 1.145, .008, (.30, .59, .11)
    weights = _WEIGHTS.get(modifier, weights)
    rgb = np.indices((33, 33, 33), dtype=np.float32)[::-1].reshape(3, -1).T / 32
    rgb *= _gains(s, neutral)
    y = np.clip((rgb*np.array(weights, dtype=np.float32)).sum(axis=1, keepdims=True), 0, 1)
    dark = 1-y
    mid = 4*y*dark
    dr = {'DR200': .045, 'DR400': .084, 'DR-Auto': .020}.get(s.get('dynamicRange'), 0)
    dr = {'Strong': .165, 'Weak': .095, 'Auto': .115}.get(s.get('dynamicRangePriority'), dr)
    if s.get('areaOptimalDRNight') == 'On':
        dr += .36
    elif s.get('areaOptimalDR') == 'On':
        dr += .22
    level = y + (slope-1)*(y-.5)*mid + toe*dark**2 + dr*mid*(.35-y)
    level += (_num(s, 'highlight')*.029*y**2 - _num(s, 'shadow')*.033*dark**2)*mid*1.52
    if mono:
        warm = .155 if name == 'Sepia' else _num(s, 'monochromaticColor')*.014
        toning = np.array([.67, .08, -.88])*warm + np.array([.65, -.34, .65])*_num(s, 'monochromaticMG')*.014
        pixels = level + toning*mid
    else:
        chroma = rgb-y
        red, green, blue = np.maximum(0, chroma).T
        pixels = level + chroma*sat*(1+_num(s, 'color')*.079)
        pixels += tint*np.minimum(1, mid+.9*dark**2)
        if name == 'Classic Chrome':
            pixels[:, 1] += blue*.11
            pixels[:, 0] += green*.08
            pixels[:, 2] -= red*.09
        elif name in ('Velvia', 'Forte Chrome'):
            pixels[:, 1] += green*.065
            pixels[:, 2] += blue*.04
        elif name == 'Classic Neg.':
            pixels += (-.042, .026, .016)*(mid*dark) + (.044, -.012, -.023)*(mid*y)
            pixels[:, 2] += green*.12
        elif name == 'Nostalgic Neg.':
            pixels += (.071, .013, -.074)*(mid*y) + chroma*(.12*dark)
        elif name == 'Reala Ace':
            pixels -= chroma*(.09*y**2)
            pixels[:, 1] += blue*.04
        elif name == 'Eterna Bleach Bypass':
            pixels -= chroma*(.17*dark**2)
        pixels *= 1-_strength(s.get('colorChrome'))*.16*np.ptp(rgb, axis=1, keepdims=True)**2
        excess = np.maximum(0, rgb[:, 2]-.45*rgb[:, 0]-.55*rgb[:, 1])
        pixels *= 1-_strength(s.get('colorChromeBlue'))*.25*excess[:, None]
    table = np.ascontiguousarray(np.clip(pixels, 0, 1), dtype=np.float32)
    return ImageFilter.Color3DLUT(33, table)


def _grain(image, amount, scale):
    # A repeatable monochrome grain tile keeps memory bounded on large RAFs.
    rng = np.random.default_rng(8031)
    noise = rng.random((2, 384, 384), dtype=np.float32).mean(axis=0)
    tile = Image.fromarray(np.rint(255*(.5 + (noise-.5)*amount)).astype('uint8'))
    span = round(384*scale)
    tile = tile.resize((span, span), Image.Resampling.BILINEAR).convert('RGB')
    for y in range(0, image.height, span):
        for x in range(0, image.width, span):
            box = (x, y, x+span, y+span)
            image.paste(ImageChops.overlay(image.crop(box), tile), (x, y))


def _grade(frame, settings, neutral):
    scale = max(.6, min(2.5, max(frame.size)/3100))
    denoise = _num(settings, 'noiseReduction')
    sharpness = _num(settings, 'sharpness')
    clarity = _num(settings, 'clarity')
    strength = _strength(settings.get('grain'))
    if denoise > -4:
        smooth = frame.filter(ImageFilter.GaussianBlur(max(.6, scale*.65)))
        frame = Image.blend(frame, smooth, (denoise+4)*.05)
        del smooth
    if sharpness > 0:
        frame = frame.filter(ImageFilter.UnsharpMask(scale, round(22*sharpness), 0))
    elif sharpness < 0:
        frame = frame.filter(ImageFilter.GaussianBlur(-sharpness*.18*scale))
    if clarity > 0:
        frame = frame.filter(ImageFilter.UnsharpMask(12*scale, round(clarity*9.5), 0))
    elif clarity < 0:
        frame = Image.blend(frame, frame.filter(ImageFilter.GaussianBlur(12*scale)), -clarity*.058)
    result = frame.filter(_cube(tuple(sorted(settings.items())), neutral))
    if strength:
        _grain(result, strength*.175, max(1, scale)*(1.85 if settings.get('grainSize') == 'Large' else 1))
    return result


def _encode(image, quality):
    out = BytesIO()
    try:
        image.save(out, format='JPEG', quality=quality, icc_profile=_ICC, subsampling=0 if quality >= 90 else 2)
    except (OSError, ValueError) as exc:
        raise DevelopError('无法生成 JPEG，请降低导出尺寸后重试。', 'Cannot encode JPEG. Try a smaller size.') from exc
    return out.getvalue()


def _base64(image, quality):
    return b64encode(_encode(image, quality)).decode('ascii')


@lru_cache(maxsize=1)
def _preview_frame(path, edge, mtime_ns, length):
    frame, size, neutral = _load(path, edge)
    return frame, size, neutral, _base64(frame, 94)


def clear():
    """Release the last preview frame when photos are removed."""
    _preview_frame.cache_clear()
    _cube.cache_clear()


def thumbnail(path, edge=256):
    """Return a JPEG thumbnail as base64 text."""
    _validate(edge)
    if not edge:
        raise DevelopError(*_BAD_SIZE)
    image, _, _ = _load(Path(path), edge, thumb=True)
    return _base64(image, 84)


def preview(path, settings, edge=2000):
    """Return the oriented source dimensions and a pair of base64 JPEGs."""
    _validate(edge)
    if not edge:
        raise DevelopError(*_BAD_SIZE)
    path = Path(path)
    try:
        stat = path.stat()
    except OSError as exc:
        raise DevelopError('无法读取文件，请确认照片仍在原位置。', 'Cannot read the source photo.') from exc
    image, (width, height), neutral, original = _preview_frame(path, edge, stat.st_mtime_ns, stat.st_size)
    processed = _base64(_grade(image, settings, neutral), 94)
    return dict(width=width, height=height, original=original, processed=processed)


def jpeg(path, settings, edge=0, quality=92, maxWidth=0, maxHeight=0):
    """Return sRGB JPEG bytes. The caller chooses a collision-safe output path."""
    _validate(edge, maxWidth, maxHeight, quality)
    image, _, neutral = _load(Path(path), edge, maxWidth, maxHeight)
    return _encode(_grade(image, settings, neutral), quality)
