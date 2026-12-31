"""允许 ``python -m lingshu`` 直接调用命令行（等价于 ``lingshu`` 命令）。

这样在仓库根目录开发时无需重新安装，也能跑最新源码：
    python -m lingshu rx check --input 处方.xlsx
"""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
