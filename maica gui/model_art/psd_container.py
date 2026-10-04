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


def encode_psd(image: QImage, name: str) -> bytes:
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
    record += b'8BIMnorm' + bytes([255, 0, 0, 0])
    record += _pack('I', len(extra)) + extra
    # Negative layer count declares the merged image's alpha channel.
    layer_info = _pack('h', -1) + record
    layer_info += b''.join(_pack('H', 0) + channel for channel in channels)
    layer_info += b'\x00' * (len(layer_info) % 2)
    layers = _pack('I', len(layer_info)) + layer_info + _pack('I', 0)
    resolution = _pack('IHHIHH', 72 << 16, 1, 1, 72 << 16, 1, 1)
    # An explicit resolution resource also avoids Cubism's empty-resource issue.
    resources = b'8BIM' + _pack('H', 1005) + b'\x00\x00'
    resources += _pack('I', len(resolution)) + resolution
    header = _pack('4sH6sHIIHH', b'8BPS', 1, b'\x00' * 6, 4, height, width, 8, 3)
    output = header + _pack('I', 0) + _pack('I', len(resources)) + resources
    output += _pack('I', len(layers)) + layers
    return output + _pack('H', 0) + b''.join(channels)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    image = QImage(str(args.source))
    data = encode_psd(image, args.source.stem)
    with args.output.open('xb') as stream:
        stream.write(data)
    print(f'Created one unchanged RGBA layer: {image.width()}x{image.height()}')
    print(args.output)


if __name__ == '__main__':
    main()
