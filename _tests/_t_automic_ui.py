"""回归：自动开麦的界面接线（v0.9.4）。

守着几条线：
  · 打开自动开麦必先弹窗提示「可能被判为宏」，点取消就不生效
  · 勾选/方式/键/提前量/尾部/提前按住 都能写进配置，并被 AutoMic 立刻读到
  · 没勾开关时下面的控件也能点（只标「未开启」，不再整块置灰点不动）
全程离屏、沙箱配置，不碰真实文件，不真的按键。
跑法：python _tests/_t_automic_ui.py
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

import sr_roulette as sr  # noqa: E402
from auto_mic import AutoMic  # noqa: E402

FAILS: list[str] = []


def check(cond: bool, label: str, detail: str = "") -> None:
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f"  {detail}" if detail else ""))
    if not cond:
        FAILS.append(label)


class FakeInjector:
    def key_down(self, vk):
        return True

    def key_up(self, vk):
        return True

    def tap(self, vk):
        return True


def main() -> int:
    app = QApplication.instance() or QApplication([])
    tmp = Path(tempfile.mkdtemp(prefix="sr_automic_ui_"))
    for name in ("config.json", "sounds.json"):
        src = ROOT / name
        if src.exists():
            shutil.copy2(src, tmp / name)
    sr.CONFIG_PATH = tmp / "config.json"
    sr.SOUNDS_CONFIG_PATH = tmp / "sounds.json"
    sr.SOUNDS_DIR = tmp / "sounds"
    (tmp / "sounds").mkdir(exist_ok=True)

    import settings_window as sw  # noqa: E402

    cfg = sr.load_config()
    # 强制回到默认的关，别受本机 config.json 影响
    for k, v in {
        "auto_mic_enabled": False, "auto_mic_mode": "hold", "auto_mic_key": "",
        "auto_mic_pre_ms": 120, "auto_mic_tail_ms": 200, "auto_mic_prepress": False,
    }.items():
        cfg[k] = v
    scfg = sr.SoundsConfig(sr.SOUNDS_CONFIG_PATH)
    scfg.load()
    bank = sr.SoundBank(int(cfg["slots"]), scfg)
    win = sw.SettingsWindow(cfg, scfg, bank)
    win.close()
    page = win.page_mic

    print("1. 默认状态")
    check(page.chk_automic.isChecked() is False, "默认不勾")
    check(page.cmb_am_mode.currentData() == "hold", "默认方式=按住说话")
    check(page.cmb_am_mode.count() == 3, "三种方式都在（按住/切换/始终）")
    check(page.am_pre.slider.value() == 120, "提前量默认 120", str(page.am_pre.slider.value()))
    check(page.am_tail.slider.value() == 200, "尾部默认 200", str(page.am_tail.slider.value()))
    check(page.chk_am_prepress.isChecked() is False, "提前按住默认关")
    check(page.cmb_am_mode.isEnabled() and page.key_am.isEnabled()
          and page.am_pre.isEnabled() and page.am_tail.isEnabled()
          and page.chk_am_prepress.isEnabled(),
          "没开开关时下面的控件也始终能点（不置灰，想先选键再开也行）")
    check("未开启" in page._am_title.text(), "没开时标题上标着「未开启」",
          page._am_title.text())

    print("1b. 没开开关时先改着：照常存配置，但 AutoMic 不生效")
    page.key_am.edit._apply("t")
    page.am_pre.slider.setValue(150)
    app.processEvents()
    check(cfg.get("auto_mic_key") == "t" and int(cfg.get("auto_mic_pre_ms")) == 150,
          "没开时也能先把开麦键/提前量存好")
    am0 = AutoMic(cfg, sr.vk_of, injector=FakeInjector())
    check(am0.active() is False, "没开时 AutoMic 不激活（不会偷偷按键）")
    page.am_pre.slider.setValue(120)

    print("2. 打开时弹窗警告，点「取消」不生效")
    calls: list[tuple] = []
    real_confirm = sw.MicPage._confirm_automic

    def fake_no(self):
        calls.append(("ask",))
        return False

    def fake_yes(self):
        calls.append(("ask",))
        return True

    sw.MicPage._confirm_automic = fake_no
    page.chk_automic.setChecked(True)
    app.processEvents()
    check(len(calls) == 1, "勾上就弹了一次确认框")
    import inspect  # noqa: E402
    _src = inspect.getsource(real_confirm)
    check("宏" in _src and "风险" in _src, "确认框文案写明「可能被判定为宏」的风险")
    check("仍要开启" in _src and "取消" in _src, "确认框两个按钮写得清楚（仍要开启/取消）")
    check(page.chk_automic.isChecked() is False, "点取消 → 勾选框被退回")
    check(cfg.get("auto_mic_enabled") is False, "点取消 → 配置仍是 False")
    check("未开启" in page._am_title.text(), "点取消 → 标题仍是「未开启」")
    check(page.cmb_am_mode.isEnabled(), "点取消 → 下面的控件也能点")

    print("3. 点「仍要开启」才生效")
    sw.MicPage._confirm_automic = fake_yes
    page.chk_automic.setChecked(True)
    app.processEvents()
    check(len(calls) == 2, "再勾一次又弹了确认（不会记住别再弹）")
    check(page.chk_automic.isChecked() is True, "保持勾选")
    check(cfg.get("auto_mic_enabled") is True, "cfg 写进 True", str(cfg.get("auto_mic_enabled")))
    check("未开启" not in page._am_title.text(), "标题去掉「未开启」", page._am_title.text())

    print("4. 各项设置写入配置，AutoMic 立刻读得到")
    page.key_am.edit._apply("t")
    app.processEvents()
    check(cfg.get("auto_mic_key") == "t", "开麦键写入 t", str(cfg.get("auto_mic_key")))
    am = AutoMic(cfg, sr.vk_of, injector=FakeInjector())
    check(am.active() is True and am.vk() == 0x54, "AutoMic 立刻激活 T", str(am.vk()))
    check(am.pre_ms() == 120.0 and am.tail_ms() == 200.0, "默认提前量/尾部被读到")

    idx = page.cmb_am_mode.findData("toggle")
    page.cmb_am_mode.setCurrentIndex(idx)
    app.processEvents()
    check(cfg.get("auto_mic_mode") == "toggle" and am.mode() == "toggle",
          "模式切到切换式并同步", str(cfg.get("auto_mic_mode")))

    page.am_pre.slider.setValue(200)
    page.am_tail.slider.setValue(350)
    app.processEvents()
    check(int(cfg.get("auto_mic_pre_ms")) == 200, "提前量写进配置", str(cfg.get("auto_mic_pre_ms")))
    check(int(cfg.get("auto_mic_tail_ms")) == 350, "尾部保持写进配置", str(cfg.get("auto_mic_tail_ms")))
    check(am.pre_ms() == 200.0 and am.tail_ms() == 350.0, "AutoMic 立刻读到新时长")

    page.chk_am_prepress.setChecked(True)
    page.cmb_am_mode.setCurrentIndex(page.cmb_am_mode.findData("hold"))
    app.processEvents()
    check(cfg.get("auto_mic_prepress") is True and am.prepress() is True,
          "「呼出轮盘就提前按住」写入并读到")

    print("5. 「始终开麦」不激活模拟")
    page.cmb_am_mode.setCurrentIndex(page.cmb_am_mode.findData("always"))
    app.processEvents()
    check(cfg.get("auto_mic_mode") == "always" and am.active() is False,
          "始终开麦 → AutoMic 不按键")

    print("6. 写盘 / 读回")
    sr.save_config(cfg)
    back = sr.load_config()
    check(back.get("auto_mic_enabled") is True and back.get("auto_mic_key") == "t"
          and back.get("auto_mic_mode") == "always"
          and int(back.get("auto_mic_pre_ms")) == 200
          and int(back.get("auto_mic_tail_ms")) == 350
          and back.get("auto_mic_prepress") is True,
          "6 个自动开麦字段都存盘并读得回来")

    print("7. 关掉开关不需要警告，标题标回「未开启」")
    n_before = len(calls)
    page.chk_automic.setChecked(False)
    app.processEvents()
    check(len(calls) == n_before, "取消勾选不弹确认")
    check(cfg.get("auto_mic_enabled") is False, "cfg 变回 False")
    check("未开启" in page._am_title.text(), "标题标回「未开启」")
    check(page.cmb_am_mode.isEnabled() and page.am_pre.isEnabled(),
          "关掉后控件仍然能点（随时可以先调再开）")

    sw.MicPage._confirm_automic = real_confirm
    win.deleteLater()
    app.processEvents()
    shutil.rmtree(tmp, ignore_errors=True)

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
