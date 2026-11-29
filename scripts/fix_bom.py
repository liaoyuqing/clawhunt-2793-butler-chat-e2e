"""给 PowerShell 5.1 用的脚本补 UTF-8 BOM。

PS 5.1 读无 BOM 的 UTF-8 文件会按本地代码页解码，中文路径直接乱码。
用法：python scripts/fix_bom.py e2e/run_e2e.ps1
"""
import sys
from pathlib import Path

for name in sys.argv[1:]:
    path = Path(name)
    text = path.read_text(encoding="utf-8-sig")
    path.write_text(text, encoding="utf-8-sig")
    print("normalized", name)
