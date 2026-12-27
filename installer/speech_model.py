"""Downloads the speech models into a folder, and puts them where Yeddin looks for them on this computer.

python installer/speech_model.py FOLDER
"""

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yeddin.core.paths import models_dir
from yeddin.infrastructure.model_store import NEMOTRON, PARAKEET, ensure_models

kept = Path(sys.argv[1])
ensure_models(PARAKEET + NEMOTRON, kept, lambda done, total: None)
for asset in PARAKEET + NEMOTRON:
    target = models_dir() / asset.filename
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(kept / asset.filename, target)
