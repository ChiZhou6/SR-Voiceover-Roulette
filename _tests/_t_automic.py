"""回归：自动开麦（v0.9.4）—— 时序状态机 + 播放引擎挂点。

全程离屏、不真的按任何键（注入器换成假的），不会打扰你正常用电脑。
跑法：python _tests/_t_automic.py
"""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import sr_roulette as sr  # noqa: E402
from auto_mic import AutoMic  # noqa: E402
from sounds_config import (  # noqa: E402
    ComboDef, ComboItem, PITCH_NONE, SPEED_NONE, TRIG_COMBO,
)

app = QApplication.instance() or QApplication([])

OK = []
BAD = []


def check(cond, name, detail=""):
    if cond:
        OK.append(name)
        print(f"  PASS  {name}")
    else:
        BAD.append(name)
        print(f"  FAIL  {name}   {detail}")
    return bool(cond)


VK_T = 0x54   # 游戏开麦键 T


class FakeInjector:
    def __init__(self):
        self.events = []
        self.fail = False

    def key_down(self, vk):
        if not self.fail:
            self.events.append(("down", int(vk)))
        return not self.fail

    def key_up(self, vk):
        if not self.fail:
            self.events.append(("up", int(vk)))
        return not self.fail

    def tap(self, vk):
        if not self.fail:
            self.events.append(("tap", int(vk)))
        return not self.fail


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def add(self, s):
        self.t += s


def mk_cfg(**kw):
    cfg = dict(sr.DEFAULT_CONFIG)
    cfg.update(
        auto_mic_enabled=True, auto_mic_mode="hold", auto_mic_key="t",
        auto_mic_pre_ms=120, auto_mic_tail_ms=200, auto_mic_prepress=False,
    )
    cfg.update(kw)
    return cfg


def mk(**kw):
    cfg = mk_cfg(**kw)
    inj = FakeInjector()
    clk = Clock()
    am = AutoMic(cfg, sr.vk_of, injector=inj, clock=clk)
    return am, cfg, inj, clk


# ================================================================ A. 默认与校验
print("=== A. 默认配置 ===")
d = sr.DEFAULT_CONFIG
check(d["auto_mic_enabled"] is False, "默认关闭")
check(d["auto_mic_mode"] == "hold", "默认按住说话", str(d["auto_mic_mode"]))
check(d["auto_mic_pre_ms"] == 120, "提前量默认 120ms", str(d["auto_mic_pre_ms"]))
check(d["auto_mic_tail_ms"] == 200, "尾部保持默认 200ms", str(d["auto_mic_tail_ms"]))
check(d["auto_mic_prepress"] is False, "「呼出轮盘就提前按住」默认关")
check(d["auto_mic_key"] == "", "开麦键默认空")

am0 = AutoMic(dict(sr.DEFAULT_CONFIG), sr.vk_of, injector=FakeInjector(), clock=Clock())
check(am0.enabled() is False and am0.active() is False, "默认不激活")
check(am0.before_play(3.0) == 0.0, "默认不拦截播放、不延迟")
check(am0.injector.events == [], "默认一次按键都不发")

print("=== B. 开麦键合法性 ===")
for bad in ("", "mouse_4", "wheel_up", "pad_a", "ctrl+t", "不存在的键"):
    am, cfg, inj, clk = mk(auto_mic_key=bad)
    check(not am.key_usable() and not am.active(),
          f"「{bad or '空'}」不能当开麦键", str(am.key_usable()))
am, cfg, inj, clk = mk(auto_mic_key="T ")
check(am.key_usable() and am.vk() == VK_T, "大写/带空格的 T 认得出", str(am.vk()))

