"""The engine of voice typing, everywhere; and with its real packs, 100 MB, only where YEDDIN_SPEECH_MODELS names the
folder that keeps them."""

import gzip
import json
import os
import shutil
import subprocess
import sys
import warnings
import wave
from pathlib import Path

import numpy as np
import pytest

from yeddin.bootstrap import build_speech
from yeddin.infrastructure.model_store import ModelAsset, ensure_model
from yeddin.infrastructure.tinyasr import TinyAsrTranscriber, library


def test_the_engine_is_there_for_this_system():
    assert library().tinyasr_version() == 10


def test_what_is_no_speech_model_is_refused(tmp_path):
    (tmp_path / "pack.gz").write_bytes(gzip.compress(b"rubbish"))
    with pytest.raises(RuntimeError, match="not a tinyasr model"):
        TinyAsrTranscriber(tmp_path / "pack.gz", "en")


@pytest.mark.parametrize(
    ("heard", "text"),
    [
        ([("Stop.", 0.6)], "Stop."),
        ([("Stop", 0.6), ("it.", 0.9), ("Stop", 2.1), ("it.", 2.4)], "Stop it."),
        ([("Stop.", 2.1)], "Stop."),
        ([], ""),
    ],
)
def test_a_word_that_was_missed_is_heard_twice(heard, text):
    transcriber, asked = TinyAsrTranscriber.__new__(TinyAsrTranscriber), []

    def words(*sounds):
        asked.append(sum(map(len, sounds)) / 16_000)
        return [{"text": word, "start": start} for word, start in heard] if len(asked) == 2 else []

    transcriber._models, transcriber._words = 1, words
    assert transcriber.read(np.full(16_000, 0.1, np.float32)) == text
    assert asked == [1.5, 3.0]


KEPT = Path(os.environ.get("YEDDIN_SPEECH_MODELS") or "nowhere")  # what isn't there yet is downloaded
needs_the_models = pytest.mark.skipif("YEDDIN_SPEECH_MODELS" not in os.environ, reason="no folder for speech models")
#: Sentences that came with the speech models of versions before 1.9.2.
FROM = "https://huggingface.co/csukuangfj"
SENTENCES = {
    "en": (
        f"{FROM}/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/resolve/1b9656b62082e659d631466eedad15e7fa75b2e0",
        "148b936b43ce7c546a866e64da059f0458aee2d65e617f16e9d94f06e8d99ed6",
    ),
    "fr": (
        f"{FROM}/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/resolve/1b9656b62082e659d631466eedad15e7fa75b2e0",
        "b59be4349b92d344fb903677165eaf4694025d1ab119c608726ecbcb3164b528",
    ),
    "ar": (
        f"{FROM}2/sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-560ms-int8-2026-06-11/resolve/"
        "ab43d895f5985b1bbab8b6eac8607fcdc05343f3",
        "6ef45ea67521622c058c500e9657263925ede912acb173e863d5314e9ce4b0b5",
    ),
}

SAID = {
    "en": "Ask not what your country can do for you, ask what you can do for your country.",
    "fr": "Ne vous demandez pas ce que votre pays peut faire pour vous. Demandez-vous plutôt ce que vous pouvez faire",
    "ar": "لا تسأل ماذا",  # the rest is hard to understand, and differs from processor to processor
}


def spoken(language):
    source, sha256 = SENTENCES[language]
    name = f"{language}.wav"
    with wave.open(str(ensure_model(ModelAsset(name, f"{source}/test_wavs/{name}", sha256, name), KEPT))) as file:
        rate = file.getframerate()
        sound = np.frombuffer(file.readframes(file.getnframes()), np.int16).astype(np.float32) / 32768
    return np.interp(np.arange(0, len(sound), rate / 16_000), np.arange(len(sound)), sound).astype(np.float32)


@needs_the_models
@pytest.mark.parametrize("language", SENTENCES)
def test_a_spoken_sentence_becomes_text(language, tmp_path):
    model, speech = build_speech()[language], spoken(language)
    pack = tmp_path / "Zoé تونس.gz"  # many people's folders have their name in it
    shutil.copyfile(ensure_model(model.file, KEPT), pack)
    transcriber = model.build(pack)
    text = transcriber.read(speech)
    assert text.startswith(SAID[language])
    assert transcriber.read(speech / 300).startswith(SAID[language]), "a very quiet microphone"
    assert transcriber.read(speech[:0]) == transcriber.read(np.zeros(16_000, np.float32)) == ""
    noise = np.random.default_rng(0).normal(0, 0.1, 32_000).astype(np.float32)
    assert transcriber.read(noise) == ""
    transcriber.close()
    assert transcriber.read(speech) == ""


@needs_the_models
def test_the_memory_of_a_model_comes_back():
    for model in build_speech().values():
        ensure_model(model.file, KEPT)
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
    for language in SENTENCES:
        assert used[f"{language} closed"] < used["hand tracker too"] + 60
        assert used[f"voice typing in {language}"] < used["hand tracker too"] + 250
