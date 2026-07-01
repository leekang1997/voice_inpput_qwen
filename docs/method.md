# 本地语音输入法做法

这份文档记录本项目的完整做法。核心目标是做一个本地 Push-to-Talk 语音输入法：按住 `Ctrl+F1` 说话，松开后在本机完成语音识别，并把结果写入剪贴板。

## 1. 总体链路

```text
Ctrl+F1 热键
  -> evdev 监听键盘事件
  -> ffmpeg 从默认麦克风录制 16k 单声道 wav
  -> Fun-ASR Nano 本地推理
  -> OpenCC 可选繁简转换
  -> wl-copy 写入剪贴板
  -> notify-send 弹出识别结果
```

## 2. 为什么这样设计

- 本地识别：录音不上传云端，延迟和隐私都更可控。
- Push-to-Talk：只有按住热键时录音，不常驻监听麦克风内容。
- 剪贴板输出：不绑定具体编辑器，任何输入框都可以粘贴结果。
- systemd 用户服务：跟随桌面会话启动，适合日常使用，也方便一键停用。

## 3. 目录约定

```text
voice_inpput_qwen/
├── bin/
│   ├── local_ptt_service.py       # 常驻热键语音输入服务
│   ├── run_local_ptt_service.sh   # service 启动入口
│   ├── transcribe_local.py        # 转写单个本地音频
│   └── test_funasr_nano.py        # 模型样例测试
├── docs/
│   └── method.md
├── scripts/
│   ├── install_user_service.sh
│   └── disable_user_service.sh
├── systemd/
│   └── fun-asr-nano-local-ptt.service.template
├── requirements.txt
└── README.md
```

本仓库不包含：

- `.venv/`
- `model/`
- `vendor/Fun-ASR/`
- 录音分片
- 识别历史
- 个人 systemd unit 实例

## 4. 准备系统依赖

Ubuntu / Debian 示例：

```bash
sudo apt-get update
sudo apt-get install -y \
  ffmpeg python3-venv python3-dev build-essential libsndfile1 \
  opencc wl-clipboard libnotify-bin git
```

说明：

- `ffmpeg` 负责从默认麦克风录音。
- `wl-clipboard` 提供 `wl-copy`，用于 Wayland 桌面剪贴板。
- `opencc` 用于可选的繁体转简体。
- `libnotify-bin` 提供 `notify-send` 桌面通知。

## 5. 准备 Python 环境

```bash
git clone https://github.com/leekang1997/voice_inpput_qwen.git
cd voice_inpput_qwen

python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
```

如果需要指定 CUDA 版本的 PyTorch，请按自己机器的 CUDA 版本从 PyTorch 官方安装页选择命令。

## 6. 准备 Fun-ASR 源码和模型

本仓库只保存调用方式，不保存模型权重。需要用户自己下载上游源码和模型。

```bash
mkdir -p vendor model
git clone https://github.com/FunAudioLLM/Fun-ASR.git vendor/Fun-ASR
```

然后把 `FunAudioLLM/Fun-ASR-Nano-2512` 模型下载到本项目的 `model/` 目录。最终结构类似：

```text
model/
├── config.yaml
├── configuration.json
├── model.pt
├── multilingual.tiktoken
├── Qwen3-0.6B/
└── example/
```

上游参考：

- https://github.com/FunAudioLLM/Fun-ASR
- https://huggingface.co/FunAudioLLM/Fun-ASR-Nano-2512

## 7. 先跑模型测试

```bash
./.venv/bin/python ./bin/test_funasr_nano.py
```

如果模型样例可以跑通，再试自己的音频：

```bash
./.venv/bin/python ./bin/transcribe_local.py /path/to/audio.wav
```

## 8. 启动语音输入法

前台运行：

```bash
./bin/run_local_ptt_service.sh
```

使用方式：

1. 按住 `Ctrl+F1` 开始录音。
2. 说完后松开 `F1` 或 `Ctrl`。
3. 等待桌面通知出现。
4. 到目标输入框里粘贴。

## 9. 安装成桌面用户服务

```bash
./scripts/install_user_service.sh
```

查看状态：

```bash
systemctl --user status fun-asr-nano-local-ptt.service --no-pager
```

## 10. 永久停用

如果不再使用，推荐停用并 mask，避免下次登录误启动：

```bash
./scripts/disable_user_service.sh
```

预期结果：

```text
masked
inactive
```

手动命令版本：

```bash
systemctl --user disable --now fun-asr-nano-local-ptt.service

mkdir -p ~/.config/systemd/user/disabled-backups
mv ~/.config/systemd/user/fun-asr-nano-local-ptt.service \
  ~/.config/systemd/user/disabled-backups/fun-asr-nano-local-ptt.service.$(date +%Y%m%d-%H%M%S).disabled

systemctl --user daemon-reload
systemctl --user mask fun-asr-nano-local-ptt.service
systemctl --user daemon-reload
```

## 11. 常见问题

### 没有权限读取键盘设备

`evdev` 读取 `/dev/input/event*` 可能需要当前用户在 `input` 组中，或者通过 udev 规则授权。

### 剪贴板写入失败

本项目默认使用 Wayland 的 `wl-copy`。如果你使用 X11，需要把 `local_ptt_service.py` 里的剪贴板命令换成 `xclip` 或 `xsel`。

### 识别很慢或显存不足

服务会优先使用 `cuda:0`，没有 CUDA 时使用 CPU。显存不足时可以关掉其他大模型服务，或改用 CPU 验证链路。

### 不想保存历史文本

默认会把最新结果和历史写到：

```text
~/.local/share/fun_asr_nano_local_ptt/
```

如果不需要历史，可以在代码里关闭 `_persist_result`，或定期清理该目录。
