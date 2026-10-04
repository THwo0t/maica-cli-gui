"""Wrap an unchanged PNG in a named PSD layer for official Cubism import.

This is lossless file-format conversion, not image editing or Live2D rigging.
PSD structure follows Adobe's public Photoshop File Formats Specification.
"""

import argparse
from pathlib import Path
import struct

from PySide6.QtGui import QImage


def _pack(fmt, *values):
    return struct.pack('>' + fmt, *values)


def _layer(image: QImage, name: str, *, hidden: bool = False):
    if image.isNull():
        raise ValueError('Invalid source image')
    name_bytes = name.encode('ascii')
    if not name_bytes or len(name_bytes) > 255:
        raise ValueError('Layer name must contain 1-255 ASCII characters')
    rgba = image.convertToFormat(QImage.Format.Format_RGBA8888)
    width, height = rgba.width(), rgba.height()
    if not 1 <= width <= 30000 or not 1 <= height <= 30000:
        raise ValueError('Canvas exceeds PSD format limits')
    pixels = bytes(rgba.constBits())
    if len(pixels) != width * height * 4:
        raise ValueError('Unexpected RGBA row padding')
    channels = [pixels[index::4] for index in range(4)]
    pascal_name = bytes([len(name_bytes)]) + name_bytes
    pascal_name += b'\x00' * (-len(pascal_name) % 4)
    extra = _pack('II', 0, 0) + pascal_name
    record = _pack('iiiiH', 0, 0, height, width, 4)
    for channel in (0, 1, 2, -1):
        record += _pack('hI', channel, width * height + 2)
    record += b'8BIMnorm' + bytes([255, 0, 2 if hidden else 0, 0])
    record += _pack('I', len(extra)) + extra
    return width, height, record, channels


def _document(width: int, height: int, layer_info: bytes, merged: bytes) -> bytes:
    if not 1 <= width <= 30000 or not 1 <= height <= 30000:
        raise ValueError('Canvas exceeds PSD format limits')
    layer_info += b'\x00' * (len(layer_info) % 2)
    layers = _pack('I', len(layer_info)) + layer_info + _pack('I', 0)
    resolution = _pack('IHHIHH', 72 << 16, 1, 1, 72 << 16, 1, 1)
    # An explicit resolution resource also avoids Cubism's empty-resource issue.
    resources = b'8BIM' + _pack('H', 1005) + b'\x00\x00'
    resources += _pack('I', len(resolution)) + resolution
    header = _pack('4sH6sHIIHH', b'8BPS', 1, b'\x00' * 6, 4, height, width, 8, 3)
    output = header + _pack('I', 0) + _pack('I', len(resources)) + resources
    return output + _pack('I', len(layers)) + layers + _pack('H', 0) + merged


def encode_psd(image: QImage, name: str) -> bytes:
    width, height, record, channels = _layer(image, name)
    # Negative layer count declares the merged image's alpha channel.
    layer_info = _pack('h', -1) + record
    layer_info += b''.join(_pack('H', 0) + channel for channel in channels)
    return _document(width, height, layer_info, b''.join(channels))


def encode_parts_psd(parts: list[tuple[QImage, str]], width: int, height: int) -> bytes:
    """Place unchanged, hidden source layers on a common authoring canvas.

    The merged preview is transparent because every source layer is hidden.
    This is a parts container, not an aligned or flattened character.
    """
    if not parts or len(parts) > 100:
        raise ValueError('Parts container requires 1-100 layers')
    if not 1 <= width <= 30000 or not 1 <= height <= 30000:
        raise ValueError('Canvas exceeds PSD format limits')
    records, channel_data, names = [], [], set()
    for image, name in parts:
        w, h, record, channels = _layer(image, name, hidden=True)
        if name in names:
            raise ValueError('Duplicate source layer name')
        names.add(name)
        if w > width or h > height:
            raise ValueError('Source layer does not fit the canvas')
        records.append(record)
        channel_data.append(b''.join(_pack('H', 0) + channel for channel in channels))
    layer_info = _pack('h', -len(parts)) + b''.join(records) + b''.join(channel_data)
    return _document(width, height, layer_info, bytes(width * height * 4))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--parts', action='store_true',
                        help='Convert a directory of PNGs to hidden, unchanged source layers')
    parser.add_argument('--canvas', nargs=2, type=int, default=(2304, 3456),
                        metavar=('WIDTH', 'HEIGHT'))
    args = parser.parse_args()
    if args.parts:
        sources = sorted(args.source.glob('*.png'))
        data = encode_parts_psd([(QImage(str(p)), p.stem) for p in sources], *args.canvas)
        description = f'Created {len(sources)} unchanged, hidden source layers; alignment still required'
    else:
        image = QImage(str(args.source))
        data = encode_psd(image, args.source.stem)
        description = f'Created one unchanged RGBA layer: {image.width()}x{image.height()}'
    with args.output.open('xb') as stream:
        stream.write(data)
    print(description)
    print(args.output)


if __name__ == '__main__':
    main()
