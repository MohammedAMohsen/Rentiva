"""Cut the background out of equipment photos and place each item on a 1200x900 transparent canvas.

Usage: python demo/prepare_images.py isnet-general-use.onnx SOURCE_DIR OUTPUT_DIR [--solid]
--solid closes see-through gaps inside the item. Use it only for items without real openings.
Run it from a separate environment with onnxruntime, numpy and Pillow. The model comes from the
rembg project releases. Neither is a backend dependency: only the finished images are committed.
Colours are left as photographed. Items are scaled to a similar visible area, not a similar width.
"""
import sys
from pathlib import Path

import numpy as np
import onnxruntime
from PIL import Image, ImageDraw

W, H = 1200, 900
FORMATS = {".jpg", ".jpeg", ".png", ".webp"}
VISIBLE_AREA = 0.30 * W * H
MAX_W, MAX_H = 0.86 * W, 0.80 * H


def cut_out(session, image):
    size = 1024
    pixels = np.asarray(image.resize((size, size), Image.LANCZOS), dtype=np.float32)
    tensor = (pixels / max(pixels.max(), 1) - 0.5).transpose(2, 0, 1)[None]
    mask = session.run(None, {session.get_inputs()[0].name: tensor})[0][0, 0]
    mask = (mask - mask.min()) / (mask.max() - mask.min())
    # Drop the faint haze around the item and firm up its edge.
    mask = np.clip((mask - 0.12) / 0.80, 0, 1)
    result = image.convert("RGBA")
    result.putalpha(Image.fromarray((mask * 255).astype("uint8")).resize(image.size, Image.LANCZOS))
    return result


def close_gaps(item):
    alpha = np.asarray(item.getchannel("A"))
    empty = np.where(alpha > 128, 0, 255).astype("uint8")
    # Flood from a one pixel border: empty areas it cannot reach are gaps inside the item.
    flooded = Image.fromarray(np.pad(empty, 1, constant_values=255)).copy()
    ImageDraw.floodfill(flooded, (0, 0), 128)
    gaps = np.asarray(flooded)[1:-1, 1:-1] == 255
    item.putalpha(Image.fromarray(np.where(gaps, 255, alpha).astype("uint8")))
    return item


def place(item):
    alpha = item.getchannel("A")
    item = item.crop(alpha.point(lambda v: 255 if v > 40 else 0).getbbox())
    area = (np.asarray(item.getchannel("A")) > 128).sum()
    scale = min((VISIBLE_AREA / area) ** 0.5, MAX_W / item.width, MAX_H / item.height)
    item = item.resize((round(item.width * scale), round(item.height * scale)), Image.LANCZOS)
    canvas = Image.new("RGBA", (W, H))
    canvas.alpha_composite(item, ((W - item.width) // 2, (H - item.height) // 2))
    return canvas


if __name__ == "__main__":
    model, source, output = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    output.mkdir(parents=True, exist_ok=True)
    session = onnxruntime.InferenceSession(model, providers=["CPUExecutionProvider"])
    for path in sorted(p for p in source.iterdir() if p.suffix.lower() in FORMATS):
        item = cut_out(session, Image.open(path).convert("RGB"))
        if "--solid" in sys.argv[4:]:
            item = close_gaps(item)
        place(item).save(output / f"{path.stem}.webp", quality=88)
        print(path.stem)
