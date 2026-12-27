"""The real speech models, 672 and 682 MB: only where YEDDIN_SPEECH_MODELS names the folder that keeps them."""

import json
import os
import subprocess
import sys
import warnings
import wave
from pathlib import Path

import numpy as np
import pytest

from yeddin.infrastructure import speech_engine
from yeddin.infrastructure.model_store import NEMOTRON, PARAKEET, ModelAsset, ensure_model, ensure_models
from yeddin.infrastructure.nemotron import NemotronTranscriber
from yeddin.infrastructure.parakeet import ParakeetTranscriber


def test_only_letters_of_the_languages_in_use(tmp_path):
    syllables = ["▁the", "É", "œ", "ст", "Ω", "ł", "7", "<blk>"]
    (tmp_path / "tokens.txt").write_text(
        "".join(f"{syllable} {number}\n" for number, syllable in enumerate(syllables)), encoding="utf-8"
    )
    scores = np.linspace(-1, 1, len(syllables) + 5, dtype="<f4")  # the last ones aren't syllables
    before, after = b"\1" * speech_engine._SCORES_AT, b"\2" * 100
    (tmp_path / "joiner.int8.onnx").write_bytes(before + scores.tobytes() + after)
    changed = speech_engine.keep_to_letters(tmp_path, frozenset("theéœblk"), "some").read_bytes()
    scores[[3, 4, 5]] = speech_engine._NEVER
    assert changed == before + scores.tobytes() + after


KEPT = Path(os.environ.get("YEDDIN_SPEECH_MODELS") or "nowhere")  # what isn't there yet is downloaded
needs_the_models = pytest.mark.skipif("YEDDIN_SPEECH_MODELS" not in os.environ, reason="no folder for speech models")


def spoken(model, name, sha256):
    """A sentence that comes with the model."""
    sentence = ModelAsset(name, model[0].url.replace("tokens.txt", f"test_wavs/{name}"), sha256, name)
    with wave.open(str(ensure_model(sentence, KEPT))) as file:
        rate = file.getframerate()
        sound = np.frombuffer(file.readframes(file.getnframes()), np.int16).astype(np.float32) / 32768
    return np.interp(np.arange(0, len(sound), rate / 16_000), np.arange(len(sound)), sound).astype(np.float32)


def under_a_foreign_name(model):
    """Many people's folders have their name in it, and sherpa-onnx is written in C++."""
    ensure_models(model, KEPT, lambda done, total: None)
    folder = KEPT / "Zoé تونس" / Path(model[0].filename).parent
    folder.mkdir(parents=True, exist_ok=True)
    for asset in model:
        source = KEPT / asset.filename
        if not (folder / source.name).exists():
            os.link(source, folder / source.name)
    return folder


@needs_the_models
def test_a_spoken_sentence_becomes_text():
    speech = spoken(PARAKEET, "en.wav", "148b936b43ce7c546a866e64da059f0458aee2d65e617f16e9d94f06e8d99ed6")
    transcriber = ParakeetTranscriber(under_a_foreign_name(PARAKEET))
    text = transcriber.read(speech, "en")
    transcriber.close()
    assert text == "Ask not what your country can do for you. Ask what you can do for your country."
    assert transcriber.read(speech, "en") == ""


@needs_the_models
def test_arabic_becomes_text_while_it_is_said():
    speech = spoken(NEMOTRON, "ar.wav", "6ef45ea67521622c058c500e9657263925ede912acb173e863d5314e9ce4b0b5")
    transcriber = NemotronTranscriber(under_a_foreign_name(NEMOTRON))
    at_once = transcriber.read(speech, "ar")
    transcriber.follow(speech[20_000:50_000], "ar")  # of a phrase that never came to its end
    for until in range(960, len(speech), 960):
        transcriber.follow(speech[:until], "ar")
    text = transcriber.read(speech, "ar")
    transcriber.close()
    assert text == at_once
    assert text.startswith("لا تسأل ماذا")  # the rest may differ a little between makes of processors
    assert "يمكنك أن تقدم" in text
    assert transcriber.read(speech, "ar") == ""


@needs_the_models
def test_the_memory_of_a_model_comes_back():
    for model in (PARAKEET, NEMOTRON):
        ensure_models(model, KEPT, lambda done, total: None)
    script = Path(__file__).with_name("memory.py")
    command = [sys.executable, script, KEPT]
    env = dict(os.environ)
    if sys.platform != "linux":  # there is a screen, though other tests draw without it
        for name in ("QT_QPA_PLATFORM", "QT_QUICK_BACKEND"):
            env.pop(name, None)
    ran = subprocess.run(command, capture_output=True, text=True, timeout=110, env=env, check=False)  # noqa: S603
    assert ran.returncode == 0, ran.stderr
    used = json.loads(ran.stdout.splitlines()[-1])
    warnings.warn(f"MB in use on {sys.platform}: {used}", stacklevel=1)  # to be read in GitHub's log
    for language in ("en", "ar"):
        assert used[f"{language} closed"] < used["hand tracker too"] + 100
        # It was there before. How much of it counts as Yeddin's differs: 430 to 639 MB for Arabic in five runs on Macs.
        assert used[f"voice typing in {language}"] > used[f"{language} closed"] + 100