print("=== C. 长按模式：按下 → 等提前量 → 保持 → 松开 ===")
am, cfg, inj, clk = mk()
check(am.active() is True, "开启+有键 → 激活")
delay = am.before_play(1.0)
check(abs(delay - 120.0) < 1e-6, "提前量 120ms 原样返回", str(delay))
check(inj.events == [("down", VK_T)], "按下开麦键一次", str(inj.events))
check(am.holding is True, "进入按住状态")
check(am.owns_vk(VK_T) is True, "轮询要屏蔽这个键")
check(am.owns_vk(0x59) is False, "别的键不受影响")
clk.add(1.0)                # t=1001，还没到 1001.32
am.tick()
check(am.holding is True, "没到点不松")
clk.add(0.35)               # t=1001.35 > 1001.32
am.tick()
check(am.holding is False, "播完 + 尾部保持后松开")
check(inj.events == [("down", VK_T), ("up", VK_T)], "松开事件发出", str(inj.events))
check(am.owns_vk(VK_T) is False, "松开后不再屏蔽")

print("=== D. 连发/叠加：不重复按，松开时间顺延 ===")
am, cfg, inj, clk = mk()
am.before_play(1.0)         # 应松于 1001.32
clk.add(0.5)
d2 = am.before_play(2.0)    # 已在按住 → 不用再等
check(d2 == 0.0, "第二声不再延迟", str(d2))
check(inj.events == [("down", VK_T)], "第二声不重复按下", str(inj.events))
clk.add(1.0)                # t=1001.5，已过原来的 1001.32
am.tick()
check(am.holding is True, "旧截止点到了也不松（已顺延）")
clk.add(1.2)                # t=1002.7 = 顺延后的点
am.tick()
check(am.holding is False, "顺延后的点才松开")

print("=== E. 提前按住（呼出轮盘就按） ===")
am, cfg, inj, clk = mk(auto_mic_prepress=True)
am.prehold()
check(inj.events == [("down", VK_T)], "提前按住：立刻按下", str(inj.events))
clk.add(0.05)
d = am.before_play(1.0)
check(abs(d - 70.0) < 1e-6, "已经按了 50ms → 只需再等 70ms", str(d))
clk.add(1.0)                # t=1001.05，应松于 1001.32
am.tick()
check(am.holding is True, "还没到点")
clk.add(0.3); am.tick()
check(am.holding is False, "到点松开")
check(inj.events == [("down", VK_T), ("up", VK_T)], "只按一次、只松一次")

am, cfg, inj, clk = mk(auto_mic_prepress=True)
am.prehold()
clk.add(0.3)                # 早就超过 120ms 了
check(am.before_play(1.0) == 0.0, "提前按够久 → 零延迟出声")
clk.add(0.5); am.tick()
check(am.holding is True, "提前按下也算提前量：1000+0.12+1+0.2=1001.32，现在 1000.8 还没到")
clk.t = 1002.0; am.tick()
check(am.holding is False, "到点后松开")

am, cfg, inj, clk = mk()    # prepress 默认关
am.prehold()
check(inj.events == [] and am.holding is False, "没开「提前按住」选项时 prehold 不动作")

am, cfg, inj, clk = mk(auto_mic_prepress=True, auto_mic_mode="toggle")
am.prehold()
check(inj.events == [], "切换式模式不适用「呼出轮盘就提前按住」")

print("=== F. 取消 / 停止 ===")
am, cfg, inj, clk = mk(auto_mic_prepress=True)
am.prehold(); clk.add(0.05)
am.cancel_prehold()
check(inj.events == [("down", VK_T), ("up", VK_T)] and am.holding is False,
      "只提前按住、还没出声就被取消 → 立刻松开", str(inj.events))

am, cfg, inj, clk = mk(auto_mic_prepress=True)
am.prehold(); clk.add(0.05); am.before_play(1.0)
am.cancel_prehold()
check(am.holding is True, "已经出声的不会被「取消预按」松掉")

am, cfg, inj, clk = mk()
am.before_play(2.0); clk.add(0.1)
am.stop_now()
check(inj.events == [("down", VK_T), ("up", VK_T)] and am.holding is False,
      "停止（停止键/暂停/中空松手）立刻松开")
am.stop_now()
check(len(inj.events) == 2, "没按住时再停一次是空操作")

