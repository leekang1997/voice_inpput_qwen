# 2026-04-14 实验结果

## 模型

- `FunAudioLLM/Fun-ASR-Nano-2512`

## 本地环境

- GPU: `NVIDIA GeForce RTX 3070 8GB`
- CUDA: `12.4`
- Torch: `2.6.0+cu124`
- Python: `3.13`

## 关键结论

- 模型已本地下载成功
- `funasr + transformers + modelscope` 依赖已装好
- 按官方源码仓方式调用，能够成功推理

## 样例结果

输入音频：

- `model/example/zh.mp3`

输出文本：

- `开饭时间早上九点至下午五点。`

说明：

- 本地推理链路已经跑通
- 识别结果存在个别字词偏差，但整体可用
- 是否优于当前远程 `TeleSpeechASR`，需要做同样音频的对比实验
