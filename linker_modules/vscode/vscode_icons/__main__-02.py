import sys
import os
import json
import subprocess
import re
from pathlib import Path

EXT_ID = "PKief.material-icon-theme"
THEME_ID = "material-icon-theme"

NEW_SHORTCUT = {
    "key": "ctrl+k i",
    "command": "workbench.action.tasks.runTask",
    "args": "Icons: Auto Setup"
}

def detect_venvhub_profile():
    """Zistí --user-data-dir a --extensions-dir z bežiaceho VS Code spusteného VenvHubom."""
    user_data_dir = None
    extensions_dir = None

    try:
        ps_cmd = 'Get-CimInstance Win32_Process -Filter "name = \'Code.exe\'" | Select-Object -ExpandProperty CommandLine'
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
        
        for line in res.stdout.splitlines():
            # Hľadáme cestu profilu VenvHubu
            u_match = re.search(r'--user-data-dir\s+["\']?([^"\']+)["\']?', line)
            if u_match:
                user_data_dir = Path(u_match.group(1).strip())

            e_match = re.search(r'--extensions-dir\s+["\']?([^"\']+)["\']?', line)
            if e_match:
                extensions_dir = Path(e_match.group(1).strip())
            
            if user_data_dir:
                break
    except Exception as e:
        print(f"Chyba pri detekcii VenvHub profilu: {e}")

    return user_data_dir, extensions_dir

def fix_profile_keybindings(user_data_dir):
    """Zapíše skratku priamo do User priečinka v profile VenvHubu."""
    if not user_data_dir:
        return
    
    user_folder = user_data_dir / "User"
    user_folder.mkdir(parents=True, exist_ok=True)
    kb_file = user_folder / "keybindings.json"
    
    bindings = []
    if kb_file.exists():
        try:
            with open(kb_file, "r", encoding="utf-8") as f:
                bindings = json.load(f)
        except Exception:
            bindings = []

    # Pridáme skratku, ak chýba
    if not any(b.get("key") == NEW_SHORTCUT["key"] for b in bindings):
        bindings.append(NEW_SHORTCUT)
        with open(kb_file, "w", encoding="utf-8") as f:
            json.dump(bindings, f, indent=4, ensure_ascii=False)
        print(f"🔑 Skratka bola zapísaná priamo do VenvHub profilu: {kb_file}")

def main():
    print("\n" + "="*60)
    print("🎨 VenvHub VS Code Icons Linker")
    print("="*60)

    user_data_dir, extensions_dir = detect_venvhub_profile()

    # 1. Opravíme klávesové skratky priamo v profile VenvHubu
    if user_data_dir:
        fix_profile_keybindings(user_data_dir)

    # 2. Nainštalujeme rozšírenie priamo do izolovaného priečinka rozšírení profilu!
    install_cmd = ["code", "--install-extension", EXT_ID, "--force"]
    if user_data_dir:
        install_cmd.extend(["--user-data-dir", str(user_data_dir)])
    if extensions_dir:
        install_cmd.extend(["--extensions-dir", str(extensions_dir)])

    print("⏳ Overujem rozšírenie v profile...")
    try:
        subprocess.run(install_cmd, capture_output=True, text=True, shell=True)
        print("✔ Rozšírenie je pripravené.")
    except Exception as e:
        print(f"⚠️ Inštalácia zlyhala: {e}")

    # 3. Zapíšeme tému do .vscode/settings.json projektu
    project_root = Path.cwd()
    settings_file = project_root / ".vscode" / "settings.json"
    
    settings = {}
    if settings_file.exists():
        try:
            with open(settings_file, "r", encoding="utf-8") as f:
                settings = json.load(f)
        except Exception:
            settings = {}

    settings["workbench.iconTheme"] = THEME_ID

    with open(settings_file, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=4, ensure_ascii=False)

    print(f"✅ Material Icons boli nastavené pre projekt aj VenvHub profil.")
    print("="*60 + "\n")

if __name__ == "__main__":
    main()