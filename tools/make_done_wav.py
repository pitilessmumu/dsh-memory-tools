"""生成 dsh-say-now 用的「这一轮完了」短提示音。

两音上行（880 → 1174Hz），每音 90ms，间隔 60ms，正弦 + 指数衰减包络。
不用 numpy，标准库就够；输出 16bit 单声道 44.1k 的 wav，MCI 稳。
"""
import math
import struct
import wave
import sys
import os

RATE = 44100
AMP = 0.32
NOTES = [(880.0, 0.09), (0.0, 0.06), (1174.66, 0.13)]  # 0Hz = 静音


def tone(freq, dur):
    n = int(RATE * dur)
    out = []
    for i in range(n):
        if freq <= 0:
            out.append(0.0)
            continue
        t = i / RATE
        env = math.exp(-14.0 * t) * min(1.0, i / (RATE * 0.004) + 0.001)
        out.append(AMP * env * math.sin(2 * math.pi * freq * t))
    return out


def main(path):
    samples = []
    for f, d in NOTES:
        samples.extend(tone(f, d))
    # 尾巴留一点静音，免得截断成爆音
    samples.extend([0.0] * int(RATE * 0.05))

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        frames = b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767)) for s in samples)
        w.writeframes(frames)
    print(path, len(samples), "samples")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "done.wav")
