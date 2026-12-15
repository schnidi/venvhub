import sys
import os
import json
import subprocess
import re
from pathlib import Path

EXT_ID = "PKief.material-icon-theme"
THEME_ID = "material-icon-theme"

def detect_active_ide_extensions_dir():
    """
    Zistí presnú cestu k extensions priečinku bežiaceho profilu.
    Prehľadá argumenty bežiacich procesov Code.exe a Cursor.exe.
    """
    try:
        ps_cmd = 'Get-CimInstance Win32_Process -Filter "name = \'Code.exe\' or name = \'Cursor.exe\'" | Select-Object -ExpandProperty CommandLine'
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True
        )
        
        for line in res.stdout.splitlines():
            match = re.search(r'--extensions-dir\s+["\']?([^"\']+)["\']?', line)
            if match:
                ext_dir = match.group(1).strip()
                if os.path.exists(ext_dir):
                    return ext_dir
    except Exception as e:
        print(f"⚠️ Upozornenie pri detekcii profilu: {e}")

    return None

def ensure_settings_configured():
    """Uistí sa, že settings.json v projekte má aktivovanú tému."""
    project_root = Path.cwd()
    vscode_dir = project_root / ".vscode"
    vscode_dir.mkdir(exist_ok=True)
    settings_path = vscode_dir / "settings.json"

    data = {}
    if settings_path.exists():
        try:
            with open(settings_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}

    data["workbench.iconTheme"] = THEME_ID

    with open(settings_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def install_extension():
    print("\n" + "="*60)
    print("🎨 [LINKER: VS CODE PRETTY ICONS]")
    print("="*60)

    # 1. Zabezpečenie zápisu v settings.json
    ensure_settings_configured()
    print("✔ Nastavenie 'workbench.iconTheme' v .vscode/settings.json je aktívne.")

    # 2. Detekcia profilu VenvHubu
    extensions_dir = detect_active_ide_extensions_dir()
    
    install_cmd = ["code", "--install-extension", EXT_ID, "--force"]
    if extensions_dir:
        print(f"📁 Detekovaný aktívny VenvHub profil: {extensions_dir}")
        install_cmd.extend(["--extensions-dir", extensions_dir])
    else:
        print("📁 Inštalujem do predvoleného systémového profilu.")

    print(f"⏳ Sťahujem a inštalujem rozšírenie '{EXT_ID}'...")
    try:
        # shell=True ošetrí volanie code.cmd na Windows
        proc = subprocess.run(
            install_cmd,
            capture_output=True,
            text=True,
            shell=True
        )
        if proc.returncode == 0:
            print("✅ Rozšírenie Material Icon Theme bolo úspešne nainštalované!")
        else:
            output = proc.stdout.strip() or proc.stderr.strip()
            print(f"ℹ️ Výstup inštalátora: {output}")
    except Exception as e:
        print(f"❌ Chyba pri inštalácii: {e}")

    print("\n🎉 HOTOVO! Ak sa ikony neprepli ihneď, stlačte Ctrl+Shift+P -> Reload Window.")
    print("="*60 + "\n")

if __name__ == "__main__":
    install_extension()