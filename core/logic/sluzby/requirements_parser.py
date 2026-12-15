import ast
import configparser
import json
import os
import re
from packaging.markers import Marker
from packaging.requirements import Requirement, InvalidRequirement

try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None


class RequirementsParser:
    """
    Jednotná služba na čítanie závislostí pre celý VenvHub Pro:
      - requirements.txt (vrátane rekurzívneho -r a ochrany pred Path Traversal)
      - editovateľné projekty pip -e (pyproject.toml, requirements.txt, setup.cfg, setup.py)
      - lokálny Linker (local_meta.json -> requires_pip / zoznam špecifikácií v pamäti)
    Vstupný adaptér vytiahne surové požiadavky podľa typu zdroja a všetky
    prejdú cez jedno spoločné parsovacie jadro (PEP 440 / PEP 503 / PEP 508).
    """

    _URL_SCHEMES = ('http://', 'https://', 'git+', 'hg+', 'svn+', 'bzr+', 'file://')

    @staticmethod
    def _normalize(name: str) -> str:
        if not name:
            return ""
        name = name.strip()
        if not name:
            return ""
        normalized = re.sub(r"[-_.]+", "-", name.lower()).strip('-')
        if len(normalized) > 1000:
            return ""
        return normalized

    @staticmethod
    def _add_spec(store: dict, name: str, spec: str) -> None:
        """Pridá špecifikáciu do zoznamu pod daným názvom (bez prepisovania, bez duplicít)."""
        if not name or not spec:
            return
        bucket = store.setdefault(name, [])
        if spec not in bucket:
            bucket.append(spec)

    @staticmethod
    def _merge_specs(target: dict, source: dict) -> None:
        """Zlúči slovník {názov: [spec, ...]} do cieľového slovníka bez straty záznamov."""
        for name, specs in source.items():
            for spec in specs:
                RequirementsParser._add_spec(target, name, spec)

    @staticmethod
    def is_marker_valid(requirement_line: str, target_env: dict = None) -> bool:
        """
        Oddelí marker za bodkočiarkou a vyhodnotí ho voči cieľovému prostrediu.
        Vráti True, ak balíček vyhovuje (alebo nemá marker). Vráti False, ak ho treba zahodiť.
        """
        if ";" not in requirement_line:
            return True

        marker_str = requirement_line.split(";", 1)[1]
        marker_str = re.sub(r'[\t ]+#.*$', '', marker_str).strip()
        if not marker_str:
            return True

        try:
            marker = Marker(marker_str)
            if target_env:
                return marker.evaluate(environment=target_env)
            return marker.evaluate()
        except Exception:
            return True  # Ak je marker chybný, pre istotu balík akceptujeme

    @staticmethod
    def is_version_locked(requirement_line: str, target_env: dict = None) -> bool:
        """
        Vyhodnotí podľa PEP 440 a PEP 508, či má požiadavka uzavretú verziu alebo horný strop.
        """
        if not requirement_line or not requirement_line.strip():
            return False

        line = requirement_line.strip()
        if not RequirementsParser.is_marker_valid(line, target_env=target_env):
            return False

        req_clean = line.split(";", 1)[0].strip()
        if (
            req_clean.startswith(RequirementsParser._URL_SCHEMES)
            or req_clean.startswith(("-e ", "--editable "))
            or "@" in req_clean
        ):
            return True

        req_clean = re.sub(r"\[[^\]]*\]", "", req_clean)
        operators_found = re.findall(r"([<>=!~]+)\s*([0-9A-Za-z_.*\-]+)", req_clean)
        if not operators_found:
            return False

        for op, _ in operators_found:
            if op in ("==", "===", "<", "<=", "~="):
                return True

        return False

    @staticmethod
    def _strip_comment_and_marker(requirement_line: str) -> str:
        """
        Odstráni koncový inline komentár (s rešpektovaním URL fragmentov ako #egg= alebo #subdirectory=)
        a PEP 508 marker prostredia za bodkočiarkou ';'.
        """
        if not requirement_line:
            return ""
        clean = re.sub(r'[\t ]+#.*$', '', requirement_line.strip()).strip()
        return clean.split(";", 1)[0].strip()

    @staticmethod
    def has_version_specifier(requirement_line: str) -> bool:
        clean = RequirementsParser._strip_comment_and_marker(requirement_line)
        if not clean:
            return False

        if (
            clean.startswith(RequirementsParser._URL_SCHEMES)
            or clean.startswith(("-e ", "--editable ", "-r ", "--requirement "))
        ):
            return False

        try:
            req = Requirement(clean)
            return bool(req.specifier)
        except InvalidRequirement:
            if (
                "@" in clean
                or "/" in clean
                or "\\" in clean
                or clean.lower().endswith((".whl", ".tar.gz", ".zip", ".egg"))
            ):
                return False
            no_extras = re.sub(r"\[[^\]]*\]", "", clean)
            return bool(re.search(r"([<>=!~]+)\s*[0-9A-Za-z_.*!+\-]+", no_extras))

    @staticmethod
    def is_same_spec(spec_a: str, spec_b: str) -> bool:
        clean_a = RequirementsParser._strip_comment_and_marker(spec_a)
        clean_b = RequirementsParser._strip_comment_and_marker(spec_b)
        if not clean_a or not clean_b:
            return clean_a == clean_b

        try:
            req_a = Requirement(clean_a)
            req_b = Requirement(clean_b)
            return (
                RequirementsParser._normalize(req_a.name) == RequirementsParser._normalize(req_b.name)
                and frozenset(RequirementsParser._normalize(e) for e in req_a.extras)
                == frozenset(RequirementsParser._normalize(e) for e in req_b.extras)
                and frozenset(str(s) for s in req_a.specifier)
                == frozenset(str(s) for s in req_b.specifier)
                and (req_a.url or "") == (req_b.url or "")
            )
        except InvalidRequirement:
            def _norm_raw(s: str) -> str:
                s = re.sub(r"^(?:-e\s+|--editable[\s=]+)", "-e ", s.strip()).strip('\'"')
                return re.sub(r"\s+", " ", s).replace("\\", "/")
            return _norm_raw(clean_a) == _norm_raw(clean_b)

    @staticmethod
    def _extract_package_name(token: str) -> str | None:
        if not token:
            return None

        token = token.strip()
        if not token:
            return None

        # 1. PEP 508 direct reference syntax (napr. "package @ https://...")
        if '@' in token and not token.startswith(RequirementsParser._URL_SCHEMES):
            name_part, url_part = token.split('@', 1)
            name_part = name_part.strip()
            url_part = url_part.strip()

            has_scheme = url_part.startswith(RequirementsParser._URL_SCHEMES) or '://' in url_part
            is_ssh_format = not has_scheme and bool(re.match(r'^[a-zA-Z0-9_+\-]+@[a-zA-Z0-9_.\-]+:', token))

            if not is_ssh_format:
                is_direct_ref_url = (
                    url_part.startswith(RequirementsParser._URL_SCHEMES)
                    or url_part.startswith(('./', '../', '/', '.\\', '..\\'))
                    or re.match(r'^[a-zA-Z]:[/\\]', url_part)
                    or '/' in url_part or '\\' in url_part
                    or url_part.lower().endswith(('.whl', '.tar.gz', '.zip', '.egg'))
                )
                if is_direct_ref_url:
                    match = re.match(r"^([A-Za-z0-9](?:[A-Za-z0-9_.\-]*[A-Za-z0-9])?)", name_part)
                    if match:
                        return match.group(1)

        # 2. URL, VCS a SSH adresy
        is_url_or_path = (
            token.startswith(RequirementsParser._URL_SCHEMES)
            or token.startswith(('./', '../', '/', '.\\', '..\\'))
            or token.lower().endswith(('.whl', '.tar.gz', '.zip', '.egg'))
            or ('@' not in token and ('/' in token or '\\' in token))
            or re.match(r'^[a-zA-Z]:[/\\]', token)
            or re.match(r'^[a-zA-Z0-9_+\-]+@[a-zA-Z0-9_.\-]+:', token)
        )

        if is_url_or_path:
            egg_match = re.search(r'[#&]egg=([^\s&]+)', token)
            if egg_match:
                raw_egg = egg_match.group(1)
                raw_egg = re.sub(r'\[.*?\]', '', raw_egg).split('==')[0]
                raw_egg = re.sub(r'-v?\d+(?:\.\d+)+(?:[-._]?[a-zA-Z0-9]+)*$', '', raw_egg)
                match = re.match(r"^[A-Za-z0-9](?:[A-Za-z0-9_.\-]*[A-Za-z0-9])?", raw_egg)
                return match.group(0) if match else None

            subdir_match = re.search(r'[#&]subdirectory=([^\s&]+)', token)
            if subdir_match:
                raw_subdir = subdir_match.group(1).replace('\\', '/').rstrip('/')
                last_subdir_segment = raw_subdir.split('/')[-1] if '/' in raw_subdir else raw_subdir
                last_subdir_segment = re.sub(r'\[.*?\]', '', last_subdir_segment)
                match = re.match(r"^[A-Za-z0-9](?:[A-Za-z0-9_.\-]*[A-Za-z0-9])?", last_subdir_segment)
                if match:
                    return match.group(0)

            clean_url = re.sub(r'[#?].*$', '', token).strip()
            if '@' in clean_url and not clean_url.startswith('git@') and not re.match(r'^[a-zA-Z0-9_+\-]+@[a-zA-Z0-9_.\-]+:', clean_url):
                clean_url = clean_url.rsplit('@', 1)[0]
            elif clean_url.startswith('git@') or re.match(r'^[a-zA-Z0-9_+\-]+@[a-zA-Z0-9_.\-]+:', clean_url):
                if ':' in clean_url:
                    prefix, path_part = clean_url.split(':', 1)
                    if '@' in path_part:
                        clean_url = f"{prefix}:{path_part.rsplit('@', 1)[0]}"

            norm_path = clean_url.replace('\\', '/').rstrip('/')
            last_segment = norm_path.split('/')[-1] if '/' in norm_path else norm_path
            if last_segment.lower().endswith('.git'):
                last_segment = last_segment[:-4]
            last_segment = re.sub(r'\.(?:tar\.gz|tar\.bz2|tar\.xz|tgz|whl|zip|egg)$', '', last_segment, flags=re.IGNORECASE)
            last_segment = re.sub(r'-v?\d+(?:\.\d+)+(?:[-._]?[a-zA-Z0-9]+)*$', '', last_segment)

            match = re.match(r"^[A-Za-z0-9](?:[A-Za-z0-9_.\-]*[A-Za-z0-9])?", last_segment)
            return match.group(0) if match else None

        # 3. Štandardný PEP 508 názov balíčka
        match = re.match(r"^[A-Za-z0-9](?:[A-Za-z0-9_.\-]*[A-Za-z0-9])?(?=[^A-Za-z0-9_.\-]|$)", token)
        return match.group(0) if match else None

    @staticmethod
    def _get_package_name_from_dir(dir_path: str) -> str | None:
        """Načíta názov balíčka z pyproject.toml alebo setup.py v danom adresári."""
        pyproject_path = os.path.join(dir_path, "pyproject.toml")
        if os.path.isfile(pyproject_path):
            if tomllib is not None:
                try:
                    with open(pyproject_path, "rb") as f:
                        data = tomllib.load(f)
                    name = data.get("project", {}).get("name")
                    if isinstance(name, str) and name.strip():
                        return name.strip()
                except Exception:
                    pass
            try:
                with open(pyproject_path, 'r', encoding='utf-8') as f:
                    match = re.search(r'\[project\][^\[]*?name\s*=\s*["\']([^"\']+)["\']', f.read(), re.DOTALL)
                    if match:
                        return match.group(1)
            except Exception:
                pass

        setup_py_path = os.path.join(dir_path, "setup.py")
        if os.path.isfile(setup_py_path):
            try:
                with open(setup_py_path, 'r', encoding='utf-8') as f:
                    match = re.search(r'name\s*=\s*["\']([^"\']+)["\']', f.read())
                    if match:
                        return match.group(1)
            except Exception:
                pass

        return os.path.basename(dir_path)

    # =========================================================================
    # --- VRSTVA 1: ADAPTÉRY ZDROJA (requirements.txt / pip -e / local_meta) -
    # =========================================================================

    @staticmethod
    def _extract_bracket_list(content: str, keyword: str) -> list[str]:
        """Bezpečný extractor pre keyword = [...] (setup.py alebo fallback bez tomllib)."""
        match = re.search(rf'(?<![A-Za-z0-9_.\-]){re.escape(keyword)}\s*=\s*\[', content)
        if not match:
            return []
        start = match.end() - 1
        level = 0
        in_quote = None
        escaped = False
        pos = start

        while pos < len(content):
            ch = content[pos]
            if escaped:
                escaped = False
            elif in_quote:
                if ch == '\\':
                    escaped = True
                elif ch == in_quote:
                    in_quote = None
            else:
                if ch == '#':
                    nl = content.find('\n', pos)
                    if nl == -1:
                        break
                    pos = nl + 1
                    continue
                if ch in ('"', "'"):
                    in_quote = ch
                elif ch == '[':
                    level += 1
                elif ch == ']':
                    level -= 1
                    if level == 0:
                        pos += 1
                        break
            pos += 1

        if level != 0:
            return []

        block = content[start:pos]
        try:
            parsed = ast.literal_eval(block)
            if isinstance(parsed, (list, tuple)):
                return [str(x).strip() for x in parsed if isinstance(x, str) and str(x).strip()]
        except Exception:
            pass

        raw_items = re.findall(r'(["\'])((?:\\.|(?!\1).)+)\1', block[1:-1])
        return [val.strip() for _, val in raw_items if val.strip()]

    @staticmethod
    def _read_raw_lines_from_req_file(
        file_path: str,
        visited_files: set = None,
        depth: int = 0,
        base_dir: str = None,
    ) -> list[tuple[str, str]]:
        """Načíta surové riadky z requirements.txt (vrátane -r rekurzie a pokračovaní '\\')."""
        if depth > 50:
            print(f"[RequirementsParser] Varovanie: Prekročená max. hĺbka rekurzie (50) pri '{file_path}'.")
            return []

        if visited_files is None:
            visited_files = set()

        try:
            abs_path = os.path.realpath(file_path)
        except Exception:
            return []

        if base_dir is None:
            try:
                base_dir = os.path.abspath(os.path.dirname(file_path))
            except Exception:
                base_dir = os.path.dirname(abs_path)

        try:
            real_base_dir = os.path.normcase(os.path.realpath(base_dir))
            real_target_path = os.path.normcase(abs_path)
            if os.path.commonpath([real_base_dir, real_target_path]) != real_base_dir:
                print(f"[RequirementsParser] Varovanie: Blokovaný pokus o Path Traversal / Symlink mimo povoleného adresára: '{file_path}'")
                return []
        except ValueError:
            print(f"[RequirementsParser] Varovanie: Blokovaný prístup na iný disk alebo neplatnú cestu: '{file_path}'")
            return []

        if not os.path.isfile(abs_path) or abs_path in visited_files:
            return []

        visited_files.add(abs_path)
        entries: list[tuple[str, str]] = []

        try:
            with open(abs_path, 'r', encoding='utf-8') as f:
                merged_lines = []
                lines_buffer = []

                for raw_line in f:
                    line_str = raw_line.rstrip('\r\n')
                    line_no_comment = re.sub(r'[\t ]+#.*', '', line_str).strip()
                    if not line_no_comment or line_no_comment.startswith('#'):
                        continue

                    num_backslashes = len(line_no_comment) - len(line_no_comment.rstrip('\\'))
                    if num_backslashes % 2 == 1:
                        lines_buffer.append(line_no_comment[:-1])
                    else:
                        lines_buffer.append(line_no_comment)
                        merged_lines.append(''.join(lines_buffer))
                        lines_buffer = []

                if lines_buffer:
                    merged_lines.append(''.join(lines_buffer))

                for line in merged_lines:
                    line = line.strip()
                    req_match = re.match(r'^(?:-r[\s=]+|--requirement[\s=]+|-r(?=[./\\]))(.+)$', line)
                    if req_match:
                        raw_nested_path = req_match.group(1).lstrip("= \t")
                        parts = re.findall(r'(?:"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|\S)+', raw_nested_path)
                        nested_rel_path = parts[0].strip('\'"') if parts else ""
                        if nested_rel_path:
                            if nested_rel_path.startswith(RequirementsParser._URL_SCHEMES):
                                print(f"[RequirementsParser] Info: Ignorujem remote URL odkaz '{nested_rel_path}'.")
                                continue
                            nested_abs_path = os.path.realpath(os.path.join(os.path.dirname(abs_path), nested_rel_path))
                            entries.extend(
                                RequirementsParser._read_raw_lines_from_req_file(
                                    nested_abs_path, visited_files, depth + 1, base_dir
                                )
                            )
                        continue

                    entries.append((line, abs_path))
        except Exception as e:
            print(f"[RequirementsParser] Chyba pri čítaní '{abs_path}': {e}")

        return entries

    @staticmethod
    def _read_raw_lines_from_local_meta(json_path: str) -> list[tuple[str, str]]:
        """Vytiahne surové položky z 'requires_pip' v local_meta.json."""
        if not json_path or not os.path.isfile(json_path):
            return []
        try:
            abs_path = os.path.realpath(json_path)
            with open(abs_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return []
            raw_pip = data.get("requires_pip", [])
            if isinstance(raw_pip, str):
                raw_pip = [raw_pip]
            if not isinstance(raw_pip, list):
                return []
            entries: list[tuple[str, str]] = []
            for item in raw_pip:
                if isinstance(item, str):
                    clean = re.sub(r'[\t ]+#.*', '', item).strip()
                    if clean and not clean.startswith('#'):
                        entries.append((clean, abs_path))
            return entries
        except Exception as e:
            print(f"[RequirementsParser] Chyba pri čítaní '{json_path}': {e}")
            return []

    @staticmethod
    def _read_raw_lines_from_project(project_path: str) -> list[tuple[str, str]]:
        """Vytiahne surové riadky závislostí z projektu (pyproject.toml, requirements.txt, setup.cfg, setup.py, local_meta.json)."""
        if not project_path or not os.path.isdir(project_path):
            return []

        abs_proj = os.path.realpath(project_path)

        # 1. pyproject.toml (PEP 621)
        pyproject_file = os.path.join(abs_proj, "pyproject.toml")
        if os.path.isfile(pyproject_file):
            deps: list[str] = []
            if tomllib is not None:
                try:
                    with open(pyproject_file, "rb") as f:
                        toml_data = tomllib.load(f)
                    raw_deps = toml_data.get("project", {}).get("dependencies", [])
                    if isinstance(raw_deps, list):
                        deps = [str(d).strip() for d in raw_deps if isinstance(d, str) and str(d).strip()]
                except Exception:
                    deps = []
            if not deps:
                try:
                    with open(pyproject_file, "r", encoding="utf-8", errors="replace") as f:
                        deps = RequirementsParser._extract_bracket_list(f.read(), "dependencies")
                except Exception:
                    deps = []
            if deps:
                entries = []
                for d in deps:
                    clean = re.sub(r'[\t ]+#.*', '', d).strip()
                    if clean and not clean.startswith('#'):
                        entries.append((clean, pyproject_file))
                if entries:
                    return entries

        # 2. requirements.txt v priečinku projektu
        inner_req = os.path.join(abs_proj, "requirements.txt")
        if os.path.isfile(inner_req):
            entries = RequirementsParser._read_raw_lines_from_req_file(inner_req, base_dir=abs_proj)
            if entries:
                return entries

        # 3. setup.cfg
        setup_cfg = os.path.join(abs_proj, "setup.cfg")
        if os.path.isfile(setup_cfg):
            try:
                cp = configparser.ConfigParser(interpolation=None)
                cp.read(setup_cfg, encoding="utf-8")
                raw_block = cp.get("options", "install_requires", fallback="")
                entries = []
                for ln in raw_block.splitlines():
                    clean = re.sub(r'[\t ]+#.*', '', ln).strip()
                    if clean and not clean.startswith("#"):
                        entries.append((clean, setup_cfg))
                if entries:
                    return entries
            except Exception:
                pass

        # 4. setup.py
        setup_py = os.path.join(abs_proj, "setup.py")
        if os.path.isfile(setup_py):
            try:
                with open(setup_py, "r", encoding="utf-8", errors="replace") as f:
                    deps = RequirementsParser._extract_bracket_list(f.read(), "install_requires")
                if deps:
                    entries = []
                    for d in deps:
                        clean = re.sub(r'[\t ]+#.*', '', d).strip()
                        if clean and not clean.startswith('#'):
                            entries.append((clean, setup_py))
                    if entries:
                        return entries
            except Exception:
                pass

        # 5. Fallback: local_meta.json (Linker modul)
        local_meta = os.path.join(abs_proj, "local_meta.json")
        if os.path.isfile(local_meta):
            entries = RequirementsParser._read_raw_lines_from_local_meta(local_meta)
            if entries:
                return entries

        return []

    # =========================================================================
    # --- VRSTVA 2: JEDNO SPOLOČNÉ PARSOVACIE JADRO ---
    # =========================================================================

    @staticmethod
    def _parse_raw_entries(
        entries: list[tuple[str, str]],
        pip_e_root: str = None,
        target_env: dict = None,
        keep_markers: bool = False,
    ) -> dict[str, list[str]]:
        """
        Jediné jadro spracovania požiadaviek pre requirements.txt, pip -e projekty aj Linker.
        """
        requirements: dict[str, list[str]] = {}

        for line, source_file in entries:
            line = (line or "").strip()
            if not line:
                continue

            if not keep_markers and not RequirementsParser.is_marker_valid(line, target_env=target_env):
                continue

            editable_match = re.match(r'^(?:-e\s+|--editable[\s=]+)(.+)$', line)
            if editable_match:
                raw_target = editable_match.group(1).strip().strip('\'"')
                target_dir = None
                is_vcs = raw_target.startswith(RequirementsParser._URL_SCHEMES) or raw_target.startswith(('git@', 'http://', 'https://'))

                if not is_vcs:
                    norm_raw = os.path.normpath(raw_target)
                    source_dir = os.path.dirname(source_file) if source_file else ""
                    if os.path.isdir(norm_raw):
                        target_dir = norm_raw
                    elif source_dir and os.path.isdir(os.path.normpath(os.path.join(source_dir, raw_target))):
                        target_dir = os.path.normpath(os.path.join(source_dir, raw_target))
                    elif pip_e_root:
                        candidate = os.path.normpath(os.path.join(pip_e_root, os.path.basename(raw_target.rstrip('/\\'))))
                        if os.path.isdir(candidate):
                            target_dir = candidate

                    if target_dir and os.path.isdir(target_dir):
                        pkg_name = RequirementsParser._get_package_name_from_dir(target_dir)
                        if pkg_name:
                            norm_name = RequirementsParser._normalize(pkg_name)
                            safe_path = target_dir.replace('\\', '/')
                            RequirementsParser._add_spec(requirements, norm_name, f"-e {safe_path}")
                            continue

                fallback_name = os.path.basename(raw_target.rstrip('/\\'))
                clean_cand = RequirementsParser._extract_package_name(fallback_name)
                if clean_cand:
                    norm_name = RequirementsParser._normalize(clean_cand)
                    RequirementsParser._add_spec(requirements, norm_name, line)
                continue

            if line.startswith("-"):
                continue

            raw_name = RequirementsParser._extract_package_name(line)
            if raw_name:
                norm_name = RequirementsParser._normalize(raw_name)
                if norm_name:
                    RequirementsParser._add_spec(requirements, norm_name, line)

        return requirements

    # =========================================================================
    # --- VEREJNÉ API (JEDNOTNÝ VSTUP PRE SÚBORY, PROJEKTY AJ LINKER) ---
    # =========================================================================

    @staticmethod
    def parse_requirements(
        file_path: str,
        visited_files: set = None,
        depth: int = 0,
        base_dir: str = None,
        pip_e_root: str = None,
        target_env: dict = None,
        keep_markers: bool = False,
    ) -> dict[str, list[str]]:
        """
        Jednotné parsovanie: akceptuje súbor (requirements.txt), JSON (local_meta.json)
        aj priečinok projektu (pip -e / Linker).
        Vráti mapu { 'normalizovaný_názov': ['celá_špecifikácia', ...] }.
        """
        if not file_path:
            return {}

        if os.path.isdir(file_path):
            entries = RequirementsParser._read_raw_lines_from_project(file_path)
        elif file_path.lower().endswith(".json"):
            entries = RequirementsParser._read_raw_lines_from_local_meta(file_path)
        else:
            entries = RequirementsParser._read_raw_lines_from_req_file(
                file_path, visited_files=visited_files, depth=depth, base_dir=base_dir
            )

        return RequirementsParser._parse_raw_entries(
            entries,
            pip_e_root=pip_e_root,
            target_env=target_env,
            keep_markers=keep_markers,
        )

    @staticmethod
    def parse_spec_list(
        specs: list[str],
        pip_e_root: str = None,
        target_env: dict = None,
        keep_markers: bool = False,
        source_hint: str = "",
    ) -> dict[str, list[str]]:
        """
        Jednotné parsovanie zoznamu požiadaviek už načítaných v pamäti (napr. requires_pip z Linkera).
        """
        if not specs:
            return {}
        entries: list[tuple[str, str]] = []
        for item in specs:
            if isinstance(item, str):
                clean = re.sub(r'[\t ]+#.*', '', item).strip()
                if clean and not clean.startswith('#'):
                    entries.append((clean, source_hint))
        return RequirementsParser._parse_raw_entries(
            entries,
            pip_e_root=pip_e_root,
            target_env=target_env,
            keep_markers=keep_markers,
        )

    @staticmethod
    def parse(
        file_path: str,
        visited_files: set = None,
        depth: int = 0,
        base_dir: str = None,
        pip_e_root: str = None,
        target_env: dict = None,
    ) -> set[str]:
        reqs = RequirementsParser.parse_requirements(
            file_path,
            visited_files=visited_files,
            depth=depth,
            base_dir=base_dir,
            pip_e_root=pip_e_root,
            target_env=target_env,
            keep_markers=False,
        )
        return set(reqs.keys())

    @staticmethod
    def get_project_dependencies(
        project_path: str,
        target_env: dict = None,
        keep_markers: bool = True,
    ) -> list[str]:
        """Načíta závislosti pip -e projektu cez ten istý jednotný parser."""
        if not project_path or not os.path.isdir(project_path):
            return []
        reqs_map = RequirementsParser.parse_requirements(
            project_path,
            target_env=target_env,
            keep_markers=keep_markers,
        )
        return [spec for specs in reqs_map.values() for spec in specs]

    @staticmethod
    def parse_specs(
        file_path: str,
        visited_files: set = None,
        depth: int = 0,
        base_dir: str = None,
        pip_e_root: str = None,
        target_env: dict = None,
        keep_markers: bool = False,
    ) -> dict[str, list[str]]:
        return RequirementsParser.parse_requirements(
            file_path,
            visited_files=visited_files,
            depth=depth,
            base_dir=base_dir,
            pip_e_root=pip_e_root,
            target_env=target_env,
            keep_markers=keep_markers,
        )

    @staticmethod
    def is_satisfied(requirement: str, installed_version: str, target_env: dict = None) -> bool:
        """
        Vyhodnotí, či verzia nainštalovaná na disku spĺňa požiadavku,
        s rešpektovaním PEP-508 podmienok pre dané prostredie.
        """
        if not RequirementsParser.is_marker_valid(requirement, target_env):
            return True

        if not installed_version:
            return False

        req_clean = RequirementsParser._strip_comment_and_marker(requirement)
        if "@" in req_clean or "://" in req_clean or req_clean.startswith((".", "/", "\\", "git+", "-e", "--editable")):
            return True

        try:
            req = Requirement(req_clean)
            if not req.specifier:
                return True
            return req.specifier.contains(installed_version, prereleases=True)
        except Exception:
            no_extras = re.sub(r"\[[^\]]*\]", "", req_clean)
            operators_found = re.findall(r"([<>=!~]+)\s*([0-9A-Za-z_.\-]+)", no_extras)
            if not operators_found:
                return True

            def _to_tuple(v_str):
                nums = [int(x) for x in re.findall(r"\d+", v_str)]
                while len(nums) < 4:
                    nums.append(0)
                return tuple(nums[:4])

            inst_tuple = _to_tuple(installed_version)

            for op, target_ver in operators_found:
                if op == "===" and installed_version.strip() != target_ver.strip():
                    return False
                target_tuple = _to_tuple(target_ver.rstrip(".*"))

                if op == "==" and inst_tuple != target_tuple:
                    return False
                elif op == "!=" and inst_tuple == target_tuple:
                    return False
                elif op == ">=" and inst_tuple < target_tuple:
                    return False
                elif op == "<=" and inst_tuple > target_tuple:
                    return False
                elif op == ">" and inst_tuple <= target_tuple:
                    return False
                elif op == "<" and inst_tuple >= target_tuple:
                    return False
                elif op == "~=" and (inst_tuple < target_tuple or inst_tuple[0] != target_tuple[0]):
                    return False

            return True

    @staticmethod
    def extract_extras(token: str) -> list[str]:
        """Bezpečne vytiahne extras z reťazca (napr. 'requests[socks,ssl]>=2.0' -> ['socks', 'ssl'])."""
        if not token:
            return []
        clean = token.split(';')[0].strip()
        match = re.search(r'\[([^\]]+)\]', clean)
        if match:
            return [RequirementsParser._normalize(e) for e in match.group(1).split(',') if e.strip()]
        return []

    @staticmethod
    def parse_extras_map(
        file_path: str,
        pip_e_root: str = None,
        target_env: dict = None,
        keep_markers: bool = False,
    ) -> dict[str, list[str]]:
        """Vráti mapu {rodič: [extra1, extra2]} cez jednotný parser."""
        extras_map = {}
        if not file_path or not (os.path.isfile(file_path) or os.path.isdir(file_path)):
            return extras_map
        reqs = RequirementsParser.parse_requirements(
            file_path, pip_e_root=pip_e_root, target_env=target_env, keep_markers=keep_markers
        )
        for norm_name, full_specs in reqs.items():
            exts = []
            for full_spec in full_specs:
                for ext in RequirementsParser.extract_extras(full_spec):
                    if ext not in exts:
                        exts.append(ext)
            if exts:
                extras_map[norm_name] = exts
        return extras_map