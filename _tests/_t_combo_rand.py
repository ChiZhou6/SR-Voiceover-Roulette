"""回归：组合随机变调的「避开中间」策略（v0.9.3 后改）。

以前是均匀取 [-amp, amp]，一半概率落在中间段（|偏移| < amp/2），
听感上等于"这一遍没变"。现在绝对值落在 [amp/2, amp]，方向随机。
纯逻辑，不碰音频设备、不碰鼠标。
跑法：python _tests/_t_combo_rand.py
"""

import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sr_roulette as sr  # noqa: E402
from sounds_config import ComboDef, ComboItem  # noqa: E402

FAILS: list[str] = []


def check(cond: bool, label: str, detail: str = "") -> None:
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f"  {detail}" if detail else ""))
    if not cond:
        FAILS.append(label)


def main() -> int:
    off = sr.AudioEngine._rand_offset

    print("1. 幅度边界：绝对值落在 [amp/2, amp]")
    random.seed(20261230)
    xs = [off(4.0) for _ in range(4000)]
    lo, hi = min(abs(x) for x in xs), max(abs(x) for x in xs)
    check(all(2.0 - 1e-9 <= abs(x) <= 4.0 + 1e-9 for x in xs),
          "4000 次全部落在 2~4 半音之间", f"实际 {lo:.3f} ~ {hi:.3f}")
    check(abs(lo - 2.0) < 0.05, "下界贴近 amp/2（2.0）", f"{lo:.3f}")
    check(abs(hi - 4.0) < 0.05, "上界贴近 amp（4.0）", f"{hi:.3f}")

    print("2. 方向随机：正负都有，差不多各一半")
    pos = sum(1 for x in xs if x > 0)
    neg = sum(1 for x in xs if x < 0)
    check(pos > 0 and neg > 0, "正负都抽到过", f"正 {pos} / 负 {neg}")
    check(abs(pos - neg) < 300, "正负大致均衡", f"正 {pos} / 负 {neg}")

    print("3. 边界输入")
    check(off(0) == 0.0, "幅度 0 → 0")
    check(off(-1) == 0.0, "负幅度当 0 处理")
    check(off(0.5) != 0.0 and abs(off(0.5)) <= 0.5, "小幅度仍按比例抽")
    check(abs(off(0.0001)) >= 0.00005 - 1e-12, "极小幅度也不落到中间")

    print("4. 组合整体参数（combo_random）")
    cdef = ComboDef(cid="c1", name="t", items=[ComboItem(sound="a.wav")])
    cdef.rand_semi = 4.0
    cdef.rand_rate = 0.0
    random.seed(7)
    vals = [sr.AudioEngine.combo_random(cdef)[0] for _ in range(2000)]
    check(all(2.0 - 1e-9 <= abs(v) <= 4.0 + 1e-9 for v in vals),
          "整体随机变调也全部落在 ±[2,4] 半音")
    cdef.semitones = 3.0
    vals2 = [sr.AudioEngine.combo_random(cdef)[0] for _ in range(500)]
    check(all(5.0 - 1e-9 <= v <= 7.0 or -1.0 - 1e-9 <= v <= 1.0 for v in vals2),
          "固定变调 3 叠加上去：+5~+7 或 -1~+1")

    cdef.rand_semi = 0.0
    cdef.rand_rate = 0.2
    random.seed(8)
    rates = [sr.AudioEngine.combo_random(cdef)[1] for _ in range(2000)]
    ok_rate = all((0.8 - 1e-9 <= r <= 0.9 + 1e-9) or (1.1 - 1e-9 <= r <= 1.2 + 1e-9)
                  for r in rates)
    check(ok_rate, "整体随机速度 20% → 0.80~0.90 或 1.10~1.20，不落在 0.9~1.1 中间")

    print("5. 逐项随机（combo_item_mix）也用同一套避开中间")
    it = ComboItem(sound="a.wav")
    it.rand_semi = 3.0
    it.semitones = 1.0
    random.seed(9)
    semis = [sr.AudioEngine.combo_item_mix(it, 0.0, 1.0)[1] for _ in range(1500)]
    check(all(2.5 - 1e-9 <= v <= 4.0 + 1e-9 or -2.0 - 1e-9 <= v <= -0.5 + 1e-9 for v in semis),
          "逐项随机变调 ±3 + 固定 1 → +2.5~+4 或 -2~-0.5")
    it2 = ComboItem(sound="a.wav")
    it2.rand_rate = 0.2
    random.seed(10)
    rs_ = [sr.AudioEngine.combo_item_mix(it2, 0.0, 1.0)[0] for _ in range(1500)]
    check(all(0.8 - 1e-9 <= r <= 0.9 + 1e-9 or 1.1 - 1e-9 <= r <= 1.2 + 1e-9 for r in rs_),
          "逐项随机速度 ±20% → 0.80~0.90 或 1.10~1.20")

    print("6. 不设随机就原样返回")
    cdef = ComboDef(cid="c2", name="t", items=[ComboItem(sound="a.wav")])
    cdef.semitones = 1.5
    cdef.rate = 1.3
    for _ in range(20):
        s, r = sr.AudioEngine.combo_random(cdef)
        if not (s == 1.5 and r == 1.3):
            check(False, "没开随机时结果恒定", f"{s}/{r}")
            break
    else:
        check(True, "没开随机时结果恒定 = (1.5, 1.3)")

    print()
    print("=" * 56)
    if FAILS:
        print(f"结果：{len(FAILS)} 项失败")
        for n in FAILS:
            print("  FAIL", n)
        return 1
    print("结果：全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
