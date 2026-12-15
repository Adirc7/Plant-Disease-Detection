"""Convert the trained Keras model to TensorFlow Lite and check that both agree.

Run from the project root with the TensorFlow environment:
    .venv-tf\\Scripts\\python scripts\\convert_to_tflite.py

Output (the deployable "model bundle"):
    model/plant_disease.tflite   - the converted model (float16 weights, or float32 fallback)
    model/class_names.json       - copy of class_names.json (output order)
    model/model_info.json        - version / size / agreement report used by the app
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import shutil
import sys
import tempfile

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.preprocessing import preprocess  # noqa: E402  (same preprocessing as the web app)

import keras  # noqa: E402
import tensorflow as tf  # noqa: E402
from ai_edge_litert.interpreter import Interpreter  # noqa: E402  (same runtime as production)


def convert(model, float16: bool) -> bytes:
    def configure(conv):
        if float16:
            conv.optimizations = [tf.lite.Optimize.DEFAULT]
            conv.target_spec.supported_types = [tf.float16]
        return conv.convert()

    try:
        return configure(tf.lite.TFLiteConverter.from_keras_model(model))
    except Exception as exc:  # Keras 3 fallback: go through a SavedModel export
        print(f"  from_keras_model failed ({type(exc).__name__}); using SavedModel export")
        with tempfile.TemporaryDirectory() as tmp:
            model.export(tmp)
            return configure(tf.lite.TFLiteConverter.from_saved_model(tmp))


def tflite_predict(tflite_bytes: bytes, x: np.ndarray) -> np.ndarray:
    interp = Interpreter(model_content=tflite_bytes)
    interp.allocate_tensors()
    inp, out = interp.get_input_details()[0], interp.get_output_details()[0]
    rows = []
    for i in range(len(x)):
        interp.set_tensor(inp["index"], x[i : i + 1])
        interp.invoke()
        rows.append(interp.get_tensor(out["index"])[0])
    return np.array(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keras", default=str(ROOT / "plant_disease_model.keras"))
    ap.add_argument("--classes", default=str(ROOT / "class_names.json"))
    ap.add_argument("--out", default=str(ROOT / "model"))
    args = ap.parse_args()

    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(exist_ok=True)
    class_names = json.loads(pathlib.Path(args.classes).read_text(encoding="utf-8"))

    # Test images: one sample per class (known label) + any photos in the project root
    samples = json.loads((ROOT / "public" / "samples" / "samples.json").read_text(encoding="utf-8"))
    images = [(ROOT / "public" / "samples" / s["file"], s["label"]) for s in samples]
    images += [(p, None) for p in sorted(ROOT.glob("*.jp*g")) + sorted(ROOT.glob("*.png"))]
    x = np.concatenate([preprocess(p.read_bytes())[0] for p, _ in images])
    print(f"Loaded {len(images)} test images")

    model = keras.saving.load_model(args.keras, compile=False)
    print(f"Keras model: {model.name}, input {model.input_shape}, output {model.output_shape}")
    assert model.output_shape[-1] == len(class_names), "class_names.json does not match the model"
    p_keras = model.predict(x, verbose=0)

    for quant in ("float16", "float32"):
        print(f"\nConverting ({quant} weights)...")
        tfl = convert(model, float16=(quant == "float16"))
        p_tfl = tflite_predict(tfl, x)
        agree = float(np.mean(p_keras.argmax(1) == p_tfl.argmax(1)))
        max_diff = float(np.abs(p_keras - p_tfl).max())
        print(f"  size {len(tfl) / 1e6:.2f} MB | top-1 agreement {agree:.0%} | max prob diff {max_diff:.4f}")
        if agree == 1.0:
            break
        print("  not identical -> trying float32")

    print("\nPer-image predictions (TFLite):")
    correct = 0
    for (path, label), probs in zip(images, p_tfl):
        k = int(probs.argmax())
        mark = "" if label is None else ("  OK" if class_names[k] == label else f"  WRONG (true {label})")
        correct += label is not None and class_names[k] == label
        print(f"  {path.name:48s} -> {class_names[k]:45s} {probs[k]:6.1%}{mark}")
    n_labeled = sum(label is not None for _, label in images)
    print(f"Sample accuracy: {correct}/{n_labeled}")

    (out_dir / "plant_disease.tflite").write_bytes(tfl)
    shutil.copyfile(args.classes, out_dir / "class_names.json")
    info = {
        "model_version": f"mobilenetv2-{len(class_names)}cls-{dt.date.today():%Y%m%d}",
        "source": pathlib.Path(args.keras).name,
        "keras_version": keras.__version__,
        "tensorflow_version": tf.__version__,
        "weights": quant,
        "size_mb": round(len(tfl) / 1e6, 2),
        "num_classes": len(class_names),
        "input": "float32 [1,224,224,3], RGB 0-255",
        "keras_tflite_top1_agreement": agree,
        "max_probability_diff": round(max_diff, 5),
        "converted_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    (out_dir / "model_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"\nWrote {out_dir / 'plant_disease.tflite'} and model_info.json")


if __name__ == "__main__":
    main()
