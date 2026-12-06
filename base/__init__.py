"""项目公共配置与日志入口。"""

from base.config import Config, config
from base.logger import logger, setup_logger
from base.scipy_compat import enable_scipy_propack_compat

enable_scipy_propack_compat()

__all__ = [
    "Config",
    "config",
    "logger",
    "setup_logger",
    "enable_scipy_propack_compat",
]
