"""Disposable, offline rasterizer and OCR. stdin bytes, stdout JSON."""

import array
import base64
import io
import json
import sys
from contextlib import redirect_stdout

from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 12_000_000


def _scale_16bit(frame, trns):
    if frame.mode == "I":
        lo, hi = frame.getextrema()
        if lo < 0 or hi > 65535:
            raise ValueError
    scaled = frame.point(lambda p: p * (255 / 65535), "L").convert("RGBA")
    if isinstance(trns, int):
        if frame.mode == "I":
            vals = array.array("i")
            vals.frombytes(frame.tobytes())
        else:
            vals = array.array("H")
            vals.frombytes(frame.tobytes())
            if (frame.mode == "I;16B" and sys.byteorder == "little") or (
                frame.mode == "I;16L" and sys.byteorder == "big"
            ):
                vals.byteswap()
        alpha = bytes(0 if v == trns else 255 for v in vals)
        scaled.putalpha(Image.frombytes("L", frame.size, alpha))
    return scaled


def pages(raw):
    if raw.startswith(b"%PDF-"):
        import pypdfium2 as pdf

        doc = pdf.PdfDocument(raw)
        if not 1 <= len(doc) <= 3:
            raise ValueError
        for page in doc:
            w, h = page.get_size()
            if min(w, h) < 40 or max(w, h) > 3200 or max(w, h) > 6 * min(w, h):
                raise ValueError
            bitmap = page.render(scale=min(2.5, 1800 / max(w, h)))
            yield bitmap.to_pil().convert("RGB")
            bitmap.close()
            page.close()
        doc.close()
    else:
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG")) as img:
            w, h = img.size
            if (
                w * h > Image.MAX_IMAGE_PIXELS
                or getattr(img, "n_frames", 1) != 1
                or min(w, h) < 40
                or max(w, h) > 6 * min(w, h)
            ):
                raise ValueError
            frame = ImageOps.exif_transpose(img)
            if frame.mode.startswith("I;16") or frame.mode == "I":
                # Direct RGBA conversion clamps 16-bit values >= 255 to white; scale cleanly.
                frame = _scale_16bit(frame, img.info.get("transparency"))
            else:
                frame = frame.convert("RGBA")
            white = Image.new("RGB", frame.size, "white")
            white.paste(frame, mask=frame.getchannel("A"))
            white.thumbnail((1800, 1800))
            yield white


def recognize(images):
    import cv2
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR

    cv2.setNumThreads(1)
    engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    previews, lines = [], []
    for image in images:
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        previews.append(base64.b64encode(buf.getvalue()).decode("ascii"))
        boxes, _ = engine(np.asarray(image)[:, :, ::-1].copy(), use_cls=False)
        tokens = []
        for box, text, score in boxes or []:
            ys = [p[1] for p in box]
            tokens.append(
                (sum(ys) / 4, min(p[0] for p in box), max(ys) - min(ys), text, float(score))
            )
        rows = []
        for y, x, h, text, score in sorted(tokens):
            if not rows or abs(rows[-1][0] - y) > 0.48 * h:
                rows.append((y, []))
            rows[-1][1].append((x, text, score))
        for _, row in rows:
            lines.append([" ".join(t[1] for t in sorted(row)), min(t[2] for t in row)])
    return dict(lines=lines, previews=previews)


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        try:
            images = list(pages(sys.stdin.buffer.read()))
        except Exception:
            sys.exit(2)
        result = recognize(images)
    print(json.dumps(result))
