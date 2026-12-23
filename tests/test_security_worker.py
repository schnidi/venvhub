import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.logic.pyqt_to_pyside import setup_qt_environment

setup_qt_environment()

from PyQt6.QtCore import QCoreApplication, QEventLoop, QTimer

from core.logic.sluzby.security.security_registry import SecurityRegistry
from core.logic.sluzby.security.security_vault import SecurityVault
from core.logic.sluzby.security.security_worker import SecurityScanWorker

SENSITIVE_KEYS = {"api_key", "password", "token", "secret"}


def _mask_config(cfg: dict) -> dict:
    masked = {}
    for k, v in cfg.items():
        if k in SENSITIVE_KEYS and isinstance(v, str) and v:
            masked[k] = f"***({len(v)} znakov)"
        else:
            masked[k] = v
    return masked


def _run_worker(
    packages: list[tuple[str, str]],
    provider_id: str,
    timeout_ms: int = 60000,
) -> dict:
    app = QCoreApplication.instance() or QCoreApplication(sys.argv)

    loop = QEventLoop()
    captured = {
        "progress": [],
        "loaded": None,
        "payload": None,
    }

    worker = SecurityScanWorker(
        venv_path="",
        core=None,
        provider_id=provider_id,
        packages=packages,
    )

    def on_progress(msg: str):
        captured["progress"].append(msg)
        print(f"  [progress_msg]    {msg}")

    def on_loaded(pkgs: list):
        captured["loaded"] = pkgs
        print(f"  [packages_loaded] {pkgs}")

    def on_finished(payload: dict):
        captured["payload"] = payload
        loop.quit()

    worker.progress_msg.connect(on_progress)
    worker.packages_loaded.connect(on_loaded)
    worker.finished_signal.connect(on_finished)

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout_ms)

    worker.start()
    if captured["payload"] is None:
        loop.exec()
    timer.stop()
    worker.wait(5000)

    if captured["payload"] is None:
        raise TimeoutError(f"SecurityScanWorker nedobehol do {timeout_ms} ms")

    return captured


def _print_worker_payload(label: str, captured: dict):
    payload = captured["payload"]
    print("\n" + "=" * 75)
    print(f"TEST: {label}")
    print(
        f"STATUS: {payload.get('status')} | PROVIDER: {payload.get('provider_id')} | "
        f"SKENOVANÝCH: {payload.get('total_scanned')} | ZRANITEĽNÝCH: {payload.get('vulnerable_count')}"
    )
    if payload.get("error_message"):
        print(f"ERROR_MESSAGE: {payload.get('error_message')}")
    print("=" * 75)

    for pkg_key, pkg_data in (payload.get("packages") or {}).items():
        print(f"\nKľúč v packages['{pkg_key}']:")
        print(f"  package_name:      {pkg_data.get('package_name')}")
        print(f"  installed_version: {pkg_data.get('installed_version')}")
        print(f"  status:            {pkg_data.get('status')}")
        print(f"  severity:          {pkg_data.get('severity')}")
        print(f"  fixed_version:     {pkg_data.get('fixed_version') or '(prázdne)'}")
        vulns = pkg_data.get("vulns") or []
        print(f"  počet v 'vulns':   {len(vulns)}")
        print(f"  kľúče na balíku:   {list(pkg_data.keys())}")

        for idx, v in enumerate(vulns, start=1):
            print(f"\n  [{idx}] kľúče položky: {list(v.keys()) if isinstance(v, dict) else type(v).__name__}")
            if isinstance(v, dict):
                print(f"      vuln_id:       {v.get('vuln_id')!r}")
                print(f"      cve_id:        {v.get('cve_id')!r}")
                print(f"      severity:      {v.get('severity')!r}")
                print(f"      fixed_version: {v.get('fixed_version')!r}")
                print(f"      summary:       {v.get('summary')!r}")
                print(f"      details_url:   {v.get('details_url')!r}")
            else:
                print(f"      hodnota:       {v!r}")


def run_worker_suite(provider_id: str | None = None):
    providers = SecurityRegistry.get_providers_metadata()
    print("\nRegistrovaní provideri:", [p["id"] for p in providers])

    active_id = provider_id or SecurityVault.get_active_provider()
    cfg = SecurityVault.get_provider_config(active_id)
    print(f"Testovaný provider: '{active_id}'")
    print(f"Konfigurácia zo SecurityVault: {_mask_config(cfg)}")

    print("\n--- Spúšťam Worker pre pip==26.0 ---")
    res_vuln = _run_worker([("pip", "26.0")], provider_id=active_id)
    _print_worker_payload("pip==26.0 cez SecurityScanWorker", res_vuln)

    print("\n--- Spúšťam Worker pre pip==26.3 ---")
    res_safe = _run_worker([("pip", "26.3")], provider_id=active_id)
    _print_worker_payload("pip==26.3 cez SecurityScanWorker", res_safe)

    p_vuln = res_vuln["payload"]
    p_safe = res_safe["payload"]

    assert p_vuln["status"] != "ERROR", f"Worker zlyhal: {p_vuln['error_message']}"
    assert p_safe["status"] != "ERROR", f"Worker zlyhal: {p_safe['error_message']}"

    pip_26_0 = p_vuln["packages"]["pip"]
    pip_26_3 = p_safe["packages"]["pip"]

    assert pip_26_0["status"] == "VULNERABLE"
    assert len(pip_26_0["vulns"]) > 0
    assert all(
        isinstance(v, dict) and v.get("vuln_id") and v.get("vuln_id") != "UNKNOWN"
        for v in pip_26_0["vulns"]
    ), "Niektorá položka vo 'vulns' nemá platné 'vuln_id'"

    assert pip_26_3["status"] == "SAFE"
    assert pip_26_3["severity"] == "SAFE"
    assert len(pip_26_3["vulns"]) == 0


def test_security_worker():
    run_worker_suite()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test SecurityScanWorker pre ľubovoľného providera")
    parser.add_argument("--provider", default=None, help="ID providera (napr. osv, snyk, safety)")
    args = parser.parse_args()
    run_worker_suite(provider_id=args.provider)