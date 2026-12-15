"""Strip metadata from a JPEG and read its size, with no image library.

The browser already resizes the photo and re-encodes it as a JPEG (which drops
EXIF), but the server can't trust the browser. This removes every APPn segment
except APP0 (JFIF) and all comments, so GPS and camera data never reach S3's
cleaned copy, Bedrock, or a landscaper's inbox.
"""


class BadImage(ValueError):
    pass


SOF_MARKERS = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def clean_jpeg(data):
    """Return (clean_bytes, width, height). Raise BadImage if it isn't a JPEG."""
    if len(data) < 4 or data[0:2] != b"\xff\xd8":
        raise BadImage("not a JPEG")
    out = bytearray(b"\xff\xd8")
    width = height = None
    i = 2
    n = len(data)
    while i < n:
        if data[i] != 0xFF:
            raise BadImage("corrupt JPEG")
        while i < n and data[i] == 0xFF:  # fill bytes
            i += 1
        if i >= n:
            raise BadImage("truncated JPEG")
        marker = data[i]
        i += 1
        if marker == 0xD9:  # end of image
            out += b"\xff\xd9"
            break
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:  # no length
            out += bytes([0xFF, marker])
            continue
        if i + 2 > n:
            raise BadImage("truncated JPEG")
        length = (data[i] << 8) | data[i + 1]
        if length < 2 or i + length > n:
            raise BadImage("bad segment length")
        segment = data[i: i + length]
        if marker in SOF_MARKERS and length >= 7:
            height = (segment[3] << 8) | segment[4]
            width = (segment[5] << 8) | segment[6]
        keep = not (0xE1 <= marker <= 0xEF or marker == 0xFE)
        if keep:
            out += bytes([0xFF, marker]) + segment
        i += length
        if marker == 0xDA:  # start of scan: the rest is image data
            out += data[i:]
            break
    if not width or not height:
        raise BadImage("no image size found")
    return bytes(out), width, height
