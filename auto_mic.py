"""自动开麦（v0.9.4）：播声音时自动按/松游戏的语音键。

⚠ 这是全程序唯一会「模拟按键」的模块，默认关闭（cfg["auto_mic_enabled"]）。
开启后通过 Windows SendInput 发出你指定那个键的按下/松开事件：
  · hold   —— 按住说话：按下开麦键，保持到声音播完（+ 尾部保持），再松开
  · toggle —— 切换式：按一下开麦，播完再按一下关
  · always —— 始终开麦：不需要模拟，程序什么都不做

提前量（auto_mic_pre_ms）：按下开麦键后先等这么久再让声音出来 —— 游戏从收到
按键到真正打开麦克风有延迟，不先按就会被切掉开头。这段等待由 AudioEngine
通过给波形加起播延迟（Mixer.trigger 的 delay）实现，不改任何播放时序代码。
尾部保持（auto_mic_tail_ms）：声音播完后继续按住这么久再松，防止收尾被切掉。
最长保持（LONGEST_S）：安全阀，不管声音多长，按住超过这个时长一定松开。

本模块不依赖 Qt：主程序用一个 QTimer 每隔二三十毫秒调一次 tick() 即可。
状态机的时间全部走注入的 clock（默认 time.monotonic），测试可以用假时钟。
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

# ---------------------------------------------------------------- SendInput

_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


class SendInputInjector:
    """真按键注入：Windows SendInput。

    只能发给前台窗口；本程序带管理员清单，所以也能发给管理员权限的游戏。
    """

    def __init__(self) -> None:
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SendInput.argtypes = (
            wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int,
        )
        self._user32.SendInput.restype = wintypes.UINT
        self._user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
        self._user32.MapVirtualKeyW.restype = wintypes.UINT

    def _send(self, vk: int, flags: int) -> bool:
        try:
            inp = _INPUT()
            inp.type = _INPUT_KEYBOARD
            inp.ki.wVk = int(vk)
            inp.ki.wScan = int(self._user32.MapVirtualKeyW(int(vk), 0))
            inp.ki.dwFlags = int(flags)
            n = self._user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
            return n == 1
        except Exception:
            return False

    def key_down(self, vk: int) -> bool:
        return self._send(vk, 0)

    def key_up(self, vk: int) -> bool:
        return self._send(vk, _KEYEVENTF_KEYUP)

    def tap(self, vk: int) -> bool:
        a = self.key_down(vk)
        b = self.key_up(vk)
        return a and b


# ---------------------------------------------------------------- 状态机

# 开麦键只认键盘键：vk_of() 对不认识的键会退回默认值（Y），这里自己把一道关，
# 鼠标键 / 滚轮 / 手柄 / 组合键 / 乱写的名字一律不接。
_KEY_NAMES = {
    "space", "tab", "enter", "esc", "capslock", "shift", "ctrl", "alt",
    "win", "lwin", "rwin", "up", "down", "left", "right", "insert", "home",
    "end", "pageup", "pagedown", "numlock", "num_mul", "num_add", "num_sub",
    "num_dot", "num_div", "printscreen", "scrolllock", "pause", "menu",
    "lshift", "rshift", "lctrl", "rctrl", "lalt", "ralt",
    "comma", "period", "slash", "semicolon", "quote", "minus", "equal",
    "lbracket", "rbracket", "backslash", "backquote",
}
_KEY_NAMES.update(f"f{i}" for i in range(1, 25))
_KEY_NAMES.update(f"num{i}" for i in range(10))


class AutoMic:
    """自动开麦状态机（见模块文档）。无 Qt、无设备依赖，注入器与时钟可换。"""

    MODES = ("hold", "toggle", "always")
    LONGEST_S = 30.0            # 最长保持（安全阀，防卡键）

    def __init__(self, cfg, resolve_vk, injector=None, clock=None, log=None):
        self.cfg = cfg
        self._resolve_vk = resolve_vk
        self.injector = injector if injector is not None else SendInputInjector()
        self.clock = clock if clock is not None else time.monotonic
        self._log = log
        # ---- 状态 ----
        self.holding = False        # 本程序当前是否处于"已按/已开"状态
        self._preheld = False       # 是否只是"呼出轮盘就提前按住"，还没播
        self._pressed_at = 0.0      # 按下（/开麦）的时刻
        self._ready_at = 0.0        # 提前量结束、游戏那边该开始收音的时刻
        self._release_at: float | None = None
        self._held_vk = 0           # 按下时用的那个 vk（松手必须还给它，不能跟着配置跑）
        self._warned = ""           # 注入失败的日志去重

    # ---- 配置读取 ----
    def enabled(self) -> bool:
        return bool(self.cfg.get("auto_mic_enabled", False))

    def mode(self) -> str:
        m = str(self.cfg.get("auto_mic_mode", "hold") or "hold").strip().lower()
        return m if m in self.MODES else "hold"

    def key(self) -> str:
        return str(self.cfg.get("auto_mic_key", "") or "").strip().lower()

    def key_usable(self) -> bool:
        """开麦键必须是单个键盘键（鼠标/滚轮/手柄/组合键不支持模拟）。"""
        k = self.key()
        if not k or "+" in k:
            return False
        if len(k) == 1 and k.isalnum():
            return k.isascii()
        return k in _KEY_NAMES

    def vk(self) -> int:
        if not self.key_usable():
            return 0
        try:
            return int(self._resolve_vk(self.key()) or 0)
        except Exception:
            return 0

    def _num(self, key: str, default: float, lo: float, hi: float) -> float:
        try:
            v = float(self.cfg.get(key, default))
        except Exception:
            v = default
        return max(lo, min(hi, v))

    def pre_ms(self) -> float:
        return self._num("auto_mic_pre_ms", 120.0, 0.0, 2000.0)

    def tail_ms(self) -> float:
        return self._num("auto_mic_tail_ms", 200.0, 0.0, 5000.0)

    def prepress(self) -> bool:
        return bool(self.cfg.get("auto_mic_prepress", False))

    # ---- 有效条件 ----
    def active(self) -> bool:
        """会不会真的去按键：开着 + 不是「始终开麦」+ 键可用。"""
        if not self.enabled():
            return False
        if self.mode() == "always":
            return False
        return self.vk() > 0

    def owns_vk(self, vk: int) -> bool:
        """这个 vk 当前是不是本程序模拟按着的 —— 按键轮询要把它当"没按"。"""
        return bool(self.holding and self.active()
                    and int(vk) == int(self._held_vk or self.vk()))

    # ---- 注入 ----
    def _say(self, msg: str) -> None:
        if self._log is not None and msg != self._warned:
            self._warned = msg
            try:
                self._log(msg)
            except Exception:
                pass

    def _do_press(self, vk: int) -> None:
        try:
            if self.mode() == "toggle":
                ok = self.injector.tap(vk)
            else:
                ok = self.injector.key_down(vk)
        except Exception as exc:
            ok = False
            self._say(f"[voice] 模拟按键失败: {exc}")
        if not ok:
            self._say("[voice] SendInput 没发出去（可能被系统或前台窗口权限拦住）")

    def _do_release(self, vk: int) -> None:
        try:
            if self.mode() == "toggle":
                self.injector.tap(vk)
            else:
                self.injector.key_up(vk)
        except Exception as exc:
            self._say(f"[voice] 松开开麦键失败: {exc}")

    # ---- 时序 ----
    def _start(self, now: float) -> None:
        vk = self.vk()
        self._held_vk = vk
        self._do_press(vk)
        self.holding = True
        self._preheld = False
        self._pressed_at = now
        self._ready_at = now + self.pre_ms() / 1000.0
        self._release_at = None

    def prehold(self) -> None:
        """呼出轮盘时就提前按住（仅 hold 模式 + 「提前按住」选项开着）。

        呼出到真正选完松手通常要几百毫秒，足够覆盖提前量，所以出声时不用再等。
        但轮盘开着这段时间游戏已经在听环境音 —— 这是这个选项的代价。
        """
        if not (self.active() and self.mode() == "hold" and self.prepress()):
            return
        if self.holding:
            return
        now = self.clock()
        self._start(now)
        self._preheld = True
        # 兜底：万一取消路径没走到，最长保持到点也会自己松开
        self._release_at = now + self.LONGEST_S

    def before_play(self, dur_s: float) -> float:
        """出声前调用：安排开麦，返回「还要先等多少毫秒再出声」。"""
        if not self.active():
            return 0.0
        try:
            dur = max(0.0, float(dur_s))
        except Exception:
            dur = 0.0
        now = self.clock()
        if not self.holding:
            self._start(now)
        elif self._preheld:
            self._preheld = False
            self._release_at = None
            # 已经提前按了一会儿：余额不足时才需要再等
        self._preheld = False
        ready = max(self._ready_at, now)
        delay_ms = max(0.0, (ready - now) * 1000.0)
        until = ready + dur + self.tail_ms() / 1000.0
        limit = self._pressed_at + self.LONGEST_S   # 从按下那一刻起算的安全上限
        if until > limit:
            until = limit
        if self._release_at is None or until > self._release_at:
            self._release_at = until
        return delay_ms

    def cancel_prehold(self) -> None:
        """轮盘取消 / 没选音效：把只是提前按住的那次松开。"""
        if self.holding and self._preheld:
            self._release(self.clock())

    def stop_now(self) -> None:
        """声音被停掉（停止键 / 暂停 / 中空松手）：立刻松开关麦。"""
        if self.holding:
            self._release(self.clock())
        else:
            self._release_at = None

    def tick(self, now: float | None = None) -> None:
        """主循环定时调用：到点松手；中途把开关/键/模式改了也在这里收尾。"""
        now = self.clock() if now is None else float(now)
        if not self.holding:
            return
        if (not self.enabled() or self.mode() == "always"
                or not self.key_usable()):
            self._release(now)
            return
        if self._release_at is not None and now >= self._release_at:
            self._release(now)

    def shutdown(self) -> None:
        """程序退出：不管什么状态都松开，绝不能留下一个按住的键。"""
        if self.holding:
            self._release(self.clock())

    def _release(self, now: float) -> None:
        vk = self._held_vk or self.vk()
        self._do_release(vk)
        self.holding = False
        self._preheld = False
        self._pressed_at = 0.0
        self._ready_at = 0.0
        self._release_at = None
        self._held_vk = 0
