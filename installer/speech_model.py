"""Downloads the speech models into a folder, and puts them where Yeddin looks for them on this computer.

python installer/speech_model.py FOLDER
"""

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yeddin.bootstrap import build_speech
from yeddin.core.paths import models_dir
from yeddin.infrastructure.model_store import ensure_model

for model in build_speech().values():
    kept, target = ensure_model(model.file, Path(sys.argv[1])), models_dir() / model.file.filename
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(kept, target)
