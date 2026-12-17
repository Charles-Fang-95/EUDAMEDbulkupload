#!/usr/bin/env python3
"""Check EUDAMED official technical documents against the pinned local manifest.

This script is intentionally stdlib-only so it can run in GitHub Actions without
installing project dependencies. It reports changes; it never modifies source
code or user templates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET


ROOT_DIR = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT_DIR / "official_docs" / "official_sources_manifest.json"
DEFAULT_URLS = {
    "production": "https://webgate.ec.europa.eu/eudamed-help/en/documentation/technical-documentation.html",
    "playground": "https://webgate.ec.europa.eu/eudamed-play-help/en/documentation/technical-documentation.html",
}
USER_AGENT = "eudamed-bulkupload-official-docs-check/1.1"

SOURCE_QUERIES = {
    "xsd_schemas": ("xsd", "schemas"),
    "data_dictionary": ("data", "dictionary"),
    "business_rules": ("business", "rules"),
    "enumerations": ("enumerations",),
    "services_definition": ("services", "definition"),
    "eo_samples": ("eo", "samples"),
}

VERSION_FULL_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:\.[0-9]+)?$")
XS_NS = {"xs": "http://www.w3.org/2001/XMLSchema"}


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[dict] = []
        self._current_href = ""
        self._text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        attrs_dict = {name.lower(): value or "" for name, value in attrs}
        self._current_href = attrs_dict.get("href", "")
        self._text_parts = []

    def handle_data(self, data: str) -> None:
        if self._current_href:
            self._text_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._current_href:
            self.links.append({"href": self._current_href, "text": " ".join("".join(self._text_parts).split())})
            self._current_href = ""
            self._text_parts = []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="official-update-report", help="Directory for JSON and Markdown reports.")
    parser.add_argument(
        "--local-baseline-only",
        action="store_true",
        help="Do not use the network; report the currently pinned manifest only. Useful for local smoke tests.",
    )
    parser.add_argument(
        "--environment",
        choices=("all", "production", "playground"),
        default="all",
        help="Which official EUDAMED environment(s) to check.",
    )
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest()

    if args.local_baseline_only:
        report = baseline_report(manifest)
    else:
        report = check_remote(manifest, env_filter=args.environment)

    write_reports(report, output_dir)
    return 0


def load_manifest() -> dict:
    if not MANIFEST_PATH.exists():
        return {"sources": {}, "environments": {}, "enum_baseline": {}, "expected_xsd_version": ""}
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _manifest_environments(manifest: dict, env_filter: str = "all") -> dict[str, dict]:
    envs = manifest.get("environments")
    if not envs:
        envs = {
            "production": {
                "technical_documentation_url": DEFAULT_URLS["production"],
                "expected_xsd_version": manifest.get("expected_xsd_version", ""),
                "sources": manifest.get("sources") or {},
            }
        }
    if env_filter == "all":
        return envs
    return {k: v for k, v in envs.items() if k == env_filter}


def baseline_report(manifest: dict) -> dict:
    return {
        "changed": False,
        "mode": "local-baseline-only",
        "expected_xsd_version": manifest.get("expected_xsd_version", ""),
        "sources": {
            key: {
                "label": item.get("label", key),
                "status": "baseline",
                "sha256": item.get("sha256", ""),
                "size": item.get("size", 0),
            }
            for key, item in (manifest.get("sources") or {}).items()
        },
        "environments": {
            env: {
                "expected_xsd_version": cfg.get("expected_xsd_version", ""),
                "enums": cfg.get("enum_baseline", manifest.get("enum_baseline", {})),
                "sources": {
                    key: {
                        "label": item.get("label", key),
                        "status": "baseline",
                        "sha256": item.get("sha256", ""),
                        "size": item.get("size", 0),
                    }
                    for key, item in (cfg.get("sources") or {}).items()
                },
            }
            for env, cfg in _manifest_environments(manifest).items()
        },
        "enums": manifest.get("enum_baseline", {}),
        "errors": [],
    }


def check_remote(manifest: dict, env_filter: str = "all") -> dict:
    report = {
        "changed": False,
        "mode": "remote",
        "expected_xsd_version": manifest.get("expected_xsd_version", ""),
        "sources": {},
        "environments": {},
        "enums": {},
        "errors": [],
    }
    envs = _manifest_environments(manifest, env_filter=env_filter)
    for env_name, env_cfg in envs.items():
        env_url = env_cfg.get("technical_documentation_url") or DEFAULT_URLS.get(env_name, "")
        expected_ver = env_cfg.get("expected_xsd_version") or manifest.get("expected_xsd_version", "")
        env_report = {
            "changed": False,
            "url": env_url,
            "expected_xsd_version": expected_ver,
            "sources": {},
            "enums": {},
            "errors": [],
        }
        try:
            html = fetch_text(env_url)
        except Exception as exc:  # noqa: BLE001 - report, do not crash scheduled workflow.
            msg = f"[{env_name}] Cannot fetch technical documentation page: {exc}"
            env_report["errors"].append(msg)
            env_report["changed"] = True
            report["errors"].append(msg)
            report["changed"] = True
            report["environments"][env_name] = env_report
            continue

        links = extract_links(html, env_url)
        selected = select_source_links(links)
        baseline_sources = env_cfg.get("sources") or {}

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            xsd_file = None
            for key, baseline in baseline_sources.items():
                url = baseline.get("url") or selected.get(key, "")
                item = {
                    "label": baseline.get("label", key),
                    "url": url,
                    "status": "missing-link" if not url else "ok",
                    "baseline_sha256": baseline.get("sha256", ""),
                    "baseline_size": baseline.get("size", 0),
                }
                if not url:
                    env_report["changed"] = True
                    env_report["errors"].append(f"[{env_name}] Missing download link for {key}")
                    env_report["sources"][key] = item
                    continue
                try:
                    data = fetch_bytes(url)
                except Exception as exc:  # noqa: BLE001
                    item["status"] = "download-error"
                    item["error"] = str(exc)
                    env_report["changed"] = True
                    env_report["errors"].append(f"[{env_name}] Download failed for {key}: {exc}")
                    env_report["sources"][key] = item
                    continue
                sha = hashlib.sha256(data).hexdigest()
                item["sha256"] = sha
                item["size"] = len(data)
                item["changed"] = sha != baseline.get("sha256") or len(data) != baseline.get("size")
                if item["changed"]:
                    item["status"] = "changed"
                    env_report["changed"] = True
                if key == "xsd_schemas":
                    xsd_file = tmp_dir / f"{env_name}_xsd_schemas.zip"
                    xsd_file.write_bytes(data)
                env_report["sources"][key] = item

            if xsd_file and xsd_file.exists():
                enums = inspect_xsd_zip(xsd_file)
                env_report["enums"] = enums
                if enums.get("errors"):
                    env_report["changed"] = True
                    env_report["errors"].extend(f"[{env_name}] {e}" for e in enums["errors"])
                if not enums.get("xsd_version"):
                    env_report["changed"] = True
                    env_report["errors"].append(f"[{env_name}] Unable to parse XSD version from MessageType.xsd")
                elif enums.get("xsd_version") != expected_ver:
                    env_report["changed"] = True
                    enums["xsd_version_changed"] = True
                baseline_enums = env_cfg.get("enum_baseline") or manifest.get("enum_baseline") or {}
                for enum_name, value in list(enums.items()):
                    if enum_name.endswith("_count") and enum_name in baseline_enums and baseline_enums.get(enum_name) != value:
                        env_report["changed"] = True
                        enums[f"{enum_name}_changed"] = True
            else:
                env_report["changed"] = True
                env_report["errors"].append(f"[{env_name}] XSD archive was not downloaded; cannot verify schema")

        if env_report["changed"]:
            report["changed"] = True
        report["errors"].extend(env_report["errors"])
        report["environments"][env_name] = env_report
        if env_name == "production":
            report["sources"] = env_report["sources"]
            report["enums"] = env_report["enums"]

    return report


def fetch_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", errors="ignore")


def fetch_bytes(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def extract_links(html: str, base_url: str) -> list[dict]:
    parser = LinkParser()
    parser.feed(html)
    links = []
    for link in parser.links:
        href = urllib.parse.urljoin(base_url, link["href"])
        links.append({"href": href, "text": link["text"]})
    return links


def select_source_links(links: list[dict]) -> dict[str, str]:
    selected: dict[str, str] = {}
    for key, keywords in SOURCE_QUERIES.items():
        for link in links:
            haystack = f"{link.get('text', '')} {urllib.parse.unquote(link.get('href', ''))}".lower()
            if all(keyword in haystack for keyword in keywords):
                selected[key] = link["href"]
                break
    return selected


def safe_extract_zip(zip_path: Path, dest_dir: Path) -> list[Path]:
    """Safely extract a ZIP normalizing Windows backslashes and blocking path traversal."""
    resolved_dest = dest_dir.resolve()
    extracted: list[Path] = []
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            norm = info.filename.replace("\\", "/").lstrip("/")
            if not norm or norm.endswith("/"):
                continue
            target = (dest_dir / norm).resolve()
            if resolved_dest not in target.parents:
                raise ValueError(f"Unsafe ZIP entry path: {info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(info.filename))
            extracted.append(target)
    return extracted


def inspect_xsd_zip(zip_path: Path) -> dict:
    errors: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        try:
            all_files = safe_extract_zip(zip_path, tmp_dir)
        except Exception as exc:  # noqa: BLE001
            return {"xsd_file_count": 0, "xsd_version": "", "errors": [f"Failed to extract XSD zip: {exc}"]}
        files = [path for path in all_files if path.suffix.lower() == ".xsd"]
        msg_xsd = find_file(files, "MessageType.xsd")
        country_xsd = find_file(files, "CountryEnum.xsd")
        lang_xsd = find_file(files, "LanguageSpecificNameType.xsd")
        udidi_xsd = find_file(files, "UDIDIType.xsd")
        common_xsd = find_file(files, "CommonDeviceType.xsd")

        for label, found in (
            ("MessageType.xsd", msg_xsd),
            ("CountryEnum.xsd", country_xsd),
            ("LanguageSpecificNameType.xsd", lang_xsd),
            ("UDIDIType.xsd", udidi_xsd),
            ("CommonDeviceType.xsd", common_xsd),
        ):
            if found is None:
                errors.append(f"Missing required XSD file: {label}")

        report = {
            "xsd_file_count": len(files),
            "xsd_version": fixed_version(msg_xsd),
            "language_count": enum_count(lang_xsd, "LanguageEnum"),
            "country_count": enum_count(country_xsd, "EUCountryWithSpecialEnum"),
            "country_enum_count": enum_count(country_xsd, "CountryEnum"),
            "noneu_country_enum_count": enum_count(country_xsd, "NONEUCountryEnum"),
            "issuing_entity_count": enum_count(udidi_xsd, "IssuingEntityTypeEnum"),
            "storage_condition_count": enum_count(common_xsd, "StorageHandlingConditionEnum"),
            "critical_warning_count": enum_count(common_xsd, "CriticalWarningEnum"),
            "errors": errors,
        }
        return report


def find_file(files: list[Path], filename: str) -> Path | None:
    matches = [path for path in files if path.name == filename]
    if not matches:
        return None
    return sorted(matches, key=lambda path: len(path.parts))[0]


def fixed_version(path: Path | None) -> str:
    if not path or not path.exists():
        return ""
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return ""
    for attr in root.findall(".//xs:attribute[@name='version']", XS_NS):
        fixed = (attr.attrib.get("fixed") or "").strip()
        if fixed and VERSION_FULL_RE.fullmatch(fixed):
            return fixed
    return ""


def enum_count(path: Path | None, type_name: str) -> int:
    if not path or not path.exists():
        return 0
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return 0
    restriction = root.find(f".//xs:simpleType[@name='{type_name}']/xs:restriction", XS_NS)
    if restriction is None:
        return 0
    return len([enum for enum in restriction.findall("xs:enumeration", XS_NS) if enum.attrib.get("value")])


def write_reports(report: dict, output_dir: Path) -> None:
    (output_dir / "official_update_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "official_update_report.md").write_text(markdown_report(report), encoding="utf-8")


def markdown_report(report: dict) -> str:
    lines = [
        "# EUDAMED Official Documentation Check",
        "",
        f"- Mode: `{report.get('mode', '')}`",
        f"- Changed: `{bool(report.get('changed'))}`",
    ]
    for name, env in (report.get("environments") or {"production": report}).items():
        lines += [
            "", f"## {name.title()}", "",
            f"- Expected XSD version: `{env.get('expected_xsd_version', '')}`",
            "", "| Key | Status | Size | SHA-256 | URL |", "|---|---:|---:|---|---|",
        ]
        for key, item in env.get("sources", {}).items():
            size = item.get("size", item.get("baseline_size", ""))
            sha = item.get("sha256", item.get("baseline_sha256", ""))
            lines.append(f"| {key} | {item.get('status', '')} | {size} | `{sha}` | {item.get('url', '')} |")
        if env.get("enums"):
            lines += ["", "### XSD / Enum Snapshot", "", "| Item | Value |", "|---|---:|"]
            for key, value in env["enums"].items():
                if key != "errors":
                    lines.append(f"| {key} | `{value}` |")
    if report.get("errors"):
        lines += ["", "## Errors", ""]
        lines.extend(f"- {error}" for error in report["errors"])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
