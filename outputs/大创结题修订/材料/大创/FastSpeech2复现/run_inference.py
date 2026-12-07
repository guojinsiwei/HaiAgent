"""Reproduce phoneme-level prosody interventions on pretrained FastSpeech 2."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import parselmouth
import soundfile as sf
import torch
import yaml
from speechbrain.lobes.models.FastSpeech2 import FastSpeech2
from speechbrain.lobes.models.HifiGAN import HifiganGenerator


ACOUSTIC_SOURCE = (
    "https://huggingface.co/speechbrain/tts-fastspeech2-ljspeech/resolve/"
    "c50d854a2b3f6be0e08b694c67a92ca56228de18"
)
VOCODER_SOURCE = (
    "https://huggingface.co/speechbrain/tts-hifigan-ljspeech/resolve/"
    "17fbdc3aae35b81e1554111fa54eab5f2b70cedb"
)
ASSETS = {
    "fastspeech2.yaml": (
        f"{ACOUSTIC_SOURCE}/hyperparams.yaml",
        "b6678465907c786269a9e3dda377f957d13c23787f9608820c0e0a814c3e6610",
    ),
    "model.ckpt": (
        f"{ACOUSTIC_SOURCE}/model.ckpt",
        "b275bc31306fa85168b3ba09a3dac64352371f4060c36bfdde6636ab01a7c39d",
    ),
    "hifigan.yaml": (
        f"{VOCODER_SOURCE}/hyperparams.yaml",
        "119ceac5c959123a18fed6179e78650fa34960fd5ef97030a07340fbe3968b09",
    ),
    "generator.ckpt": (
        f"{VOCODER_SOURCE}/generator.ckpt",
        "1a389f24ffdc3769e0b9c0331f9d803ad0b78185e0da4f2d094e29eedbc11640",
    ),
}

# Use fixed, stress-free ARPAbet so word boundaries and their edits are explicit.
CASES = (
    ("report", "Please read the report aloud.", "P L IY Z|R IY D|DH AH|R IH P AO R T|AH L AW D", 3),
    ("moon", "The moon is bright tonight.", "DH AH|M UW N|IH Z|B R AY T|T AH N AY T", 1),
    ("window", "She closed the window slowly.", "SH IY|K L OW Z D|DH AH|W IH N D OW|S L OW L IY", 3),
)
FACTORS = {"duration": 1.5, "pitch": 1.25, "energy": 1.5}


class ModelConfigLoader(yaml.SafeLoader):
    """Read tagged SpeechBrain configurations without constructing Python objects."""


def read_tagged_data(loader, tag, node):
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_scalar(node)


ModelConfigLoader.add_multi_constructor("!", read_tagged_data)


def model_options(config, section):
    return {
        key: config[value[1:-1]]
        if isinstance(value, str) and value.startswith("<") and value.endswith(">")
        else value
        for key, value in config[section].items()
    }


def load_models(directory, device):
    for name, (url, digest) in ASSETS.items():
        path = directory / name
        if not path.is_file():
            raise FileNotFoundError(f"Download {url} to {path}")
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
                raise ValueError(f"Checkpoint or configuration hash differs for {path}")

    acoustic_config = yaml.load(
        (directory / "fastspeech2.yaml").read_text(encoding="utf-8"), Loader=ModelConfigLoader
    )
    vocoder_config = yaml.load(
        (directory / "hifigan.yaml").read_text(encoding="utf-8"), Loader=ModelConfigLoader
    )
    acoustic = FastSpeech2(**model_options(acoustic_config, "model"))
    vocoder = HifiganGenerator(**model_options(vocoder_config, "generator"))
    acoustic_state = torch.load(directory / "model.ckpt", map_location="cpu", weights_only=True)
    # The published checkpoint predates a spelling correction in SpeechBrain 1.0.3.
    acoustic.load_state_dict({
        name.replace("postnet.convs_intermedite.", "postnet.convs_intermediate."): tensor
        for name, tensor in acoustic_state.items()
    })
    vocoder.load_state_dict(torch.load(directory / "generator.ckpt", map_location="cpu", weights_only=True))
    vocoder.remove_weight_norm()

    token_ids = {phone: i for i, phone in enumerate(acoustic_config["lexicon"], 1)}
    sample_rate = acoustic_config["sample_rate"]
    hop = int(np.prod(vocoder_config["upsample_factors"]))
    padding = vocoder_config["inference_padding"] * hop
    return acoustic.eval().to(device), vocoder.eval().to(device), token_ids, sample_rate, hop, padding


def audio_measurements(audio, span, sample_rate, pitch_times, frequencies):
    start, end = span
    segment = audio[start:end]
    pitch = frequencies[
        (pitch_times >= start / sample_rate) & (pitch_times < end / sample_rate) & (frequencies > 0)
    ]
    rms = float(np.sqrt(np.mean(segment.astype(np.float64) ** 2))) if len(segment) else 0.0
    return {
        "start_ms": round(1000 * start / sample_rate, 1),
        "duration_ms": round(1000 * len(segment) / sample_rate, 1),
        "f0_median_hz": round(float(np.median(pitch)), 1) if len(pitch) else None,
        "voiced_frames": int(len(pitch)),
        "rms_dbfs": round(float(20 * np.log10(rms)), 2) if rms > 0 else None,
    }


@torch.inference_mode()
def reproduce_case(models, case, directory, device):
    acoustic, vocoder, token_ids, sample_rate, hop, padding = models
    target_word, text, pronunciation, target = case
    word_phones = [group.split() for group in pronunciation.split("|")]
    boundaries = np.cumsum([0, *(len(group) for group in word_phones)])
    phones = [phone for group in word_phones for phone in group] + ["spn"]
    tokens = torch.tensor([[token_ids[phone] for phone in phones]], device=device)
    word_indices = slice(boundaries[target], boundaries[target + 1])

    started = time.perf_counter()
    default = acoustic(tokens)
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    baseline_acoustic_seconds = time.perf_counter() - started
    default_frames = torch.special.expm1(default[2]).clamp_min(0).long()
    default_pitch, default_energy = default[3], default[5]
    conditions = [("baseline", None, None)]
    conditions.extend(
        (f"{scope}_{feature}", scope, feature)
        for scope in ("local", "global")
        for feature in FACTORS
    )

    directory.mkdir(parents=True, exist_ok=True)
    measurements = []
    for name, scope, feature in conditions:
        start = time.perf_counter()
        frames = default_frames.clone()
        pitch = default_pitch.clone()
        energy = default_energy.clone()
        if feature is not None:
            edited = word_indices if scope == "local" else slice(0, boundaries[-1])
            factor = FACTORS[feature]
            if feature == "duration":
                frames[:, edited] = (frames[:, edited] * factor).round().long()
            elif feature == "pitch":
                pitch[:, edited] *= factor
            else:
                energy[:, edited] *= factor
            # The upstream energy predictor consumes pitch-conditioned features.
            # Reuse both reference predictions to vary a single conditioning input.
            with acoustic.pitchPred.register_forward_hook(lambda *_: pitch):
                with acoustic.energyPred.register_forward_hook(lambda *_: energy):
                    result = acoustic(tokens, durations=frames)
        else:
            result = default

        mel = result[1].transpose(1, 2)
        frame_count = int(frames.sum().item())
        if mel.shape[-1] != frame_count:
            raise RuntimeError(f"{name} produced a duration/mel mismatch")
        signal = vocoder.inference(mel).reshape(-1).cpu().numpy()
        audio = signal[padding : padding + frame_count * hop]
        if len(audio) != frame_count * hop or not np.isfinite(audio).all() or np.max(np.abs(audio)) <= 1e-4:
            raise RuntimeError(f"{name} produced an invalid waveform")
        elapsed = time.perf_counter() - start
        if feature is None:
            elapsed += baseline_acoustic_seconds

        waveform = directory / f"{name}.wav"
        sf.write(waveform, audio, sample_rate, subtype="PCM_16")
        pcm, decoded_rate = sf.read(waveform)
        if decoded_rate != sample_rate or len(pcm) != len(audio):
            raise RuntimeError(f"Invalid saved WAV header for {waveform}")
        track = parselmouth.Sound(pcm, sampling_frequency=sample_rate).to_pitch_ac(
            time_step=0.01, pitch_floor=75, pitch_ceiling=550
        )
        pitch_times = track.xs()
        frequencies = track.selected_array["frequency"]
        frame_edges = np.cumsum([0, *frames[0].cpu().tolist()]) * hop
        spans = {
            label: (frame_edges[boundaries[index]], frame_edges[boundaries[index + 1]])
            for index, label in ((target - 1, "left"), (target, "target"), (target + 1, "right"))
        }
        row = {
            "variant": name,
            "factor": FACTORS.get(feature, 1.0),
            "wav": f"{directory.name}/{waveform.name}",
            "total_seconds": round(len(audio) / sample_rate, 3),
            "generation_seconds": round(elapsed, 3),
            "phone_frames": frames[0].cpu().tolist(),
            "regions": {
                label: audio_measurements(pcm, span, sample_rate, pitch_times, frequencies)
                for label, span in spans.items()
            },
        }
        measurements.append(row)
        print(target_word, name, row["regions"]["target"], flush=True)

    return {
        "text": text,
        "target_word": target_word,
        "phonemes": phones,
        "target_phone_range": [int(word_indices.start), int(word_indices.stop)],
        "variants": measurements,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True, help="Directory with the four pinned model assets")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()

    torch.set_num_threads(4)
    torch.manual_seed(0)
    device = torch.device(args.device)
    models = load_models(args.assets, device)
    args.output.mkdir(parents=True, exist_ok=True)
    cases = [reproduce_case(models, case, args.output / case[0], device) for case in CASES]
    results = {
        "scope": "Inference with public SpeechBrain LJSpeech checkpoints and fixed English phoneme inputs",
        "alignment": "Word intervals inferred from the model's phone durations; no external alignment",
        "pitch_measurement": "Praat autocorrelation, 75–550 Hz, median over voiced frames in each word interval",
        "duration_measurement": "Model phoneme frame counts converted to milliseconds, not an independent alignment",
        "device": str(device),
        "torch": torch.__version__,
        "sample_rate": models[3],
        "hop_samples": models[4],
        "factors": FACTORS,
        "assets": {name: {"url": url, "sha256": sha} for name, (url, sha) in ASSETS.items()},
        "cases": cases,
    }
    (args.output / "metrics.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
