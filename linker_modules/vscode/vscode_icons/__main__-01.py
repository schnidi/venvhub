import sys
import os
import json
import subprocess
from pathlib import Path

THEMES = {
    "material": {
        "name": "Material Icon Theme",
        "ext_id": "PKief.material-icon-theme",
        "theme_id": "material-icon-theme"
    },
    "classic": {
        "name": "VSCode Icons",
        "ext_id": "vscode-icons-team.vscode-icons",
        "theme_id": "vscode-icons"
    }
}

NEW_SHORTCUTS = [
    {
        "key": "ctrl+k i",
        "command": "workbench.action.tasks.runTask",
        "args": "Icons: Nastaviť Material Icons (Odporúčané)"
    }
]

def auto_inject_keybindings():
    """Automaticky nájde globálny keybindings.json vo Windows a pridá skratky."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return
    
    user_keybindings_path = Path(appdata) / "Code" / "User" / "keybindings.json"
    
    try:
        user_keybindings_path.parent.mkdir(parents=True, exist_ok=True)
        
        current_bindings = []
        if user_keybindings_path.exists():
            try:
                with open(user_keybindings_path, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if content:
                        current_bindings = json.loads(content)
            except Exception:
                current_bindings = []

        # Doplníme len tie skratky, ktoré tam ešte nie sú
        modified = False
        for new_k in NEW_SHORTCUTS:
            if not any(b.get("key") == new_k["key"] and b.get("args") == new_k["args"] for b in current_bindings):
                current_bindings.append(new_k)
                modified = True

        if modified:
            with open(user_keybindings_path, "w", encoding="utf-8") as f:
                json.dump(current_bindings, f, indent=4, ensure_ascii=False)
            print("🔑 Klávesová skratka (Ctrl+K I) bola AUTOMATICKY pridaná do vášho VS Code!")
        else:
            print("🔑 Klávesová skratka už bola v systéme nastavená.")
            
    except Exception as e:
        print(f"⚠️ Nepodarilo sa automaticky zapísať skratku do AppData: {e}")

def update_json_file(file_path, key, value):
    data = {}
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}
    data[key] = value
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def install_and_apply(theme_key):
    print("\n" + "="*60)
    print("🎨 NASTAVENIE IKON PRE VS CODE")
    print("="*60)

    # 1. Automaticky zapíšeme skratky priamo do VS Code User nastavení
    auto_inject_keybindings()

    project_root = os.getcwd()
    vscode_settings = os.path.join(project_root, ".vscode", "settings.json")

    if theme_key == "reset":
        print("🔄 Vraciam pôvodné ikony VS Code...")
        update_json_file(vscode_settings, "workbench.iconTheme", None)
        print("✅ Predvolené ikony obnovené.")
        print("="*60 + "\n")
        return

    theme = THEMES.get(theme_key)
    if not theme:
        print(f"❌ Neznáma téma: {theme_key}")
        return

    print(f"📦 Zvolená téma: {theme['name']}")

    # 2. Tichá inštalácia cez CLI
    print("⏳ Inštalujem rozšírenie do VS Code...")
    try:
        subprocess.run(
            ["code", "--install-extension", theme["ext_id"], "--force"],
            capture_output=True,
            text=True,
            shell=True
        )
        print(f"✔ Rozšírenie {theme['name']} nainštalované.")
    except Exception as e:
        print(f"⚠️ Chyba pri inštalácii cez CLI: {e}")

    # 3. Zápis do lokálneho projektu
    update_json_file(vscode_settings, "workbench.iconTheme", theme["theme_id"])
    print(f"✅ HOTOVO! Ikony sú aktivované pre tento projekt.")
    print("="*60 + "\n")

def main():
    choice = sys.argv[1].lower() if len(sys.argv) > 1 else "material"
    install_and_apply(choice)

if __name__ == "__main__":
    main()