print("=== G. 切换式（toggle） ===")
am, cfg, inj, clk = mk(auto_mic_mode="toggle")
am.before_play(1.0)
check(inj.events == [("tap", VK_T)], "出声前按一下开麦", str(inj.events))
check(am.holding is True and am.owns_vk(VK_T), "进入开麦状态")
clk.add(1.35); am.tick()
check(inj.events == [("tap", VK_T), ("tap", VK_T)], "播完再按一下关麦", str(inj.events))

print("=== H. 始终开麦 / 关掉开关 ===")
am, cfg, inj, clk = mk(auto_mic_mode="always")
check(am.active() is False, "始终开麦不需要模拟")
check(am.before_play(1.0) == 0.0 and inj.events == [], "什么都不做")

am, cfg, inj, clk = mk()
am.before_play(5.0)
cfg["auto_mic_enabled"] = False
clk.add(0.01); am.tick()
check(am.holding is False and inj.events[-1] == ("up", VK_T),
      "中途把开关关掉 → 下一次 tick 立刻松键", str(inj.events))

print("=== I. 安全阀与坏值 ===")
am, cfg, inj, clk = mk()
am.before_play(100.0)       # 超过最长保持 30 秒
clk.add(29.9); am.tick()
check(am.holding is True, "29.9 秒还没松")
clk.add(0.2); am.tick()
check(am.holding is False, "到 30 秒必松（防卡键）")

am, cfg, inj, clk = mk(auto_mic_pre_ms=9999, auto_mic_tail_ms=99999)
check(am.pre_ms() == 2000.0, "提前量超大收回到 2000ms", str(am.pre_ms()))
check(am.tail_ms() == 5000.0, "尾部超大收回到 5000ms", str(am.tail_ms()))
am, cfg, inj, clk = mk(auto_mic_pre_ms=-5, auto_mic_tail_ms=-5)
check(am.pre_ms() == 0.0 and am.tail_ms() == 0.0, "负数当 0")
am, cfg, inj, clk = mk(auto_mic_pre_ms="oops", auto_mic_tail_ms="bad")
check(am.pre_ms() == 120.0 and am.tail_ms() == 200.0, "坏值退回默认")
am, cfg, inj, clk = mk(auto_mic_mode="junk")
check(am.mode() == "hold", "未知模式退回按住说话")

am, cfg, inj, clk = mk(auto_mic_pre_ms=0, auto_mic_tail_ms=0)
am.before_play(1.0); clk.add(1.0); am.tick(); clk.add(0.01); am.tick()
check(am.holding is False, "提前量/尾部都是 0 也能正常走完")

am, cfg, inj, clk = mk()
am.before_play(1.0)
am.shutdown()
check(am.holding is False and inj.events[-1] == ("up", VK_T), "退出时强制松键")

# ================================================================ 引擎挂点
print("=== J. AudioEngine 挂点：起播延迟 + 停止松键 ===")


class FakeMix:
    def __init__(self):
        self.calls = []
        self.stops = 0

    def trigger(self, clip, gain=1.0, delay=0, group=None, max_voices=0,
                token=0, slot=-1):
        self.calls.append({"gain": gain, "delay": int(delay), "token": token, "slot": slot})
        return True

    def stop_all(self, fade=12.0):
        self.stops += 1

    def stop_token(self, token, fade=12.0):
        self.stops += 1

    def stop_slot(self, idx, fade=12.0):
        self.stops += 1
        return 1


class StubSetting:
    volume = 0.8
    pitch_mode = PITCH_NONE
    speed_mode = SPEED_NONE
    stop_prev = False
    pitch_step = 0.0
    pitch_fixed = 0.0
    pitch_limit = 0.0
    pitch_window_ms = 0.0
    speed_step = 0.0
    speed_limit = 0.0


class StubBank:
    def __init__(self):
        self.scfg = None

    def __len__(self):
        return 1

    def entry_at(self, idx):
        return None

    def setting_at(self, idx):
        return StubSetting()

    def full_at(self, idx):
        return "a.wav"

    def index_of_name(self, name):
        return -1

    def name_at(self, idx):
        return "a"


