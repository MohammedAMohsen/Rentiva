"""Cut the background out of one photo, in a process of its own.

The model needs about 800 MB. A separate process gives all of it back when it ends, and
a crash or a kill here never touches the worker. It loads no Django and no settings.

Usage: python -m apps.files.cutout_process MODEL.onnx SOURCE.png RESULT.png [WORKER_PID]
Colours stay as photographed. Items are scaled to a similar visible area, not a similar width.
"""

import ctypes
import json
import os
import signal
import sys
from pathlib import Path

LIBRARY_MISSING, MODEL_UNREADABLE, NOTHING_FOUND = 3, 4, 5
WIDTH, HEIGHT = 1200, 900
VISIBLE_AREA = 0.30 * WIDTH * HEIGHT
MAX_WIDTH, MAX_HEIGHT = 0.86 * WIDTH, 0.80 * HEIGHT
MODEL_SIDE = 1024
PR_SET_PDEATHSIG = 1  # From <linux/prctl.h>.


def yield_to_other_programs():
    os.nice(10)
    # The database frees the "one at a time" lock when the worker dies, so this process
    # must end with it. Otherwise the next worker would start a second model beside it.
    try:
        ctypes.CDLL(None).prctl(PR_SET_PDEATHSIG, signal.SIGKILL)
    except (OSError, AttributeError):
        pass  # Not Linux: the time limit still ends it.
    # If memory runs out, the kernel stops this process and not the database.
    try:
        Path("/proc/self/oom_score_adj").write_text("1000")
    except OSError:
        pass


def load_model(path):
    import onnxruntime

    options = onnxruntime.SessionOptions()
    # Halves the peak: measured 800 MB instead of 1572.
    options.enable_cpu_mem_arena = False
    return onnxruntime.InferenceSession(path, options, providers=["CPUExecutionProvider"])


def cut_out(session, image):
    """Return the photo with its background transparent, or None when no item stands out."""
    import numpy as np
    from PIL import Image

    pixels = np.asarray(
        image.resize((MODEL_SIDE, MODEL_SIDE), Image.Resampling.LANCZOS), dtype=np.float32
    )
    tensor = (pixels / max(pixels.max(), 1) - 0.5).transpose(2, 0, 1)[None]
    mask = session.run(None, {session.get_inputs()[0].name: tensor})[0][0, 0]
    if mask.max() - mask.min() < 0.1:
        return None
    mask = (mask - mask.min()) / (mask.max() - mask.min())
    # Drop the faint haze around the item and firm up its edge.
    mask = np.clip((mask - 0.12) / 0.80, 0, 1)
    if not 0.005 < (mask > 0.5).mean() < 0.97:
        return None
    alpha = Image.fromarray((mask * 255).astype("uint8"))
    result = image.convert("RGBA")
    result.putalpha(alpha.resize(image.size, Image.Resampling.LANCZOS))
    return result


def place(item):
    """Centre the item on the 1200x900 transparent canvas every cutout shares."""
    from PIL import Image

    alpha = item.getchannel("A")
    item = item.crop(alpha.point(lambda value: 255 if value > 40 else 0).getbbox())
    area = sum(item.getchannel("A").histogram()[129:])
    scale = min((VISIBLE_AREA / area) ** 0.5, MAX_WIDTH / item.width, MAX_HEIGHT / item.height)
    size = max(1, round(item.width * scale)), max(1, round(item.height * scale))
    item = item.resize(size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (WIDTH, HEIGHT))
    canvas.alpha_composite(item, ((WIDTH - item.width) // 2, (HEIGHT - item.height) // 2))
    return canvas


def measure(canvas):
    """Return the see-through share inside the item, and its half-transparent share."""
    import numpy as np
    from PIL import Image, ImageDraw

    alpha = np.asarray(canvas.getchannel("A").resize((WIDTH // 2, HEIGHT // 2)))
    # Fill from outside: what stays white afterwards is enclosed by the item.
    outline = Image.new("L", (WIDTH // 2 + 2, HEIGHT // 2 + 2), 255)
    outline.paste(Image.fromarray(np.where(alpha >= 160, 0, 255).astype("uint8")), (1, 1))
    ImageDraw.floodfill(outline, (0, 0), 128)
    filled = np.asarray(outline)[1:-1, 1:-1]
    holes = int((filled == 255).sum())
    silhouette = max(1, holes + int((filled == 0).sum()))
    soft = int(((alpha > 25) & (alpha < 200)).sum())
    return round(100 * holes / silhouette, 2), round(100 * soft / silhouette, 2)


def main(model, source, result, worker=None):
    yield_to_other_programs()
    if worker and os.getppid() != int(worker):
        return 1  # The worker died while this process was starting.
    from PIL import Image

    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
    except ImportError:
        return LIBRARY_MISSING
    try:
        session = load_model(model)
    except Exception as error:  # onnxruntime raises its own unrelated types
        print(type(error).__name__, file=sys.stderr)
        return MODEL_UNREADABLE
    with Image.open(source) as image:
        cutout = cut_out(session, image.convert("RGB"))
    if cutout is None:
        return NOTHING_FOUND
    canvas = place(cutout)
    canvas.save(result, compress_level=1)
    holes, soft_edges = measure(canvas)
    print(json.dumps({"holes": holes, "soft_edges": soft_edges}))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
