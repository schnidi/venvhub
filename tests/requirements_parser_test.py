# -*- coding: utf-8 -*-
#------------------------------------------------------------------------------
# Súbor: tests/requirements_parser_test.py
# Dátovo riadený test pre RequirementsParser nad requirements_parser_cases.json.
# Stačí pridávať nové formáty do JSONu – ak parser zlyhá, presne vypíše
# identifikátor prípadu, metódu a problémový formát.
#------------------------------------------------------------------------------

import os
import sys
import json
import tempfile
import unittest

# =============================================================================
# PREPÍNAČ VÝPISU DO KONZOLY:
#   True  = vypíše každý vstup, reálny výstup parsera aj očakávaný výsledok
#   False = tichý režim (vypíše len prípadné zlyhanie a záverečný súhrn)
# =============================================================================
SHOW_PARSER_OUTPUT = True

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.logic.sluzby.requirements_parser import RequirementsParser

CASES_JSON_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "requirements_parser_cases.json"
)


class TestRequirementsParserFromJson(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not os.path.isfile(CASES_JSON_PATH):
            raise FileNotFoundError(f"Chýba súbor s testovacími prípadmi: {CASES_JSON_PATH}")

        with open(CASES_JSON_PATH, "r", encoding="utf-8") as f:
            cls.cases = json.load(f)

        cls.target_env = cls.cases.get("target_env")
        cls.checked_count = 0

        if SHOW_PARSER_OUTPUT:
            print(f"\n Cieľové prostredie (target_env): {json.dumps(cls.target_env, ensure_ascii=False)}")

    def _log_section(self, section: str):
        if SHOW_PARSER_OUTPUT:
            print(f"\n{'=' * 70}\n🔍 [{section}]\n{'=' * 70}")

    def _log_case(self, case_id: str, raw_input: str, actual, expected, is_ok: bool):
        if not SHOW_PARSER_OUTPUT:
            return
        status = "✅ OK" if is_ok else "❌ CHYBA"
        print(f"  [{case_id}] {status}")
        print(f"    vstup:     {raw_input}")
        print(f"    parser:    {actual!r}")
        print(f"    očakávané: {expected!r}")

    def _fail_msg(self, section: str, case_id: str, raw_input, expected, actual, extra: str = "") -> str:
        msg = (
            f"\n[PARSER PROBLÉM | sekcia={section} | id={case_id}]\n"
            f"  Vstupný formát: {raw_input!r}\n"
            f"  Očakávané:      {expected!r}\n"
            f"  Zistené:        {actual!r}"
        )
        if extra:
            msg += f"\n  Detail:         {extra}"
        return msg

    def test_extract_package_name(self):
        section = "extract_package_name"
        self._log_section(section)
        for case in self.cases.get(section, []):
            cid = case["id"]
            raw_input = case["input"]
            with self.subTest(section=section, id=cid, input=raw_input):
                actual_raw = RequirementsParser._extract_package_name(raw_input)
                actual_norm = RequirementsParser._normalize(actual_raw) if actual_raw else ""

                actual_pair = {"raw": actual_raw, "norm": actual_norm}
                expected_pair = {"raw": case["expected_raw"], "norm": case["expected_norm"]}
                self._log_case(cid, repr(raw_input), actual_pair, expected_pair, actual_pair == expected_pair)

                self.assertEqual(
                    actual_raw,
                    case["expected_raw"],
                    self._fail_msg(section, cid, raw_input, case["expected_raw"], actual_raw, "_extract_package_name")
                )
                self.assertEqual(
                    actual_norm,
                    case["expected_norm"],
                    self._fail_msg(section, cid, raw_input, case["expected_norm"], actual_norm, "_normalize")
                )
                type(self).checked_count += 1

    def test_extract_extras(self):
        section = "extract_extras"
        self._log_section(section)
        for case in self.cases.get(section, []):
            cid = case["id"]
            raw_input = case["input"]
            with self.subTest(section=section, id=cid, input=raw_input):
                actual = RequirementsParser.extract_extras(raw_input)
                self._log_case(cid, repr(raw_input), actual, case["expected"], actual == case["expected"])
                self.assertEqual(
                    actual,
                    case["expected"],
                    self._fail_msg(section, cid, raw_input, case["expected"], actual)
                )
                type(self).checked_count += 1

    def test_has_version_specifier(self):
        section = "has_version_specifier"
        self._log_section(section)
        for case in self.cases.get(section, []):
            cid = case["id"]
            raw_input = case["input"]
            with self.subTest(section=section, id=cid, input=raw_input):
                actual = RequirementsParser.has_version_specifier(raw_input)
                self._log_case(cid, repr(raw_input), actual, case["expected"], actual == case["expected"])
                self.assertEqual(
                    actual,
                    case["expected"],
                    self._fail_msg(section, cid, raw_input, case["expected"], actual)
                )
                type(self).checked_count += 1

    def test_is_version_locked(self):
        section = "is_version_locked"
        self._log_section(section)
        for case in self.cases.get(section, []):
            cid = case["id"]
            raw_input = case["input"]
            with self.subTest(section=section, id=cid, input=raw_input):
                actual = RequirementsParser.is_version_locked(raw_input, target_env=self.target_env)
                self._log_case(cid, repr(raw_input), actual, case["expected"], actual == case["expected"])
                self.assertEqual(
                    actual,
                    case["expected"],
                    self._fail_msg(section, cid, raw_input, case["expected"], actual)
                )
                type(self).checked_count += 1

    def test_is_same_spec(self):
        section = "is_same_spec"
        self._log_section(section)
        for case in self.cases.get(section, []):
            cid = case["id"]
            spec_a = case["spec_a"]
            spec_b = case["spec_b"]
            with self.subTest(section=section, id=cid, spec_a=spec_a, spec_b=spec_b):
                actual = RequirementsParser.is_same_spec(spec_a, spec_b)
                self._log_case(cid, f"{spec_a!r}  <==>  {spec_b!r}", actual, case["expected"], actual == case["expected"])
                self.assertEqual(
                    actual,
                    case["expected"],
                    self._fail_msg(section, cid, f"{spec_a!r} vs {spec_b!r}", case["expected"], actual)
                )
                type(self).checked_count += 1

    def test_is_satisfied(self):
        section = "is_satisfied"
        self._log_section(section)
        for case in self.cases.get(section, []):
            cid = case["id"]
            spec = case["spec"]
            installed = case["installed"]
            with self.subTest(section=section, id=cid, spec=spec, installed=installed):
                actual = RequirementsParser.is_satisfied(spec, installed, target_env=self.target_env)
                self._log_case(cid, f"spec={spec!r} | disk={installed!r}", actual, case["expected"], actual == case["expected"])
                self.assertEqual(
                    actual,
                    case["expected"],
                    self._fail_msg(section, cid, f"spec={spec!r}, installed={installed!r}", case["expected"], actual)
                )
                type(self).checked_count += 1

    def test_is_marker_valid(self):
        section = "is_marker_valid"
        self._log_section(section)
        for case in self.cases.get(section, []):
            cid = case["id"]
            spec = case["spec"]
            with self.subTest(section=section, id=cid, spec=spec):
                actual = RequirementsParser.is_marker_valid(spec, target_env=self.target_env)
                self._log_case(cid, repr(spec), actual, case["expected"], actual == case["expected"])
                self.assertEqual(
                    actual,
                    case["expected"],
                    self._fail_msg(section, cid, spec, case["expected"], actual)
                )
                type(self).checked_count += 1

    def test_parse_requirements_files(self):
        section = "parse_requirements_files"
        self._log_section(section)
        for case in self.cases.get(section, []):
            cid = case["id"]
            with self.subTest(section=section, id=cid):
                with tempfile.TemporaryDirectory() as tmp_root:
                    proj_dir = os.path.join(tmp_root, "proj")
                    os.makedirs(proj_dir, exist_ok=True)

                    # Vytvoríme súbor mimo projektu na overenie ochrany Path Traversal
                    with open(os.path.join(tmp_root, "outside_secret.txt"), "w", encoding="utf-8") as f:
                        f.write("secret-should-not-load\n")

                    ed = case.get("local_editable_pkg")
                    if ed:
                        ed_dir = os.path.join(proj_dir, ed["dir"])
                        os.makedirs(ed_dir, exist_ok=True)
                        with open(os.path.join(ed_dir, "pyproject.toml"), "w", encoding="utf-8") as f:
                            f.write(f'[project]\nname = "{ed["name"]}"\nversion = "0.1.0"\n')

                    for fname, lines in case["files"].items():
                        fpath = os.path.join(proj_dir, fname)
                        with open(fpath, "w", encoding="utf-8") as f:
                            f.write("\n".join(lines) + "\n")

                    req_path = os.path.join(proj_dir, "requirements.txt")
                    parsed = RequirementsParser.parse_requirements(
                        req_path,
                        target_env=self.target_env,
                        keep_markers=case.get("keep_markers", True)
                    )

                    actual_keys = sorted(parsed.keys())
                    expected_keys = sorted(case["expected_keys"])

                    if SHOW_PARSER_OUTPUT:
                        status = "✅ OK" if actual_keys == expected_keys else "❌ CHYBA"
                        print(f"  [{cid}] {status}")
                        print(f"    vyparsované kľúče: {actual_keys}")
                        print(f"    očakávané kľúče:   {expected_keys}")
                        print(f"    kompletný výstup parse_requirements:\n{json.dumps(parsed, indent=6, ensure_ascii=False)}")

                    self.assertEqual(
                        actual_keys,
                        expected_keys,
                        self._fail_msg(section, cid, "requirements.txt", expected_keys, actual_keys, "Chýbajúce alebo navyše kľúče")
                    )

                    for pkg_key, exp_count in case.get("expected_counts", {}).items():
                        act_count = len(parsed.get(pkg_key, []))
                        self.assertEqual(
                            act_count,
                            exp_count,
                            self._fail_msg(section, cid, pkg_key, exp_count, act_count, f"Počet riadkov pre {pkg_key}: {parsed.get(pkg_key)}")
                        )
                    type(self).checked_count += 1

    @classmethod
    def tearDownClass(cls):
        print(f"\n✅ RequirementsParser JSON test skontroloval {cls.checked_count} prípadov zo súboru {os.path.basename(CASES_JSON_PATH)}.")


if __name__ == "__main__":
    unittest.main(verbosity=2)