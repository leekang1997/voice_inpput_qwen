# voice_inpput_qwen

本仓库记录一套本地语音输入法方案：按住 `Ctrl+F1` 说话，松开后在本机用 Fun-ASR Nano 做语音识别，并把结果写入剪贴板。

它更像一个可复现的方法工程，而不是打包好的输入法产品。仓库只公开脚本、service 模板和做法文档，不包含模型权重、虚拟环境、录音缓存或个人历史文本。

## 核心流程

```text
Ctrl+F1
  -> evdev 监听键盘
  -> ffmpeg 录制默认麦克风
  -> Fun-ASR Nano 本地推理
  -> OpenCC 可选简繁转换
  -> wl-copy 写入剪贴板
```

## 仓库内容

- `bin/local_ptt_service.py`：常驻热键语音输入服务
- `bin/run_local_ptt_service.sh`：服务启动入口
- `bin/transcribe_local.py`：转写单个音频文件
- `bin/test_funasr_nano.py`：用模型样例做连通测试
- `scripts/install_user_service.sh`：安装用户级 systemd 服务
- `scripts/disable_user_service.sh`：停用并 mask 服务
- `systemd/fun-asr-nano-local-ptt.service.template`：systemd 模板
- `docs/method.md`：完整做法说明

项目展示页：

- http://101.200.162.39/local-voice-input-method.html

## 不上传的内容

`.gitignore` 已排除以下内容：

- `.venv/`
- `model/`
- `vendor/Fun-ASR/`
- 音频文件和运行缓存
- 识别历史和最新剪贴板结果
- `.env`、日志文件

模型请从上游自行下载：

- https://github.com/FunAudioLLM/Fun-ASR
- https://huggingface.co/FunAudioLLM/Fun-ASR-Nano-2512

## 快速开始

```bash
sudo apt-get update
sudo apt-get install -y \
  ffmpeg python3-venv python3-dev build-essential libsndfile1 \
  opencc wl-clipboard libnotify-bin git

git clone https://github.com/leekang1997/voice_inpput_qwen.git
cd voice_inpput_qwen

python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt

mkdir -p vendor model
git clone https://github.com/FunAudioLLM/Fun-ASR.git vendor/Fun-ASR
```

然后把 `FunAudioLLM/Fun-ASR-Nano-2512` 模型下载到 `model/` 目录。

测试：

```bash
./.venv/bin/python ./bin/test_funasr_nano.py
```

前台启动：

```bash
./bin/run_local_ptt_service.sh
```

安装成用户服务：

```bash
./scripts/install_user_service.sh
```

永久停用：

```bash
./scripts/disable_user_service.sh
```

更多细节见 [docs/method.md](docs/method.md)。

## 当前实验结论

2026-04-14 本地实验已经在 RTX 3070 8GB、CUDA 12.4、Torch 2.6.0 环境跑通 Fun-ASR Nano 中文样例。记录见 [docs/experiment-result-2026-04-14.md](docs/experiment-result-2026-04-14.md)。

## 说明

这个项目默认面向 Linux Wayland 桌面。X11 用户需要把剪贴板命令从 `wl-copy` 改成 `xclip` 或 `xsel`。读取键盘事件可能需要当前用户具备 `/dev/input/event*` 读取权限。
