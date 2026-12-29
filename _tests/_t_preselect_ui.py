"""回归：勾「预选模式」之后，值真的写进了配置（v0.9.3 漏接线的 bug）。

和「停止淡出」当初坏掉的是同一类：勾选框只显示状态、没接 `_push()`，
cfg 里一直是 False，轮询器读不到，长按松手照旧直接播。
配置全部走临时沙箱，不碰真实的 config.json / sounds.json。
跑法：python _tests/_t_preselect_ui.py
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

import sr_roulette as sr  # noqa: E402

FAILS: list[str] = []


def check(cond: bool, label: str, detail: str = "") -> None:
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f"  {detail}" if detail else ""))
    if not cond:
        FAILS.append(label)


def main() -> int:
    app = QApplication.instance() or QApplication([])
    tmp = Path(tempfile.mkdtemp(prefix="sr_presel_ui_"))
    shutil.copy2(ROOT / "config.json", tmp / "config.json")
    shutil.copy2(ROOT / "sounds.json", tmp / "sounds.json")
    sr.CONFIG_PATH = tmp / "config.json"
    sr.SOUNDS_CONFIG_PATH = tmp / "sounds.json"
    sr.SOUNDS_DIR = tmp / "sounds"
    (tmp / "sounds").mkdir(exist_ok=True)

    from settings_window import SettingsWindow  # noqa: E402

    cfg = sr.load_config()
    cfg["preselect_mode"] = False
    scfg = sr.SoundsConfig(sr.SOUNDS_CONFIG_PATH)
    scfg.load()
    bank = sr.SoundBank(int(cfg["slots"]), scfg)
    win = SettingsWindow(cfg, scfg, bank)
    win.close()
    page = win.page_key

    print("1. 勾选框直接改配置")
    check(cfg.get("preselect_mode") is False, "初始是关的")
    check(page.chk_preselect.isChecked() is False, "复选框初始未勾")
    page.chk_preselect.setChecked(True)
    app.processEvents()
    check(cfg.get("preselect_mode") is True,
          "勾上之后 cfg 里同步变成 True", str(cfg.get("preselect_mode")))
    page.chk_preselect.setChecked(False)
    app.processEvents()
    check(cfg.get("preselect_mode") is False,
          "取消勾选也同步", str(cfg.get("preselect_mode")))

    print("2. 轮询器马上就能读到（同一份 dict，不用重启）")
    poller = sr.InputPoller(cfg, None, None, None)
    check(poller._preselect() is False, "关着时 _preselect() 是 False")
    page.chk_preselect.setChecked(True)
    app.processEvents()
    check(poller._preselect() is True, "勾上立刻变 True")

    print("3. 写盘也带上了")
    sr.save_config(cfg)
    reloaded = sr.load_config()
    check(bool(reloaded.get("preselect_mode")) is True,
          "config.json 里存下了 preselect_mode", str(reloaded.get("preselect_mode")))
    page.chk_preselect.setChecked(False)
    app.processEvents()
    sr.save_config(cfg)
    check(bool(sr.load_config().get("preselect_mode")) is False,
          "关掉之后写盘也是 False")

    print("4. 只改预选模式时，其他快捷键配置没被顺手改坏")
    check(str(cfg.get("hotkey", "") or "") != "", "主呼出键还在", str(cfg.get("hotkey")))
    check(str(cfg.get("tap_action", "auto")) in ("auto", "none", "next"),
          "轻按动作还是合法值", str(cfg.get("tap_action")))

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
