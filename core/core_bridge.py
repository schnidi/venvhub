# -*- coding: utf-8 -*-
#----------------------------------------------------
# Súbor: core/core_bridge.py
# Centrálny Most (Bridge / Service Locator)
# Prepája nízkoúrovňovú logiku s dátovými stavmi jadra.
#----------------------------------------------------

from typing import Any
from core.core_states import (
    CoreService, 
    IDEType, 
    IDEStatus, 
    IDEProfileMode, 
    LanguageStatus, 
    PythonOrigin, 
    PythonPipStatus, 
    PythonDetectorStatus, 
    UVStatus
)
from core.logic.vscode_user.sluzby.ide_paths import IDEPaths
from core.logic.sluzby.language_bridge import LanguageBridge


class CoreBridge:
    """Centrálny register a most jadra."""

    _services: dict[CoreService, Any] = {}

    @classmethod
    def register_service(cls, key: CoreService, service_instance: Any) -> None:
        """Zaregistruje inštanciu alebo triedu služby do jadra."""
        cls._services[key] = service_instance

    @classmethod
    def get_service(cls, key: CoreService) -> Any:
        """Vráti zaregistrovanú službu podľa kľúča."""
        return cls._services.get(key)

    # =========================================================================
    # AUDIT A DIAGNOSTIKA
    # =========================================================================
    
    @classmethod
    def audit_services(cls) -> list[str]:
        """Vráti zoznam všetkých aktívne zaregistrovaných služieb v jadre."""
        print("\n--- [CoreBridge AUDIT ŠTART] ---")
        registered = []

        lazy_services = {
            CoreService.PACKAGE_UPDATE, 
            CoreService.PACKAGE_OPERATIONS, 
            CoreService.EDITABLE_OPERATIONS,
            CoreService.LOCAL_LINKER,
            CoreService.PORTABILITY_GUARD,
            CoreService.PYTHON_DETECTOR,
            CoreService.UV_DETECTOR,
            CoreService.REQUIREMENTS_SYNC,
        }
        
        for service_enum in CoreService:
            if service_enum in cls._services:
                registered.append(service_enum.value)
                print(f"[CoreBridge] ✅ Služba '{service_enum.value}' je pripravená.")
            elif service_enum in lazy_services:
                registered.append(service_enum.value)
                print(f"[CoreBridge] ⚡ Služba '{service_enum.value}' je pripravená (LAZY).")
            else:
                print(f"[CoreBridge] ❌ POZOR: Služba '{service_enum.value}' NIE JE registrovaná!")
                
        print("--- [CoreBridge AUDIT KONIEC] ---\n")
        return registered

    # =========================================================================
    # PREKLAD NÍZKEJ ÚROVNE NA DÁTOVÉ STAVY (Enumy pre IDE)
    # =========================================================================
    @classmethod
    def get_ide_state(cls, ide_type: str | IDEType, portable_path: str = "", users_root: str = "", active_user_id: str = "") -> dict:
        ide_str = ide_type.value if isinstance(ide_type, IDEType) else str(ide_type)
        ide_key = "cursor" if str(ide_str).lower().endswith("cursor") else "vscode"

        # Získanie dát z jednotného kontraktu IDEPaths
        paths_data = IDEPaths.get_paths(
            portable_path=portable_path,
            users_root=users_root,
            active_user_id=active_user_id
        )
        ide_info = paths_data.get(ide_key, {})

        status_map = {
            "portable": IDEStatus.PORTABLE,
            "system": IDEStatus.SYSTEM,
            "not_found": IDEStatus.NOT_FOUND
        }
        mode_map = {
            "custom": IDEProfileMode.CUSTOM_PROFILE,
            "system_default": IDEProfileMode.SYSTEM_DEFAULT
        }

        raw_status = ide_info.get("exe_source", "not_found")
        raw_mode = ide_info.get("profile_source", "system_default")

        final_status = status_map.get(raw_status, IDEStatus.NOT_FOUND)
        final_mode = mode_map.get(raw_mode, IDEProfileMode.SYSTEM_DEFAULT)
        final_ide_type = IDEType.CURSOR if ide_key == "cursor" else IDEType.VSCODE

        return {
            "ide_type": final_ide_type,
            "status": final_status,
            "is_ready": (final_status != IDEStatus.NOT_FOUND),
            "executable": ide_info.get("exe_path"),
            "profile_mode": final_mode,
            "user_data_dir": ide_info.get("user_data_dir", ""),
            "extensions_dir": ide_info.get("extensions_dir", "")
        }

    # =========================================================================
    # SPOJOVATEĽ PRE JAZYK
    # =========================================================================
    @classmethod
    def translate(cls, key: str, default: str = None) -> str:
        return LanguageBridge.translate(key, default)

    @classmethod
    def load_language(cls, lang_code: str = "auto") -> LanguageStatus:
        return LanguageBridge.load_language(lang_code)

    @classmethod
    def translate_window(cls, window: Any) -> None:
        LanguageBridge.translate_window(window)

    @classmethod
    def get_current_language(cls) -> str:
        return LanguageBridge.get_current_language()

    @classmethod
    def connect_language_changed(cls, slot) -> None:
        LanguageBridge.connect_language_changed(slot)

    @classmethod
    def disconnect_language_changed(cls, slot) -> None:
        LanguageBridge.disconnect_language_changed(slot)

    # =========================================================================
    # LAZY SLUŽBA PRE AKTUALIZÁCIU BALÍČKOV (PACKAGE_UPDATE)
    # =========================================================================
    @classmethod
    def _get_package_update_service(cls):
        service = cls.get_service(CoreService.PACKAGE_UPDATE)
        if service is None:
            from core.logic.sluzby.venv.package_update import PackageUpdateService
            cls.register_service(CoreService.PACKAGE_UPDATE, PackageUpdateService)
            service = PackageUpdateService
        return service

    @classmethod
    def update_all_packages(cls, venv_path: str, core=None, manager_type: str = "pip", log_callback=None) -> bool:
        service = cls._get_package_update_service()
        return service.update_all(venv_path, core, manager_type, log_callback)

    # =========================================================================
    # LAZY SLUŽBA PRE INŠTALÁCIU / ODINŠTALÁCIU (PACKAGE_OPERATIONS)
    # =========================================================================
    @classmethod
    def _get_package_operations_service(cls):
        service = cls.get_service(CoreService.PACKAGE_OPERATIONS)
        if service is None:
            from core.logic.sluzby.venv.pack_inst_unis import PackageOperationsService
            cls.register_service(CoreService.PACKAGE_OPERATIONS, PackageOperationsService)
            service = PackageOperationsService
        return service

    @classmethod
    def install_packages(cls, core, venv_path: str, packages: list[str], log_callback=print, status_callback=None):
        service = cls._get_package_operations_service()
        return service.install_packages(core, venv_path, packages, log_callback, status_callback)

    @classmethod
    def uninstall_packages(
        cls, 
        core, 
        venv_path: str, 
        packages: list[str], 
        log_callback=print, 
        status_callback=None,
        operation_state=None
    ):
        service = cls._get_package_operations_service()
        if operation_state is not None:
            return service.uninstall_packages(
                core, venv_path, packages, log_callback, status_callback, operation_state=operation_state
            )
        return service.uninstall_packages(core, venv_path, packages, log_callback, status_callback)

    # =========================================================================
    # LAZY SLUŽBA PRE EDITOVATEĽNÉ BALÍČKY PIP -E (EDITABLE_OPERATIONS)
    # =========================================================================
    @classmethod
    def _get_editable_operations_service(cls):
        service = cls.get_service(CoreService.EDITABLE_OPERATIONS)
        if service is None:
            from core.logic.sluzby.venv.editable_service import EditableOperationsService
            cls.register_service(CoreService.EDITABLE_OPERATIONS, EditableOperationsService)
            service = EditableOperationsService
        return service

    @classmethod
    def list_editable_packages(cls, venv_path: str, manager_type: str = "pip") -> list[dict]:
        service = cls._get_editable_operations_service()
        return service.list_editable_packages(venv_path, manager_type)

    @classmethod
    def install_editable_package(cls, core, venv_path: str, target_path: str, log_callback=print, status_callback=None):
        service = cls._get_editable_operations_service()
        return service.install_editable_package(core, venv_path, target_path, log_callback, status_callback)

    @classmethod
    def uninstall_editable_package(cls, core, venv_path: str, package_name: str, log_callback=print, status_callback=None):
        service = cls._get_editable_operations_service()
        return service.uninstall_editable_package(core, venv_path, package_name, log_callback, status_callback)

    # =========================================================================
    # LAZY SLUŽBA PRE LOKÁLNY LINKER (LOCAL_LINKER)
    # =========================================================================
    @classmethod
    def _get_local_linker_service(cls):
        service = cls.get_service(CoreService.LOCAL_LINKER)
        if service is None:
            from core.logic.sluzby.venv.linker_service import LocalLinkerService
            cls.register_service(CoreService.LOCAL_LINKER, LocalLinkerService)
            service = LocalLinkerService
        return service

    @classmethod
    def apply_local_links(cls, core, venv_path: str, selected_items: list[dict], log_callback=print, status_callback=None):
        service = cls._get_local_linker_service()
        return service.apply_links(core, venv_path, selected_items, log_callback, status_callback)

    # =========================================================================
    # LAZY SLUŽBA PRE OCHRANU PRENOSNOSTI (PORTABILITY_GUARD)
    # =========================================================================
    @classmethod
    def get_portability_guard_service(cls):
        service = cls.get_service(CoreService.PORTABILITY_GUARD)
        if service is None:
            from core.logic.sluzby.portability.portability_guard import PortabilityGuardService
            cls.register_service(CoreService.PORTABILITY_GUARD, PortabilityGuardService)
            service = PortabilityGuardService
        return service

    @classmethod
    def verify_venv_access(cls, venv_path: str) -> bool:
        guard = cls.get_portability_guard_service()
        return guard.verify_access(venv_path)

    @classmethod
    def register_venv_creation(cls, venv_path: str, source_python_path: str = None):
        guard = cls.get_portability_guard_service()
        guard.register_venv_creation(venv_path, source_python_path)

    # =========================================================================
    # LAZY SLUŽBA PRE DETEKCIU PYTHONU (PYTHON_DETECTOR)
    # =========================================================================
    @classmethod
    def get_python_detector_service(cls):
        service = cls.get_service(CoreService.PYTHON_DETECTOR)
        if service is None:
            from core.logic.sluzby.system.python_detector import PythonDetector
            cls.register_service(CoreService.PYTHON_DETECTOR, PythonDetector)
            service = PythonDetector
        return service

    @classmethod
    def get_installed_pythons(cls, force_refresh: bool = False) -> list[dict]:
        service = cls.get_python_detector_service()
        return service.get_installed_pythons(force_refresh)

    @classmethod
    def get_python_detector_status(cls) -> PythonDetectorStatus:
        service = cls.get_python_detector_service()
        return service.get_detector_status()

    @classmethod
    def get_active_python(cls) -> str:
        service = cls.get_python_detector_service()
        return service.get_active_python_path()

    @classmethod
    def set_active_python(cls, python_path: str) -> None:
        service = cls.get_python_detector_service()
        service.set_active_python_path(python_path)

    @classmethod
    def resolve_parent_python(cls, venv_path: str) -> str:
        service = cls.get_python_detector_service()
        return service.resolve_parent_python(venv_path)

    @classmethod
    def get_venv_python_version(cls, venv_path: str) -> str | None:
        """Zistí verziu Pythonu z existujúceho PEP-508 prostredia bez duplicity kódu."""
        detector = cls.get_python_detector_service()
        parent_exe = detector.resolve_parent_python(venv_path)
        env = detector.get_pep508_environment(parent_exe)
        return env.get("python_version") if env else None

    @classmethod
    def add_local_python(cls, folder_name: str, python_path: str, pip_status: PythonPipStatus | str = PythonPipStatus.OK) -> None:
        service = cls.get_python_detector_service()
        service.add_local_python(folder_name, python_path, pip_status)

    @classmethod
    def remove_local_python(cls, python_path: str) -> None:
        service = cls.get_python_detector_service()
        service.remove_local_python(python_path)

    @classmethod
    def update_python_pip_status(cls, python_path: str, status: PythonPipStatus | str) -> None:
        service = cls.get_python_detector_service()
        service.update_pip_status(python_path, status)

    # =========================================================================
    # LAZY SLUŽBA PRE UV DETEKTOR (UV_DETECTOR)
    # =========================================================================
    @classmethod
    def get_uv_detector_service(cls):
        service = cls.get_service(CoreService.UV_DETECTOR)
        if service is None:
            from core.logic.sluzby.venv.uv_detector import UVDetector
            cls.register_service(CoreService.UV_DETECTOR, UVDetector)
            service = UVDetector
        return service

    @classmethod
    def get_uv_state(cls, force_refresh: bool = False) -> dict:
        service = cls.get_uv_detector_service()
        active_py = cls.get_active_python()
        return service.get_uv_state(active_python_path=active_py, force_refresh=force_refresh)

    @classmethod
    def get_uv_path(cls) -> str | None:
        state = cls.get_uv_state()
        return state["executable"]

    @classmethod
    def is_uv_installed(cls) -> bool:
        state = cls.get_uv_state()
        return state["is_ready"]

    @classmethod
    def get_uv_version(cls) -> str | None:
        state = cls.get_uv_state()
        return state["version"]

    # =========================================================================
    # LAZY SLUŽBA PRE REQUIREMENTS.TXT (REQUIREMENTS_SYNC)
    # =========================================================================
    @classmethod
    def _get_requirements_service(cls):
        service = cls.get_service(CoreService.REQUIREMENTS_SYNC)
        if service is None:
            from core.logic.sluzby.venv.pack_requr import RequirementsService
            cls.register_service(CoreService.REQUIREMENTS_SYNC, RequirementsService)
            service = RequirementsService
        return service

    @classmethod
    def sync_requirements(cls, core, venv_path: str, project_root: str = "", req_file_path: str = None, log_callback=print, status_callback=None) -> bool:
        service = cls._get_requirements_service()
        return service.sync_requirements(
            core=core,
            venv_path=venv_path,
            project_root=project_root,
            req_file_path=req_file_path,
            log_callback=log_callback,
            status_callback=status_callback
        )