def mk_engine(am=None):
    eng = sr.AudioEngine.__new__(sr.AudioEngine)
    eng.cfg = dict(sr.DEFAULT_CONFIG)
    eng.fmt = sr._target_format()
    eng.bank = StubBank()
    eng.clips = [np.zeros((48000, 2), dtype=np.float32)]    # 1 秒
    eng.mixer = FakeMix()
    eng.cable = None
    eng._sink = object()
    eng._global_slots = {}
    eng._last_at = {}
    eng._pitch_now = {}
    eng._speed_now = {}
    eng._rnd_pitch = {}
    eng._stretch_cache = {}
    eng._combo_cache = {}
    eng._combo_last = {}
    eng._combo_step = {}
    eng._token_seq = 0
    eng.last_idx = None
    eng.last_by_wheel = {}
    eng.last_key = ""
    eng._cycle = -1
    eng.auto_mic = am
    return eng


RATE = sr._target_format().sampleRate()
pre_frames = int(round(120.0 * RATE / 1000.0))

am, cfg, inj, clk = mk()
eng = mk_engine(am)
ok = eng.play(0)
check(ok is True, "播放成功")
check(inj.events == [("down", VK_T)], "play() 开头按了开麦键", str(inj.events))
check(eng.mixer.calls and eng.mixer.calls[0]["delay"] == pre_frames,
      f"起播延迟 = 提前量 {pre_frames} 帧", str(eng.mixer.calls))
eng.stop_all()
check(inj.events[-1] == ("up", VK_T), "stop_all() 立刻松开", str(inj.events))

am, cfg, inj, clk = mk()
eng = mk_engine(am)
eng.play(0)
eng.stop_token(7)
check(inj.events[-1] == ("up", VK_T), "stop_token() 松开")

am, cfg, inj, clk = mk()
eng = mk_engine(am)
eng.play(0)
eng.stop_slot(0, 12.0, release_mic=False)
check(am.holding is True, "连击打断（release_mic=False）不松键")
eng.stop_slot(0)
check(inj.events[-1] == ("up", VK_T), "普通 stop_slot() 会松开")

am, cfg, inj, clk = mk()
eng = mk_engine(am)
eng.play(0)
eng.stop_named("不存在")
check(inj.events[-1] == ("up", VK_T), "条件停止键找不到槽位时也松开")

print("=== K. 组合：按整条时长算，持续按住 ===")
cd = ComboDef(cid="c1", name="test", items=[ComboItem(sound="a.wav", trig=TRIG_COMBO)])
am, cfg, inj, clk = mk()
eng = mk_engine(am)
clip = np.zeros((RATE * 2, 2), dtype=np.float32)      # 2 秒单项
eng._combo_clip = lambda cid, i, it, ir, is_: clip
ok = eng.play_combo(cd, from_row=0)
check(ok is True, "组合播放成功")
check(eng.mixer.calls and eng.mixer.calls[0]["delay"] == pre_frames,
      "组合起播同样带提前量延迟", str(eng.mixer.calls))
# 整条 2 秒 + 提前 0.12 + 尾部 0.2 → 应松于 1002.32
clk.add(2.0); am.tick()
check(am.holding is True, "组合还没播完+尾保持，不松")
clk.add(0.35); am.tick()
check(am.holding is False, "整条组合播完 + 尾部保持后松开")

am, cfg, inj, clk = mk(auto_mic_pre_ms=0, auto_mic_tail_ms=0)
eng = mk_engine(am)
check(eng.play(0) is True and eng.mixer.calls[0]["delay"] == 0,
      "提前量 0 → 不延迟起播", str(eng.mixer.calls))

eng = mk_engine(None)
check(eng.play(0) is True and eng.mixer.calls[0]["delay"] == 0,
      "没接自动开麦时行为完全不变")

print()
print("=" * 60)
if BAD:
    print(f"结果：{len(BAD)} 项失败 / 共 {len(OK) + len(BAD)} 项")
    for n in BAD:
        print("  FAIL", n)
    sys.exit(1)
print(f"结果：全部通过（{len(OK)} 项）")
