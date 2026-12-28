import sys


def is_kioku_ios(platform=None, qt_platform_name=None, qt_product_type=None) -> bool:
    if platform is None:
        platform = sys.platform
    if platform == "ios":
        return True

    if qt_platform_name is None:
        try:
            from aqt.qt import QGuiApplication

            qt_platform_name = QGuiApplication.platformName()
        except (ImportError, RuntimeError):
            pass
    if (qt_platform_name or "").lower() == "ios":
        return True

    if qt_product_type is None:
        try:
            from aqt.qt import QSysInfo

            qt_product_type = QSysInfo.productType()
        except (ImportError, RuntimeError):
            pass
    return (qt_product_type or "").lower() == "ios"


def is_mobile_mode(config_mode=None, **detect_kwargs) -> bool:
    if config_mode is None:
        from . import in_full_anki_with_gui

        config_mode = "auto"
        if in_full_anki_with_gui:
            try:
                from .config import gc

                config_mode = gc(["misc", "mobile mode"], "auto")
            except Exception:
                # Anki may still be initializing its add-on manager.
                config_mode = "auto"

    if config_mode == "on":
        return True
    if config_mode == "off":
        return False
    return is_kioku_ios(**detect_kwargs)
