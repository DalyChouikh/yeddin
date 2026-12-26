import base64
import io
import sys
from pathlib import Path

from PIL import Image

for p in sorted(Path(sys.argv[1]).glob("*.png")):
    im = Image.open(p).convert("RGB")
    im = im.resize((im.width // 2, im.height // 2))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=45)
    t = base64.b64encode(b.getvalue()).decode()
    print(f"PICTURE {p.stem} {im.size} {len(t)}")
    for i in range(0, len(t), 180):
        print("#" + t[i : i + 180])
    print("END")
