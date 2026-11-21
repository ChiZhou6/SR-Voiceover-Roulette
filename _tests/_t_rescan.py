"""回归：托盘「重新扫描 sounds 目录」——未上盘统计（v0.9.3 补丁）。

盯的是：轮盘是"从目录里挑出来的一部分"，新文件不自动上盘，
所以扫描后必须能说出"还有几个没上轮盘"，否则用户只看到按钮像没反应。

跑法：python _t_rescan.py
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

import sr_roulette as sr  # noqa: E402
from sounds_config import SoundsConfig  # noqa: E402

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


def make_wav(path: Path, seconds: float = 0.05) -> None:
    """造一个真能被扫到的 wav（扫描只看扩展名，但保持文件内容合法更接近真实）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * seconds))


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="sr_rescan_"))
    old_dir = sr.SOUNDS_DIR
    try:
        snd = tmp / "sounds"
        snd.mkdir()
        sr.SOUNDS_DIR = snd
        cfg_path = tmp / "sounds.json"

        print("=== A 全新配置：磁盘上的都算上盘 ===")
        make_wav(snd / "a.wav")
        make_wav(snd / "b.wav")
        scfg = SoundsConfig(cfg_path)
        scfg.load()
        bank = sr.SoundBank(sr.MAX_SLOTS, scfg)
        check(len(bank) == 2, "首次运行把两个音效排上轮盘", str(len(bank)))
        check(sr.off_wheel_names(scfg) == [], "没有「没上盘」的音效",
              str(sr.off_wheel_names(scfg)))

        print()
        print("=== B 新丢一个文件：不上盘，但必须被数出来 ===")
        make_wav(snd / "c.wav")
        bank.reload()
        check(len(bank) == 2, "新文件不会自动上轮盘（设计如此）", str(len(bank)))
        pending = sr.off_wheel_names(scfg)
        check(pending == ["c.wav"], "统计到 1 个没上盘的", str(pending))

        print()
        print("=== C 手动拖上轮盘之后：不再算没上盘 ===")
        scfg.add("c.wav")
        scfg.save()
        bank.reload()
        check(len(bank) == 3, "拖上盘之后是 3 格", str(len(bank)))
        check(sr.off_wheel_names(scfg) == [], "上盘就不算没上盘",
              str(sr.off_wheel_names(scfg)))

        print()
        print("=== D 只挂在别的轮盘上：也算在用 ===")
        make_wav(snd / "d.wav")
        alt = scfg.new_wheel(copy_current=False)
        scfg.switch_wheel(alt.wid)
        scfg.order = ["d.wav"]
        scfg.save()
        check(sr.off_wheel_names(scfg) == [],
              "别的盘上有它，不该报「没上盘」" + str(sr.off_wheel_names(scfg)))
        scfg.switch_wheel(scfg.wheels[0].wid)

        print()
        print("=== E 勾了全局通用并绑了键：不在轮盘上也不算没上盘 ===")
        make_wav(snd / "e.wav")
        scfg.order = ["a.wav", "b.wav", "c.wav"]
        st = scfg.setting_any("e.wav")
        st.global_hotkey = True
        st.hotkey = "f9"
        check(sr.off_wheel_names(scfg) == [], "全局音效不算没上盘",
              str(sr.off_wheel_names(scfg)))
        st.global_hotkey = False
        st.hotkey = ""
        check(sr.off_wheel_names(scfg) == ["e.wav"],
              "取消全局后重新算没上盘", str(sr.off_wheel_names(scfg)))

        print()
        print("=== F 删掉文件：从轮盘撤掉，也不再算没上盘 ===")
        os.remove(snd / "c.wav")
        bank.reload()
        check(len(bank) == 2, "删掉的文件从轮盘消失", str(len(bank)))
        check("c.wav" not in sr.off_wheel_names(scfg), "删掉的不会算进没上盘",
              str(sr.off_wheel_names(scfg)))

        print()
        print("=== G 子文件夹里的音效：键带相对路径 ===")
        make_wav(snd / "整活" / "x.wav")
        pending = sr.off_wheel_names(scfg)
        check("整活/x.wav" in pending, "子目录音效用相对路径作键", str(pending))

        print()
        print("=== H 扫描全空时不炸（目录读不到的兜底）===")
        empty = tmp / "empty"
        empty.mkdir()
        sr.SOUNDS_DIR = empty
        check(sr.off_wheel_names(scfg) == [], "扫不到文件时返回空表",
              str(sr.off_wheel_names(scfg)))

    finally:
        sr.SOUNDS_DIR = old_dir
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    print("=" * 56)
    print(f"通过 {len(OK)} 项，失败 {len(BAD)} 项")
    if BAD:
        for n in BAD:
            print("  FAIL:", n)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
