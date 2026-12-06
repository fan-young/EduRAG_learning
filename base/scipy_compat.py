"""兼容 macOS 新版 dyld 与旧版 SciPy PROPACK 扩展。

SciPy 1.15 的 ARM64 PROPACK 二进制在部分新版 macOS 上无法加载。EduRAG
不使用 ``svds(..., solver='propack')``，但 SciPy 会在导入稀疏矩阵模块时
提前加载它。这里为该未使用的可选求解器提供占位模块。
"""

from __future__ import annotations

import sys
import types
from importlib.metadata import PackageNotFoundError, version


def enable_scipy_propack_compat() -> None:
    if sys.platform != "darwin":
        return
    module_name = "scipy.sparse.linalg._svdp"
    if module_name in sys.modules:
        return
    try:
        scipy_version = tuple(int(part) for part in version("scipy").split(".")[:2])
    except (PackageNotFoundError, ValueError):
        return
    if scipy_version >= (1, 17):
        return

    stub = types.ModuleType(module_name)

    def _svdp(*_args, **_kwargs):
        raise RuntimeError(
            "当前 macOS/Python 组合不支持 SciPy 的 PROPACK 求解器；"
            "请改用默认 ARPACK 求解器"
        )

    stub._svdp = _svdp
    stub.__all__ = ["_svdp"]
    sys.modules[module_name] = stub
