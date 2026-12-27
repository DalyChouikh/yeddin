"""The real speech model, 671 MB: only where YEDDIN_SPEECH_MODELS names the folder that keeps it."""

import os
import wave
from pathlib import Path

import numpy as np
import pytest

from yeddin.infrastructure import parakeet
from yeddin.infrastructure.model_store import PARAKEET, ModelAsset, ensure_model, ensure_models
from yeddin.infrastructure.parakeet import ParakeetTranscriber


def test_only_letters_of_english_and_french(tmp_path):
    syllables = ["▁the", "É", "œ", "ст", "Ω", "ł", "7", "<blk>"]
    (tmp_path / "tokens.txt").write_text(
        "".join(f"{syllable} {number}\n" for number, syllable in enumerate(syllables)), encoding="utf-8"
    )
    scores = np.linspace(-1, 1, len(syllables) + 5, dtype="<f4")  # the last ones aren't syllables
    before, after = b"\1" * parakeet._SCORES_AT, b"\2" * 100
    (tmp_path / "joiner.int8.onnx").write_bytes(before + scores.tobytes() + after)
    changed = parakeet._keep_to_letters(tmp_path).read_bytes()
    scores[[3, 4, 5]] = parakeet._NEVER
    assert changed == before + scores.tobytes() + after


KEPT = os.environ.get("YEDDIN_SPEECH_MODELS")
#: Comes with the model.
SENTENCE = ModelAsset(
    "a spoken sentence",
    PARAKEET[0].url.replace("tokens.txt", "test_wavs/en.wav"),
    "148b936b43ce7c546a866e64da059f0458aee2d65e617f16e9d94f06e8d99ed6",
    "en.wav",
)


@pytest.mark.skipif(not KEPT, reason="no folder for the speech model")
def test_a_spoken_sentence_becomes_text():
    kept = Path(KEPT)
    ensure_models(PARAKEET, kept, lambda done, total: None)
    # Many people's folders have their name in it, and sherpa-onnx is written in C++.
    folder = kept / "Zoé تونس"
    folder.mkdir(exist_ok=True)
    for asset in PARAKEET:
        source = kept / asset.filename
        if not (folder / source.name).exists():
            os.link(source, folder / source.name)
    with wave.open(str(ensure_model(SENTENCE, kept))) as file:
        rate = file.getframerate()
        sound = np.frombuffer(file.readframes(file.getnframes()), np.int16).astype(np.float32) / 32768
    at = np.arange(0, len(sound), rate / 16_000)
    speech = np.interp(at, np.arange(len(sound)), sound).astype(np.float32)
    transcriber = ParakeetTranscriber(folder)
    text = transcriber.read(speech, "en")
    transcriber.close()
    assert text == "Ask not what your country can do for you. Ask what you can do for your country."
    assert transcriber.read(speech, "en") == ""
