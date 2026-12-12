import hashlib
import re
import urllib.error
import urllib.request
from pathlib import Path
from xml.etree import ElementTree as ET

from .constants import (
    EXPECTED_XSD_BUNDLE_SHA256,
    EXPECTED_XSD_FILE_COUNT,
    LOCAL_MESSAGE_XSD,
    OFFICIAL_DOCS_DIR,
    SCHEMA_VERSION,
    TARGET_ENVIRONMENT,
    TECHNICAL_DOCUMENTATION_URL,
)

# Matches 3- or 4-segment numeric XSD versions with strict numeric/dot boundaries
# (e.g. 3.0.30, 3.0.36.1; will not truncate 3.0.36.1 to 3.0.36 or match 3.0.36.1.2).
VERSION_RE = r"(?<![0-9.])([0-9]+\.[0-9]+\.[0-9]+(?:\.[0-9]+)?)(?![0-9.])"
VERSION_FULL_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:\.[0-9]+)?$")
_XS_NS = {"xs": "http://www.w3.org/2001/XMLSchema"}


def _local_xsd_bundle_dir() -> Path:
    """Resolve the root directory of the unpacked production XSD bundle."""
    if LOCAL_MESSAGE_XSD.name == "MessageType.xsd" and len(LOCAL_MESSAGE_XSD.parents) >= 3:
        candidate = LOCAL_MESSAGE_XSD.parents[2]
        if candidate.is_dir():
            return candidate
    return OFFICIAL_DOCS_DIR / "unpacked" / "xsd_production"


def get_tool_xsd_version() -> str:
    """Return the tool's declared target XSD version (independent of local XSD files)."""
    return SCHEMA_VERSION


def get_local_xsd_version() -> str:
    """Parse the fixed message version attribute from the local bundled MessageType.xsd."""
    if not LOCAL_MESSAGE_XSD.exists():
        return ""
    try:
        root = ET.parse(LOCAL_MESSAGE_XSD).getroot()
    except (ET.ParseError, OSError):
        return ""
    for attr in root.findall(".//xs:attribute[@name='version']", _XS_NS):
        fixed = (attr.attrib.get("fixed") or "").strip()
        if fixed and VERSION_FULL_RE.fullmatch(fixed):
            return fixed
    return ""


def _compute_bundle_snapshot(xsd_dir: Path) -> tuple[int, str]:
    """Compute fresh XSD file count and deterministic SHA-256 over all .xsd files in xsd_dir."""
    if not xsd_dir.is_dir():
        return 0, ""
    hasher = hashlib.sha256()
    file_count = 0
    # Path ordering is case-insensitive on Windows. Sort case-sensitive path
    # components explicitly so every platform hashes the same byte sequence.
    for path in sorted(xsd_dir.rglob("*.xsd"), key=lambda p: p.relative_to(xsd_dir).parts):
        if not path.is_file():
            continue
        rel = path.relative_to(xsd_dir).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(path.read_bytes())
        hasher.update(b"\0")
        file_count += 1
    if file_count == 0:
        return 0, ""
    return file_count, hasher.hexdigest()


def get_local_xsd_bundle_sha256() -> str:
    """Compute a fresh deterministic SHA-256 over all files in the local unpacked XSD bundle."""
    _, digest = _compute_bundle_snapshot(_local_xsd_bundle_dir())
    return digest


def verify_local_xsd_bundle() -> dict:
    """Verify whole-bundle integrity (file count and deterministic SHA-256) without runtime lxml."""
    xsd_dir = _local_xsd_bundle_dir()
    file_count, digest = _compute_bundle_snapshot(xsd_dir)
    error = ""
    if file_count == 0:
        error = "本地官方 XSD 目录缺失或为空。"
    elif file_count != EXPECTED_XSD_FILE_COUNT:
        error = (
            f"本地官方 XSD 包文件不完整（当前 {file_count} 个文件，期望 {EXPECTED_XSD_FILE_COUNT} 个）。"
        )
    elif digest != EXPECTED_XSD_BUNDLE_SHA256:
        error = (
            "本地官方 XSD 包内容哈希与已验证官方快照不一致"
            f"（当前 {digest[:12]}...，期望 {EXPECTED_XSD_BUNDLE_SHA256[:12]}...）。"
        )
    return {
        "ok": not error,
        "file_count": file_count,
        "expected_file_count": EXPECTED_XSD_FILE_COUNT,
        "sha256": digest,
        "expected_sha256": EXPECTED_XSD_BUNDLE_SHA256,
        "error": error,
    }


def get_official_xsd_version(timeout: int = 8) -> tuple[str, str]:
    try:
        with urllib.request.urlopen(TECHNICAL_DOCUMENTATION_URL, timeout=timeout) as response:
            html = response.read().decode("utf-8", errors="ignore")
    except (OSError, urllib.error.URLError) as exc:
        return "", f"无法访问官方技术文档页：{exc}"

    version = _extract_xsd_version(html)
    if version:
        return version, ""
    return "", "已访问官方技术文档页，但没有识别到 XSD schemas 版本。"


def build_xsd_version_report(check_online: bool = True) -> dict:
    tool_version = get_tool_xsd_version()
    local_version = get_local_xsd_version()
    bundle = verify_local_xsd_bundle()
    official_version, error = get_official_xsd_version() if check_online else ("", "")

    if not local_version:
        status = "missing_local"
    elif not bundle["ok"]:
        status = "corrupt_local"
    elif tool_version != local_version:
        status = "mismatch"
    elif official_version:
        status = "ok" if tool_version == official_version else "mismatch"
    else:
        status = "local_only"

    return {
        "target_environment": TARGET_ENVIRONMENT,
        "tool_version": tool_version,
        "local_xsd_version": local_version,
        "local_xsd_bundle_ok": bundle["ok"],
        "local_xsd_file_count": bundle["file_count"],
        "local_xsd_bundle_sha256": bundle["sha256"],
        "local_xsd_bundle_error": bundle["error"],
        "official_xsd_version": official_version,
        "official_url": TECHNICAL_DOCUMENTATION_URL,
        "status": status,
        "error": error or bundle["error"],
    }


def _extract_xsd_version(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)

    # Prefer explicit "XSD schemas ... (v X.Y.Z[.W])" phrasing to avoid nearby platform versions
    xsd_v_match = re.search(
        r"XSD\s+schemas.{0,120}?\bv\s*" + VERSION_RE,
        text,
        re.IGNORECASE,
    )
    if xsd_v_match:
        return xsd_v_match.group(1)

    xsd_match = re.search(
        r"XSD\s+schemas.{0,120}?" + VERSION_RE,
        text,
        re.IGNORECASE,
    )
    if xsd_match:
        return xsd_match.group(1)

    nearby_v_match = re.search(
        r"\bXSD\b.{0,120}?\bv\s*" + VERSION_RE,
        text,
        re.IGNORECASE,
    )
    if nearby_v_match:
        return nearby_v_match.group(1)

    return ""
