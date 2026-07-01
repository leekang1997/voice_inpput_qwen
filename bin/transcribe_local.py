from pathlib import Path
import sys
import argparse
import torch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPO_DIR = PROJECT_ROOT / "vendor" / "Fun-ASR"
MODEL_DIR = PROJECT_ROOT / "model"

sys.path.insert(0, str(REPO_DIR))

from model import FunASRNano


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", help="Path to audio file")
    args = parser.parse_args()

    audio = Path(args.audio).expanduser().resolve()
    if not audio.exists():
        raise SystemExit(f"Audio file not found: {audio}")

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    print(f"repo_dir={REPO_DIR}")
    print(f"model_dir={MODEL_DIR}")
    print(f"device={device}")
    print(f"audio={audio}")

    model, kwargs = FunASRNano.from_pretrained(model=str(MODEL_DIR), device=device)
    model.eval()

    res = model.inference(data_in=[str(audio)], **kwargs)
    first = res[0][0]
    if isinstance(first, dict):
        print(first.get("text", ""))
    else:
        print(first)


if __name__ == "__main__":
    main()
