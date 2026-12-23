import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .enums import ScanStatus
from .exceptions import (
    OSVAPIError,
    OSVConnectionError,
    OSVParseError,
    OSVScanError,
    OSVTimeoutError,
)
from .messages import OSVMessageKey
from .models import PackageScanResult
from .parser import parse_vulnerability


class OSVOnlineClient:
    """Zero-dependency HTTP client for the OSV.dev REST API."""

    BATCH_URL = "https://api.osv.dev/v1/querybatch"
    VULN_URL = "https://api.osv.dev/v1/vulns/{0}"
    ECOSYSTEM = "PyPI"
    TIMEOUT_SECONDS = 15.0
    DETAIL_TIMEOUT_SECONDS = 5.0
    MAX_WORKERS = 10
    USER_AGENT = "pyosvscan/0.1"

    _vuln_cache: dict[str, dict[str, Any]] = {}
    _cache_lock = threading.Lock()

    @classmethod
    def clear_cache(cls) -> None:
        """Clear the in-memory vulnerability details cache."""
        with cls._cache_lock:
            cls._vuln_cache.clear()

    @classmethod
    def query_packages_batch(
        cls,
        packages: list[tuple[str, str]],
        ecosystem: str = ECOSYSTEM,
        timeout: float = TIMEOUT_SECONDS,
    ) -> list[PackageScanResult]:
        """
        Query OSV.dev in two phases:
        1) /v1/querybatch to identify affected packages
        2) parallel /v1/vulns/{id} fetches for complete CVE/CVSS/fixed_version data
        """
        if not packages:
            return []

        queries = [
            {
                "package": {"name": name.strip(), "ecosystem": ecosystem},
                "version": version.strip(),
            }
            for name, version in packages
        ]

        raw_results = cls._post_querybatch(queries, timeout=timeout)

        if len(raw_results) != len(packages):
            raise OSVAPIError(OSVMessageKey.ERR_RESPONSE_MISMATCH)

        needed_vuln_ids: set[str] = set()
        for res in raw_results:
            for v in res.get("vulns") or []:
                vid = v.get("id")
                if vid:
                    needed_vuln_ids.add(str(vid))

        cls._fetch_all_vuln_details(list(needed_vuln_ids))

        parsed_results: list[PackageScanResult] = []
        for (pkg_name, pkg_version), res in zip(packages, raw_results):
            raw_vulns = res.get("vulns") or []
            vuln_records = []

            for v in raw_vulns:
                vid = str(v.get("id", ""))
                with cls._cache_lock:
                    full_detail = cls._vuln_cache.get(vid, v)
                vuln_records.append(parse_vulnerability(full_detail, target_pkg=pkg_name))

            status = ScanStatus.VULNERABLE if vuln_records else ScanStatus.SAFE
            parsed_results.append(
                PackageScanResult(
                    package_name=pkg_name,
                    installed_version=pkg_version,
                    status=status,
                    vulnerabilities=vuln_records,
                )
            )

        return parsed_results

    @classmethod
    def _post_querybatch(cls, queries: list[dict[str, Any]], timeout: float) -> list[dict[str, Any]]:
        body = json.dumps({"queries": queries}).encode("utf-8")
        req = urllib.request.Request(
            cls.BATCH_URL,
            data=body,
            headers={
                "User-Agent": cls.USER_AGENT,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status != 200:
                    raise OSVAPIError(OSVMessageKey.ERR_API_STATUS, status_code=resp.status)
                raw_text = resp.read().decode("utf-8")
        except OSVScanError:
            raise
        except urllib.error.HTTPError as e:
            raise OSVAPIError(OSVMessageKey.ERR_API_STATUS, status_code=e.code) from e
        except urllib.error.URLError as e:
            if isinstance(e.reason, TimeoutError) or "timed out" in str(e.reason).lower():
                raise OSVTimeoutError() from e
            raise OSVConnectionError() from e
        except TimeoutError as e:
            raise OSVTimeoutError() from e
        except Exception as e:
            raise OSVScanError(OSVMessageKey.ERR_UNEXPECTED, error=str(e)) from e

        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as e:
            raise OSVParseError(str(e)) from e

        return data.get("results") or []

    @classmethod
    def _fetch_all_vuln_details(cls, vuln_ids: list[str]) -> None:
        """Fetch full vulnerability JSON documents in parallel if not already cached."""
        with cls._cache_lock:
            ids_to_fetch = [vid for vid in vuln_ids if vid not in cls._vuln_cache]

        if not ids_to_fetch:
            return

        def fetch_one(vid: str) -> tuple[str, dict[str, Any]]:
            safe_id = urllib.parse.quote(vid, safe="")
            url = cls.VULN_URL.format(safe_id)
            req = urllib.request.Request(
                url,
                headers={"User-Agent": cls.USER_AGENT, "Accept": "application/json"},
                method="GET",
            )
            try:
                with urllib.request.urlopen(req, timeout=cls.DETAIL_TIMEOUT_SECONDS) as resp:
                    if resp.status == 200:
                        return vid, json.loads(resp.read().decode("utf-8"))
            except Exception:
                pass
            return vid, {}

        with ThreadPoolExecutor(max_workers=cls.MAX_WORKERS) as executor:
            for vid, detail in executor.map(fetch_one, ids_to_fetch):
                if detail:
                    with cls._cache_lock:
                        cls._vuln_cache[vid] = detail