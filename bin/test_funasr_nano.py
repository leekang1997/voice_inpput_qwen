from pathlib import Path
import sys
import torch

project_root = Path(__file__).resolve().parent.parent
repo_dir = project_root / "vendor" / "Fun-ASR"
model_dir = project_root / "model"
audio = model_dir / "example" / "zh.mp3"

sys.path.insert(0, str(repo_dir))

from model import FunASRNano

device = "cuda:0" if torch.cuda.is_available() else "cpu"
print("repo_dir =", repo_dir)
print("model_dir =", model_dir)
print("device =", device)

m, kwargs = FunASRNano.from_pretrained(model=str(model_dir), device=device)
m.eval()

print("running inference on", audio)
res = m.inference(data_in=[str(audio)], **kwargs)
print(res)
first = res[0][0]
if isinstance(first, dict):
    print("TEXT:", first.get("text"))
else:
    print("TEXT:", first)
