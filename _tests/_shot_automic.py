"""沙箱渲染「麦克风」页：看自动开麦卡片的排版。

必须先沙箱：SettingsWindow 里任何控件改动都会立刻写盘。
WA_DontShowOnScreen：不出现在屏幕上、不抢焦点。
"""

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFontDatabase  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402

import sr_roulette as sr  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="sr_shot_am_"))
shutil.copy2(ROOT / "sounds.json", TMP / "sounds.json")
shutil.copy2(ROOT / "config.json", TMP / "config.json")
sr.SOUNDS_CONFIG_PATH = TMP / "sounds.json"
sr.CONFIG_PATH = TMP / "config.json"

from settings_window import SettingsWindow  # noqa: E402


def pump(app, n=8):
    for _ in range(n):
        app.processEvents()


def main() -> int:
    app = QApplication(sys.argv[:1])
    QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyh.ttc")
    QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyhbd.ttc")

    cfg = sr.load_config()
    cfg["auto_mic_enabled"] = True
    cfg["auto_mic_key"] = "t"
    scfg = sr.SoundsConfig(sr.SOUNDS_CONFIG_PATH)
    scfg.load()
    bank = sr.SoundBank(int(cfg["slots"]), scfg)

    w = SettingsWindow(cfg, scfg, bank)
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.resize(1280, 1000)
    w.show()
    pump(app, 12)

    out_dir = ROOT / "_tests"
    w.tabs.setCurrentIndex(3)   # 麦克风
    pump(app)
    page = w.tabs.currentWidget()
    sa = page.findChild(QScrollArea)
    page.grab().save(str(out_dir / "_shot_automic_top.png"))
    print("麦克风页（顶部）已出图")
    if sa is not None:
        bar = sa.verticalScrollBar()
        bar.setValue(int(bar.maximum() * 0.40))
        pump(app)
        page.grab().save(str(out_dir / "_shot_automic_card.png"))
        print("麦克风页（中段：自动开麦卡片）已出图")
    shutil.rmtree(TMP, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
