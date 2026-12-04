#----------------------------------------
# Súbor: core/logic/pyqt_to_pyside.py
#----------------------------------------
import os
import sys
import types
import importlib
import importlib.util
from importlib.abc import MetaPathFinder, Loader


def _pyside_load_ui_mimic(uifile, baseinstance=None):
    """
    Napodobňuje správanie PyQt6.uic.loadUi pre PySide6.
    Používa vlastný QUiLoader, ktorý koreňový prvok mapuje priamo na baseinstance,
    takže nevznikajú osirelé widgety ani falošné referencie na interné C++ podobjekty.
    """
    from PySide6.QtUiTools import QUiLoader
    from PySide6.QtCore import QFile, QMetaObject, QDir, QObject

    class _UiLoader(QUiLoader):
        def __init__(self, target_instance):
            super().__init__(None)
            self._baseinstance = target_instance

        def _register_named_object(self, obj, name: str):
            if self._baseinstance is not None and name and not name.startswith("qt_"):
                if not hasattr(self._baseinstance, name):
                    setattr(self._baseinstance, name, obj)

        def createWidget(self, class_name, parent=None, name=""):
            if parent is None and self._baseinstance is not None:
                if name and not self._baseinstance.objectName():
                    self._baseinstance.setObjectName(name)
                return self._baseinstance

            widget = super().createWidget(class_name, parent, name)
            self._register_named_object(widget, name)
            return widget

        def createLayout(self, class_name, parent=None, name=""):
            layout = super().createLayout(class_name, parent, name)
            self._register_named_object(layout, name)
            return layout

        def createAction(self, parent=None, name=""):
            action = super().createAction(parent, name)
            self._register_named_object(action, name)
            return action

        def createActionGroup(self, parent=None, name=""):
            group = super().createActionGroup(parent, name)
            self._register_named_object(group, name)
            return group

    loader = _UiLoader(baseinstance)

    ui_dir = os.path.dirname(os.path.abspath(uifile))
    loader.setWorkingDirectory(QDir(ui_dir))

    ui_file = QFile(uifile)
    if not ui_file.open(QFile.OpenModeFlag.ReadOnly):
        raise RuntimeError(f"Nepodarilo sa otvoriť UI súbor: {uifile}")

    try:
        loaded_widget = loader.load(ui_file)
    finally:
        ui_file.close()
        loader._baseinstance = None

    if baseinstance is not None:
        for child in baseinstance.findChildren(QObject):
            name = child.objectName()
            if name and not name.startswith("qt_") and not hasattr(baseinstance, name):
                setattr(baseinstance, name, child)

        QMetaObject.connectSlotsByName(baseinstance)
        return baseinstance

    return loaded_widget


class PyQtToPySideFinder(MetaPathFinder, Loader):
    """
    Kľúčový zachytávač (Interceptor) importov.
    Kedykoľvek Python uvidí v kóde 'import PyQt6.XXX', táto trieda zasiahne
    a vráti mu 'PySide6.XXX'.
    """
    def find_spec(self, fullname, path, target=None):
        if fullname == 'PyQt6' or fullname.startswith('PyQt6.'):
            return importlib.util.spec_from_loader(
                fullname,
                self,
                is_package=(fullname == 'PyQt6')
            )
        return None

    def create_module(self, spec):
        pyside_name = spec.name.replace('PyQt6', 'PySide6')

        if pyside_name == 'PySide6.uic':
            fake_uic = types.ModuleType("PyQt6.uic")
            fake_uic.loadUi = _pyside_load_ui_mimic
            return fake_uic

        try:
            mod = importlib.import_module(pyside_name)
        except ImportError:
            raise ImportError(
                f"Nepodarilo sa preložiť '{spec.name}', ekvivalent '{pyside_name}' chýba v PySide6."
            )

        if pyside_name == 'PySide6.QtCore':
            if not hasattr(mod, "pyqtSignal"):
                mod.pyqtSignal = mod.Signal
            if not hasattr(mod, "pyqtSlot"):
                mod.pyqtSlot = mod.Slot

        if spec.name == 'PyQt6':
            proxy = types.ModuleType('PyQt6')
            proxy.__dict__.update(mod.__dict__)
            proxy.__name__ = 'PyQt6'
            proxy.__package__ = 'PyQt6'
            proxy.__path__ = getattr(mod, '__path__', [])

            fake_uic = types.ModuleType("PyQt6.uic")
            fake_uic.loadUi = _pyside_load_ui_mimic
            proxy.uic = fake_uic
            sys.modules['PyQt6.uic'] = fake_uic

            return proxy

        return mod

    def exec_module(self, module):
        pass


def _module_fully_available(dotted_name: str) -> bool:
    """
    Bezpečná náhrada za importlib.util.find_spec() pre dotované názvy
    (napr. "PyQt6.QtWidgets"), ktorá bezpečne odchytí ModuleNotFoundError.
    """
    try:
        return importlib.util.find_spec(dotted_name) is not None
    except ModuleNotFoundError:
        return False


def setup_qt_environment():
    has_pyqt6 = _module_fully_available("PyQt6.QtWidgets")
    has_pyside6 = _module_fully_available("PySide6.QtWidgets")

    if has_pyqt6:
        print("[Qt Framework] Detekovaný plný PyQt6. Aplikácia beží natívne.")
        return

    if has_pyside6:
        print("[Qt Framework] PyQt6 nenájdený. Aktivovaný PySide6 Most (Compatibility Bridge).")
        sys.meta_path.insert(0, PyQtToPySideFinder())
    else:
        print("\n" + "=" * 60)
        print("[KRITICKÁ CHYBA] Nebol nájdený žiadny grafický framework!")
        print("Musíš nainštalovať buď PyQt6 alebo PySide6 vo svojom Venv.")
        print("Príkaz: pip install PySide6")
        print("=" * 60 + "\n")
        sys.exit(1)