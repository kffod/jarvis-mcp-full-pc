"""One notebook for Kaggle with finetune.py and the training data inside: import it, choose GPU T4 x2, Save Version > Save & Run All.
Kaggle then trains without the browser; the model and its score are in the version's Output.

    python training/make_data.py --real-data none --out training/data/generated
    python training/make_kaggle.py                    # -> training/out/kaggle.ipynb

It holds the data: keep the notebook private if --data has your own conversations.
"""
import argparse
import base64
import json
import lzma
from pathlib import Path

HERE = Path(__file__).resolve().parent
UNPACK = '''import base64, json, lzma, subprocess, sys
from pathlib import Path

BASE = "Qwen/Qwen2.5-1.5B-Instruct"
for name, text in json.loads(lzma.decompress(base64.b64decode(PACKED))).items():
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_text(text, encoding="utf-8")


def finetune(*args):
    return subprocess.run([sys.executable, "-u", "training/finetune.py", *args, "--base", BASE]).returncode
'''
TRAIN = '''# a copy every 10 steps in training/out; if the T4's own number format fails, go on from the newest copy in the slower one
if finetune("train", "--epochs", "1"):
    copies = sorted(Path("training/out").glob("checkpoint-*.zip"))
    assert not finetune("train", "--epochs", "1", "--dtype", "bf16", *(["--resume", str(copies[-1])] if copies else [])), "training failed"
for old in sorted(Path("training/out").glob("checkpoint-*.zip"))[:-1]:
    old.unlink()'''
SETUP = '''!nvidia-smi --query-gpu=name,memory.total --format=csv
!pip install -q transformers==5.27.1 peft==0.22.0'''
SCORE = '''assert not finetune("eval", "--adapter", "training/out/adapter")'''


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=HERE / "data" / "generated")
    a = ap.parse_args()
    files = {"training/finetune.py": HERE / "finetune.py", **{f"training/data/{n}.jsonl": a.data / f"{n}.jsonl" for n in ("train", "eval")}}
    packed = base64.b64encode(lzma.compress(json.dumps({k: f.read_text(encoding="utf-8") for k, f in files.items()}).encode(), preset=9)).decode()
    code = lambda s: {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": s.splitlines(keepends=True)}
    out = HERE / "out" / "kaggle.ipynb"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"cells": [code(SETUP), code(f'PACKED = "{packed}"\n{UNPACK}'), code(TRAIN), code(SCORE)], "nbformat": 4, "nbformat_minor": 4,
                               "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                            "kaggle": {"accelerator": "nvidiaTeslaT4", "isGpuEnabled": True, "isInternetEnabled": True}}}, indent=1), encoding="utf-8")
    print(f"{out} ({out.stat().st_size // 1000} KB)")


if __name__ == "__main__":
    main()
