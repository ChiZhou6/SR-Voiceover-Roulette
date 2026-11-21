"""回归：托盘「重新扫描」之后，已打开的设置窗口要跟着刷（v0.9.3 补丁）。

用户报的现象：往 sounds 里丢了新文件，右键托盘扫描，设置窗口的音效库纹丝不动，
必须关掉程序重开才看得见。原因是音效库只在窗口打开那一刻扫一次目录，
而扫描按钮以前只重载了引擎、没通知界面。

这里模拟的就是那条线：加文件 -> 调主程序用的刷新钩子 on_wheel_switched()
-> 音效库里必须出现新文件。

跑法：python _tests/_t_rescan_ui.py
"""

import os
import shutil
import sys
import tempfile
import wave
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


def make_wav(path: Path, seconds: float = 0.05) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * seconds))


def lib_cells(page):
    """音效库里现在的格子（只取装着音效的那些，跳过分组标题/空提示）。"""
    out = []
    for i in range(page.grid.count()):
        w = page.grid.itemAt(i).widget()
        if w is not None and hasattr(w, "path"):
            out.append((w.path.name, getattr(w, "on_wheel", None)))
    return out


def main() -> int:
    app = QApplication.instance() or QApplication([])
    tmp = Path(tempfile.mkdtemp(prefix="sr_rescan_ui_"))
    old_dir = sr.SOUNDS_DIR
    try:
        shutil.copy2(ROOT / "config.json", tmp / "config.json")
        sr.CONFIG_PATH = tmp / "config.json"
        sr.SOUNDS_CONFIG_PATH = tmp / "sounds.json"      # 全新：走"首次运行"全上盘
        sr.SOUNDS_DIR = tmp / "sounds"
        make_wav(sr.SOUNDS_DIR / "a.wav")

        from settings_window import SettingsWindow  # noqa: E402

        cfg = sr.load_config()
        scfg = sr.SoundsConfig(sr.SOUNDS_CONFIG_PATH)
        scfg.load()
        bank = sr.SoundBank(int(cfg["slots"]), scfg)
        win = SettingsWindow(cfg, scfg, bank)
        page = win.page_lib

        print("1. 窗口刚开：只有 a.wav")
        cells = lib_cells(page)
        check([n for n, _ in cells] == ["a.wav"], "音效库列出 a.wav", str(cells))
        check(cells and cells[0][1] is True, "a.wav 标记成已在轮盘上", str(cells))

        print()
        print("2. 往 sounds 里丢一个新文件（模拟用户在资源管理器里粘贴）")
        make_wav(sr.SOUNDS_DIR / "b.wav")
        check([n for n, _ in lib_cells(page)] == ["a.wav"],
              "不刷新的话界面还是旧的（这就是用户看到的\u201c没反应\u201d）")

        print()
        print("3. 走主程序「重新扫描」后调的刷新钩子")
        bank.reload()
        win.on_wheel_switched()
        app.processEvents()
        names = [n for n, _ in lib_cells(page)]
        check("b.wav" in names, "音效库出现 b.wav", str(names))
        check(len(bank) == 1, "b.wav 不会自动上轮盘（设计如此）", str(len(bank)))
        on_wheel = dict(lib_cells(page)).get("b.wav")
        check(on_wheel is False, "b.wav 标记成还没上盘", str(on_wheel))

        print()
        print("4. 删掉文件再刷：格子要消失")
        os.remove(sr.SOUNDS_DIR / "b.wav")
        bank.reload()
        win.on_wheel_switched()
        app.processEvents()
        names = [n for n, _ in lib_cells(page)]
        check("b.wav" not in names, "删掉的文件从音效库消失", str(names))

        win.close()
    finally:
        sr.SOUNDS_DIR = old_dir
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    print("=" * 56)
    if FAILS:
        print(f"失败 {len(FAILS)} 项：")
        for f in FAILS:
            print("  -", f)
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
