from tempfile import TemporaryDirectory
from . import submission as rules
from EUDAMED_TOOL_v2.validator import additional_description_errors, registration_profile

import csv
import html
import io
import re
import uuid
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from xml.dom import minidom

from .constants import (
    BULK_UPLOAD_ENTITY_LIMIT,
    EXPORT_DIR,
    TARGET_ENVIRONMENT,
    TOOL_VERSION,
    canonical_service_type,
)
from .template_schema import ENUM_SOURCES, is_retired_orthopedic, RETIRED_ORTHOPEDIC_MESSAGE
from .legacy_identifiers import LegacyIdentifierError, resolve_legacy_identifiers
from .xsd_version import get_local_xsd_bundle_sha256, get_tool_xsd_version
from .storage import Repository

NS = {
    "pd": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/PD/v1",
    "pda": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/PD/ProductDesigner/v1",
    "party": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Party/v1",
    "address": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/Party/Address/v1",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
    "m": "https://ec.europa.eu/tools/eudamed/dtx/servicemodel/Message/v1",
    "s": "https://ec.europa.eu/tools/eudamed/dtx/servicemodel/Service/v1",
    "e": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/v1",
    "device": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/Device/v1",
    "basicudi": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/Device/BasicUDI/v1",
    "udidi": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/UDIDI/v1",
    "commondi": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/Device/CommonDevice/v1",
    "lsn": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/Common/LanguageSpecific/v1",
    "mktinfo": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/MktInfo/v1",
    "marketinfo": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/MktInfo/MarketInfo/v1",
    "links": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/Links/v1",
    "eudi": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/Device/LegacyDevice/EUDI/v1",
    "eudididata": "https://ec.europa.eu/tools/eudamed/dtx/datamodel/Entity/Device/LegacyDevice/EUDIData/v1",
}
SCHEMA_LOCATION = (
    "https://ec.europa.eu/tools/eudamed/dtx/servicemodel/Message/v1 "
    "https://webgate.ec.europa.eu/tools/eudamed/dtx/service/Message.xsd"
)
RECIPIENT_NODE_ID = "eDelivery:EUDAMED"

for prefix, uri in NS.items():
    ET.register_namespace(prefix, uri)

ISSUING_ENTITY_MAP = {
    "GS1": "GS1",
    "HIBCC": "HIBCC",
    "ICCBBA": "ICCBBA",
    "IFA": "IFA",
    "EUDAMED": "EUDAMED",
    "9999": "GS1",
    "9998": "HIBCC",
    "9997": "ICCBBA",
}
RISK_CLASS_MAP = {
    "Class I": "CLASS_I",
    "Class IIa": "CLASS_IIA",
    "Class IIb": "CLASS_IIB",
    "Class III": "CLASS_III",
    "Class A": "CLASS_A",
    "Class B": "CLASS_B",
    "Class C": "CLASS_C",
    "Class D": "CLASS_D",
    "IVD Annex II List A": "IVD_ANNEX_II_LIST_A",
    "IVD Annex II List B": "IVD_ANNEX_II_LIST_B",
    "IVD Self Testing": "IVD_DEVICES_SELF_TESTING",
    "IVD General": "IVD_GENERAL",
    "AIMDD": "AIMDD",
    "IVD_ANNEX_II_LIST_A": "IVD_ANNEX_II_LIST_A",
    "IVD_ANNEX_II_LIST_B": "IVD_ANNEX_II_LIST_B",
    "IVD_DEVICES_SELF_TESTING": "IVD_DEVICES_SELF_TESTING",
    "IVD_GENERAL": "IVD_GENERAL",
}
DEVICE_TYPE_MAP = {
    "Regular Device": "DEVICE",
    "System": "SYSTEM",
    "Procedure Pack": "PROCEDURE_PACK",
}
DEVICE_STATUS_MAP = {
    "On the EU market": "ON_THE_MARKET",
    "No longer placed on the EU market": "NO_LONGER_PLACED_ON_THE_MARKET",
    "Not intended for the EU market": "NOT_INTENDED_FOR_EU_MARKET",
}
SUBSTANCE_TYPE_EXPORT_MAP = {
    "CMR 1A": ("udidi:CMRSubstanceType", "CMR_1A"),
    "CMR 1B": ("udidi:CMRSubstanceType", "CMR_1B"),
    "Endocrine Disrupting": ("udidi:EndocrineSubstanceType", "ENDOCRINE_DISRUPTING_SUBSTANCE"),
    "Medicinal Product Substance": ("udidi:MedicalHumanProductSubstanceType", "MEDICINAL_PRODUCT_SUBSTANCE"),
    "Human Blood or Plasma Substance": ("udidi:MedicalHumanProductSubstanceType", "HUMAN_PRODUCT_SUBSTANCE"),
}
SUBSTANCE_TYPE_ALIASES = {
    "CMR_1A": "CMR 1A",
    "CMR 1A": "CMR 1A",
    "CMR_1B": "CMR 1B",
    "CMR 1B": "CMR 1B",
    "ENDOCRINE_DISRUPTING_SUBSTANCE": "Endocrine Disrupting",
    "ENDOCRINE DISRUPTING": "Endocrine Disrupting",
    "MEDICINAL_PRODUCT_SUBSTANCE": "Medicinal Product Substance",
    "MEDICINAL PRODUCT SUBSTANCE": "Medicinal Product Substance",
    "HUMAN_PRODUCT_SUBSTANCE": "Human Blood or Plasma Substance",
    "HUMAN_BLOOD_OR_PLASMA_SUBSTANCE": "Human Blood or Plasma Substance",
    "HUMAN PRODUCT SUBSTANCE": "Human Blood or Plasma Substance",
    "HUMAN BLOOD OR PLASMA SUBSTANCE": "Human Blood or Plasma Substance",
}
PRODUCTION_IDENTIFIER_MAP = {
    "PI Lot/Batch Number": "BATCH_NUMBER",
    "PI Expiration Date": "EXPIRATION_DATE",
    "PI Manufacturing Date": "MANUFACTURING_DATE",
    "PI Serial Number": "SERIALISATION_NUMBER",
    "PI Software Identification": "SOFTWARE_IDENTIFICATION",
}
EU_COUNTRY_CODES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR",
    "DE", "EL", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL",
    "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO",
}

# 官方 XSD occurrence=1 的器械特征布尔字段：留空时工具仍按 false 输出，但预检要提示用户确认，
# 避免「漏填 Implantable 等于声明非植入」这类无声错报。按法规分组，只对该法规会输出的字段提示。
MANDATORY_BASIC_BOOLEANS = {
    "common_device": [
        "Presence of Human Tissues",
        "Presence of Animal Tissues",
    ],
    "mdr_mdd": [
        "Active Device",
        "Measuring Function",
        "Administer Medicine",
        "Implantable",
        "Reusable Surgical Instrument",
    ],
    "ivdr_ivdd": [
        "Companion Diagnostic (IVDR)",
        "Near Patient Testing (IVDR)",
        "Self-Testing (IVDR)",
        "Professional Testing (IVDR)",
        "Instrument (IVDR)",
        "Is it a Kit",
        "Microbial Origin (IVDR)",
        "Reagent",
    ],
}
MANDATORY_UDI_BOOLEANS = {
    "all": [
        "Single Use Device",
        "Device Labelled as Sterile",
        "Needs Sterilisation Before Use",
        "Trade Name Applicable",
    ],
    "mdr_mdd": [
        "Containing Latex",
        "Reprocessed Single Use Device",
    ],
    "ivdr": [
        "New Device (IVDR)",
    ],
}


def qn(prefix: str, local: str) -> str:
    return f"{{{NS[prefix]}}}{local}"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class BetaXMLExporter:
    def __init__(self, repository: Repository):
        self.repository = repository

    def export(self, service_type: str, record_ids: list[int], *, include_udi_post: bool = False) -> dict:
        service_type = canonical_service_type(service_type)
        published = []
        try:
            with TemporaryDirectory(dir=EXPORT_DIR.parent, prefix="staging-") as stage:
                with self.repository.transaction():
                    return self._export(service_type, record_ids, include_udi_post, Path(stage), published)
        except Exception:
            for path in published:
                path.unlink(missing_ok=True)
            raise

    def _export(self, service_type, record_ids, include_udi_post, stage, published):
        validation = self.validate(service_type, record_ids, include_udi_post=include_udi_post)
        if validation["errors"]:
            return validation

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex
        files = []
        all_codes = []
        for batch in validation["batches"]:
            all_codes.extend(batch["codes"])
        if len(set(all_codes)) != len(record_ids) or len(all_codes) != len(record_ids):
            validation["errors"].append("导出分片数量与选中记录数量不一致，已阻止导出以避免漏传或重复。")
            return validation

        for batch in validation["batches"]:
            root = self._build_batch_root(batch)
            self._check_message(batch, root)
            file_path = self._write_batch_xml(batch, root, timestamp, stage)
            batch_file = dict(batch)
            batch_file["file_path"] = str(file_path)
            batch_file["file_name"] = file_path.name
            files.append(batch_file)

        output_path = Path(files[0]["file_path"]) if len(files) == 1 else self._write_export_zip(service_type, timestamp, files, stage)
        ready = list(stage.iterdir())
        output_path = EXPORT_DIR / output_path.name
        for f in files:
            f["file_path"] = str(EXPORT_DIR / f["file_name"])
        validation["file_path"] = str(output_path)
        validation["codes"] = all_codes
        validation["batches"] = [self._public_batch(batch) for batch in validation["batches"]]
        validation["files"] = [self._public_batch(batch) for batch in files]

        job_id = self.repository.create_export_job(service_type, all_codes, str(output_path), validation)
        self.repository.mark_records_xml_generated(service_type, record_ids)
        for source in ready:
            target = EXPORT_DIR / source.name
            source.replace(target)
            published.append(target)
        validation["job_id"] = job_id
        return validation

    def _check_message(self, batch, root):
        # Guard each payload separately, including mixed Regulation and Legacy batches.
        service = batch["service_type"]
        if service not in {"UDI_DI.POST", "UDI_DI.PATCH", "DEVICE.POST"}:
            return
        by_code = {record["udi_code"]: record for record in batch["records"]}
        # Package nodes also have an identifier and status, but no independent market information.
        product_nodes = {qn("device", name) for name in (
            "UDIDIData", "MDRUDIDIData", "IVDRUDIDIData", "PRUDIDIData", "MDEUData", "IVDEUData")}
        seen = set()
        for node in root.iter():
            if node.tag in product_nodes:
                status = node.find(qn("udidi", "status"))
                identifier = node.find(qn("udidi", "identifier"))
                if status is None or identifier is None:
                    raise ValueError("Missing UDI identifier or status")
                code = identifier.findtext(qn("commondi", "DICode"))
                record = by_code.get(code)
                if not record or code in seen:
                    raise ValueError(f"Unexpected UDI identifier: {code}")
                seen.add(code)
                data = record["payload"]
                on_market = status.findtext(qn("commondi", "code")) == "ON_THE_MARKET"
                markets = node.findall(qn("udidi", "marketInfos"))
                if markets and (not on_market or data.get("Device Status") != "On the EU market"):
                    raise ValueError(f"{code} BR-UDID-046 unexpected marketInfos")
                if service == "UDI_DI.PATCH" and len(markets) != int(self._is_true(data.get("Correct First Market"))):
                    raise ValueError(f"{code} Unexpected marketInfos in UDI_DI.PATCH")
            typ = node.get(qn("xsi", "type"), "").split(":")[-1]
            if not typ.startswith(("MDEU", "IVDEU")) and node.tag.split("}")[-1] not in {"MDEUData", "IVDEUData"}:
                continue
            prohibited = {"deviceMarking", "packages", "productionIdentifier", "baseQuantity",
                          "annexXVI", "annexXVINonMedicalDeviceTypes", "annexXVIPurposes", "nonMedicalDeviceTypes"}
            if service == "UDI_DI.POST" or any(
                    child.tag.split("}")[-1] in prohibited or
                    child.get(qn("xsi", "type"), "").split(":")[-1] in {"CMRSubstanceType", "EndocrineSubstanceType"}
                    for child in node.iter()):
                raise ValueError("BR-DTX-UDID-089/095 Legacy XML rejected")
        if seen != set(by_code):
            raise ValueError("Missing UDI data in XML")
        if service == "UDI_DI.PATCH":
            if any(n.tag in {qn("udidi", "packages"), qn("udidi", "productDesignerActor")} for n in root.iter()):
                raise ValueError("Unexpected dedicated service in UDI_DI.PATCH")
            if len(list(root.iter(qn("udidi", "marketInfos")))) != sum(
                    self._is_true(i["payload"].get("Correct First Market")) for i in batch["records"]):
                raise ValueError("Unexpected marketInfos in UDI_DI.PATCH")

    def _build_batch_root(self, batch: dict):
        records = batch["records"]
        service_type = canonical_service_type(batch["service_type"])
        if service_type == "Basic_UDI.PATCH":
            return self._build_basic_patch(records)
        if service_type == "PRODUCT_DESIGNER.PUT":
            return self._build_product_designer_put(records)
        if service_type == "MARKET_INFO.PUT":
            return self._build_market_info_put(records)
        if service_type == "PACKAGE_UDI.PUT":
            return self._build_package_udi_put(records)
        if service_type == "UDI_DI.PATCH":
            return self._build_udi_patch(records)
        if service_type == "UDI_DI.POST":
            return self._build_udi_post(records)
        return self._build_device_post(records)

    def _write_batch_xml(self, batch: dict, root: ET.Element, timestamp: str, stage: Path):
        safe_service = batch["service_type"].replace(".", "_")
        output_path = stage / f"{safe_service}_{timestamp}_{batch['sequence']:03d}.xml"
        xml_bytes = minidom.parseString(ET.tostring(root, encoding="utf-8")).toprettyxml(
            indent="  ", encoding="UTF-8"
        )
        output_path.write_bytes(xml_bytes)
        return output_path

    def _write_export_zip(self, service_type: str, timestamp: str, files: list[dict], stage: Path):
        safe_service = service_type.replace(".", "_")
        zip_path = stage / f"{safe_service}_{timestamp}_bulk_upload.zip"
        csv_text = self._manifest_csv(files)
        html_text = self._manifest_html(service_type, files)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for item in files:
                archive.write(item["file_path"], arcname=item["file_name"])
            archive.writestr("manifest.csv", csv_text)
            archive.writestr("manifest.html", html_text)
        return zip_path

    def _public_batch(self, batch: dict) -> dict:
        return {key: value for key, value in batch.items() if key != "records"}

    def _manifest_csv(self, files: list[dict]) -> str:
        output = io.StringIO()
        writer = csv.writer(output)
        schema_ver = get_tool_xsd_version()
        bundle_sha = get_local_xsd_bundle_sha256()
        writer.writerow([
            "upload_order",
            "file_name",
            "service",
            "payload_entity",
            "record_count",
            "basic_udi_di",
            "depends_on_upload_order",
            "dependency_note",
            "udi_di_codes",
            "sender_actor",
            "target_environment",
            "schema_version",
            "schema_bundle_sha256",
            "tool_version",
        ])
        for item in files:
            writer.writerow([
                item["sequence"],
                item["file_name"],
                item["service_type"],
                item["payload_entity"],
                item["record_count"],
                " ".join(item.get("basic_codes") or []),
                item.get("depends_on") or "",
                item.get("dependency") or "",
                " ".join(item.get("codes") or []),
                item["sender"],
                TARGET_ENVIRONMENT,
                schema_ver,
                bundle_sha,
                TOOL_VERSION,
            ])
        return output.getvalue()

    def _manifest_html(self, service_type: str, files: list[dict]) -> str:
        rows = []
        for item in files:
            rows.append(
                "<tr>"
                f"<td>{item['sequence']}</td>"
                f"<td>{html.escape(item['file_name'])}</td>"
                f"<td>{html.escape(item['service_type'])}</td>"
                f"<td>{html.escape(item['payload_entity'])}</td>"
                f"<td>{item['record_count']}</td>"
                f"<td>{html.escape(' '.join(item.get('basic_codes') or []))}</td>"
                f"<td>{html.escape(str(item.get('depends_on') or ''))}</td>"
                f"<td>{html.escape(item.get('dependency') or '')}</td>"
                f"<td>{html.escape(' '.join(item.get('codes') or []))}</td>"
                f"<td>{html.escape(item['sender'])}</td>"
                "</tr>"
            )
        return f"""<!doctype html>
<html lang="zh">
<head>
  <meta charset="utf-8">
  <title>EUDAMED bulk upload manifest</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; color: #24312d; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ border: 1px solid #d8ded8; padding: 8px; vertical-align: top; }}
    th {{ background: #edf3ed; text-align: left; }}
    .warning {{ background: #fff4d8; padding: 12px; border-left: 4px solid #c98a00; }}
  </style>
</head>
<body>
  <h1>EUDAMED bulk upload manifest</h1>
  <p>Original selected service: <strong>{html.escape(service_type)}</strong> · Environment: <strong>{html.escape(TARGET_ENVIRONMENT)}</strong> · XSD: <strong>{html.escape(get_tool_xsd_version())}</strong> · Tool: <strong>{html.escape(TOOL_VERSION)}</strong></p>
  <p style="font-size: 12px; color: #556;">Schema bundle SHA-256: <code>{html.escape(get_local_xsd_bundle_sha256() or 'unknown')}</code></p>
  <p class="warning">如果某一行依赖前序上传，请先确认前序 XML 在 EUDAMED 上传成功并保存 response，再继续上传依赖文件。</p>
  <table>
    <thead><tr><th>Order</th><th>File</th><th>Service</th><th>Payload entity</th><th>Count</th><th>Basic UDI-DI</th><th>Depends on</th><th>Dependency note</th><th>Codes</th><th>Sender actor</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</body>
</html>
"""

    def validate(self, service_type: str, record_ids: list[int], *, include_udi_post: bool = False) -> dict:
        service_type = canonical_service_type(service_type)
        errors = []
        warnings = []
        if service_type not in {"DEVICE.POST","UDI_DI.POST","UDI_DI.PATCH","Basic_UDI.PATCH",
                                 "PACKAGE_UDI.PUT","MARKET_INFO.PUT","PRODUCT_DESIGNER.PUT"}:
            errors.append("不支持的服务 / Unsupported service")
        if not record_ids:
            errors.append("请至少选择一条记录。")

        selected_records = []
        if service_type in {"DEVICE.POST", "UDI_DI.POST", "UDI_DI.PATCH", "MARKET_INFO.PUT", "PACKAGE_UDI.PUT", "PRODUCT_DESIGNER.PUT"}:
            udis = self.repository.get_udis_by_ids(record_ids)
            selected_records = udis
            if len(udis) != len(record_ids):
                errors.append("部分 UDI-DI 记录不存在。")
            checked_basic_codes = set()
            checked_basic_enum_codes = set()
            for item in udis:
                payload = item["payload"]
                basic_payload = item.get("basic_payload") or {}
                if not basic_payload or not item.get("basic"):
                    errors.append(f"{item['udi_code']} 缺少父级 / Missing Basic")
                    continue
                if self.repository.review("conflict", item["basic_code"]):
                    errors.append(f"{item['basic_code']} 待核对冲突 / Resolve import conflict first")
                try:
                    profile = registration_profile(basic_payload)
                except ValueError as exc:
                    errors.append(f"UDI-DI {item['udi_code']} (row {item['row_number']}): {exc}")
                    continue
                uid = item["udi_code"]
                def add(issues):
                    errors.extend(f"{uid} · {issue}" for issue in issues)
                legacy = profile in rules.LEGACY
                patch = service_type == "UDI_DI.PATCH"
                correction = patch and self._is_true(payload.get("Correct First Market"))
                if legacy and service_type in {"UDI_DI.POST", "PACKAGE_UDI.PUT"}:
                    errors.append(f"{uid} Legacy 不适用 / Unsupported: {service_type} (089/095)")
                if service_type.endswith(".PUT"):
                    add(rules.collection_errors(item, service_type))
                if service_type == "MARKET_INFO.PUT" and self._is_true(payload.get("Correct First Market")):
                    errors.append(f"{uid} BR-DTX-UDI-105 请用 UDI_DI.PATCH 更正首投国")
                if patch:
                    add(rules.baseline_errors(self.repository, item, "udi"))
                if not payload.get("UDI-DI Code"):
                    errors.append(f"记录 #{item['id']} 缺少 UDI-DI Code。")
                if not payload.get("UDI-DI Issuing Entity"):
                    errors.append(f"UDI-DI {item['udi_code']} 缺少 UDI-DI Issuing Entity。")
                if service_type in {"DEVICE.POST", "UDI_DI.POST", "UDI_DI.PATCH"}:
                    add(rules.basic_errors(basic_payload, profile))
                    if service_type in {"UDI_DI.POST", "UDI_DI.PATCH"}:
                        errors.extend(self._registered_parent_errors(item))
                    add(rules.boolean_errors(payload))
                    if not basic_payload.get("Risk Class"):
                        errors.append(f"{uid} 缺少 Risk Class")
                    if legacy:
                        forbidden = rules.legacy_fields(item, self._normal_substance_type)
                        if forbidden:
                            if self.repository.review("exclude", uid) != rules.snapshot(item, "exclude"):
                                errors.append(f"{uid} BR-DTX-UDID-089 请纠正或在详情确认排除 / Review exclusions: {', '.join(forbidden)}")
                            else:
                                warnings.append(f"{uid} 089 已排除 / Excluded: {', '.join(forbidden)}")
                                if item["substance_rows"] is not None:
                                    item["substance_rows"] = [r for r in item["substance_rows"]
                                        if self._normal_substance_type(r.get("Substance Type")) not in rules.RESTRICTED]
                    add(rules.substance_errors(item, profile, self._normal_substance_type, warnings))
                    if payload.get("Device Status") not in DEVICE_STATUS_MAP or (
                            (legacy or patch) and payload.get("Device Status") == "Not intended for the EU market"):
                        errors.append(f"{uid} BR-UDID-073/458 无效设备状态 / Invalid Device Status")
                    if profile in {"MDR", "IVDR"} and self._is_true(payload.get("PI Software Identification")) and (
                            self._special_device_code(basic_payload.get("Special Device Type"), basic_payload) != profile + "_SOFTWARE"):
                        errors.append(f"{uid} BR-DTX-UDI-104 PI Software Identification requires {profile}_SOFTWARE")
                    for rows, key, other, comment in [(item["warning_rows"], "Warning Type", "CW999", "Comment"),
                                                       (item["storage_rows"], "Storage Condition Type", "SHC099", "Description")]:
                        add(msg for _, msg in rules.other_comment_errors(rows, key, other, comment))
                    if not payload.get("Parent Basic UDI-DI"):
                        errors.append(f"UDI-DI {item['udi_code']} 缺少 Parent Basic UDI-DI。")
                    if not payload.get("Device Status"):
                        errors.append(f"UDI-DI {item['udi_code']} 缺少 Device Status。")
                    raw_emdn = payload.get("Nomenclature Code") or basic_payload.get("EMDN Code")
                    if not raw_emdn or not str(raw_emdn).strip():
                        errors.append(f"UDI-DI {item['udi_code']} 缺少 Nomenclature Code / EMDN Code。")
                    else:
                        _, emdn_err = self._validate_emdn_codes(raw_emdn)
                        if emdn_err:
                            errors.append(f"UDI-DI {item['udi_code']} 的 Nomenclature/EMDN Code（{raw_emdn}）{emdn_err}")
                    if not payload.get("Reference Number"):
                        errors.append(f"UDI-DI {item['udi_code']} 缺少 Reference Number。")
                    status = payload.get("Device Status", "")
                    if status != "On the EU market":
                        if correction:
                            errors.append(f"{uid} BR-UDID-046 非在售状态不能同时更正首投国，请取消更正 / Clear Correct First Market for this status")
                        elif item["market_rows"]:
                            warnings.append(f"{uid} BR-UDID-046 本地保留市场信息，本次不发送 / Markets retained locally and omitted")
                    if correction:
                        registered = {self._country_code(c) for c in str(payload.get("Registered Market Countries") or "").split()}
                        actual = {self._country_code(r.get("Country Code")) for r in item["market_rows"]}
                        if not registered or actual != registered or profile == "PR":
                            errors.append(f"{uid} BR-DTX-UDI-103 请核对全部已登记国家 / Check Registered Market Countries")
                    if correction or (not patch and profile != "PR" and status == "On the EU market"):
                        if not item["market_rows"]:
                            errors.append(
                                f"UDI-DI {item['udi_code']} 为 On the EU market，缺少 Market Info。"
                            )
                        else:
                            self._validate_market_rows(errors, item)
                    errors.extend(message for _, message in additional_description_errors(payload, basic_payload))
                    if not patch and not legacy:
                        self._validate_package_rows(errors, item)
                    if patch:
                        warnings.append(f"{uid} PATCH 不更新包装、原始制造商及普通市场信息 / Use dedicated PUT services")
                    self._validate_number_of_reuses(errors, warnings, item)
                    self._validate_mdr_detail_rows(errors, warnings, item)
                    self._warn_blank_udi_booleans(warnings, item)
                    self._warn_quantity_of_device(warnings, item)
                    if profile == "PR":
                        self._validate_pr_udi_fields(errors, item)
                    self._warn_legacy_production_identifiers(warnings, item)
                    self._warn_legacy_eudamed_di_derivation(warnings, item)
                    self._validate_legacy_identifiers(errors, item)
                    self._warn_website_url_selection(warnings, item)
                    basic_code = str(item.get("basic_code") or payload.get("Parent Basic UDI-DI") or "").strip()
                    if basic_code and basic_code not in checked_basic_enum_codes:
                        checked_basic_enum_codes.add(basic_code)
                        basic = item["basic"]
                        if basic:
                            self._validate_basic_enum_fields(errors, basic["basic_code"], basic["payload"])
                            self._warn_blank_basic_booleans(warnings, basic["basic_code"], basic["payload"])
                if service_type in {"DEVICE.POST", "UDI_DI.POST", "PRODUCT_DESIGNER.PUT"}:
                    self._validate_product_designer(errors, item, required=service_type == "PRODUCT_DESIGNER.PUT")
                if service_type == "MARKET_INFO.PUT":
                    if profile == "PR":
                        errors.append(f"Basic {item['basic_code']}: MARKET_INFO.PUT 仅支持 Device。")
                    self._validate_market_rows(errors, item, require_rows=True)
                if service_type == "PACKAGE_UDI.PUT":
                    if not payload.get("Device Status"):
                        errors.append(f"UDI-DI {item['udi_code']} 缺少 Device Status，无法生成 Package UDI status。")
                    if not item.get("package_rows"):
                        errors.append(f"UDI-DI {item['udi_code']} 没有 Package Info，无法生成 PACKAGE_UDI.PUT。")
                    else:
                        self._validate_package_rows(errors, item)
                if service_type == "DEVICE.POST":
                    basic = item["basic"]
                    if not basic:
                        errors.append(f"UDI-DI {item['udi_code']} 找不到对应的 Basic UDI-DI。")
                    else:
                        basic_data = basic["payload"]
                        if basic["basic_code"] not in checked_basic_codes:
                            checked_basic_codes.add(basic["basic_code"])
                            if not basic_data.get("Manufacturer SRN"):
                                errors.append(f"Basic UDI-DI {basic['basic_code']} 缺少 Manufacturer SRN。")
                            self._validate_basic_actor_and_fields(errors, basic, profile)
                            if not basic_data.get("Risk Class"):
                                errors.append(f"Basic UDI-DI {basic['basic_code']} 缺少 Risk Class。")
                            self._certificate_warning_if_needed(warnings, basic)
                if service_type == "UDI_DI.PATCH":
                    _, ver_err = self._next_patch_version(item.get("version"))
                    if ver_err:
                        errors.append(f"UDI-DI {item['udi_code']} {ver_err}")
        else:
            basics = self.repository.get_basics_by_ids(record_ids)
            selected_records = basics
            if len(basics) != len(record_ids):
                errors.append("部分 Basic UDI-DI 记录不存在。")
            for item in basics:
                payload = item["payload"]
                if not payload.get("Basic UDI-DI Code"):
                    errors.append(f"记录 #{item['id']} 缺少 Basic UDI-DI Code。")
                if not payload.get("Manufacturer SRN"):
                    errors.append(f"Basic UDI-DI {item['basic_code']} 缺少 Manufacturer SRN。")
                try:
                    profile = registration_profile(payload)
                except ValueError as exc:
                    errors.append(f"row {item['row_number']}: {exc}")
                    continue
                self._validate_basic_actor_and_fields(errors, item, profile)
                if not payload.get("Risk Class"):
                    errors.append(f"Basic UDI-DI {item['basic_code']} 缺少 Risk Class。")
                self._validate_basic_enum_fields(errors, item["basic_code"], payload)
                if self.repository.review("conflict", item["basic_code"]):
                    errors.append(f"{item['basic_code']} 待核对导入冲突 / Resolve import conflict")
                errors.extend(f"{item['basic_code']} · {msg}" for msg in rules.basic_errors(payload, profile))
                errors.extend(f"{item['basic_code']} · {msg}" for msg in rules.baseline_errors(self.repository, item, "basic"))
                self._certificate_warning_if_needed(warnings, item)
                _, ver_err = self._next_patch_version(item.get("version"))
                if ver_err:
                    errors.append(f"Basic UDI-DI {item['basic_code']} {ver_err}")
        entity_type = "basic" if service_type == "Basic_UDI.PATCH" else "udi"
        selected_codes = [
            str((item.get("basic_code") if entity_type == "basic" else item.get("udi_code")) or "").strip()
            for item in selected_records
        ]
        result = {
            "service_type": service_type,
            "target_environment": TARGET_ENVIRONMENT,
            "schema_version": get_tool_xsd_version(),
            "schema_bundle_sha256": get_local_xsd_bundle_sha256(),
            "tool_version": TOOL_VERSION,
            "errors": errors,
            "warnings": warnings,
            "batches": [],
            "freshness_summary": self.repository.export_freshness_summary(entity_type, selected_codes),
        }
        sample_codes = [
            code for code, item in zip(selected_codes, selected_records)
            if item.get("is_sample") and code
        ]
        if sample_codes:
            warnings.append(
                "本次选择包含示例数据（"
                + ", ".join(sample_codes[:8])
                + ("..." if len(sample_codes) > 8 else "")
                + "）。示例数据仅供熟悉流程，请勿上传到 EUDAMED。"
            )
        self._append_consistency_warnings(warnings, service_type, selected_records)
        if not errors:
            result["batches"] = self.plan_export_batches(service_type, selected_records)
            if any(batch["service_type"] == "UDI_DI.POST" and any(
                    registration_profile(r["basic_payload"]) in rules.LEGACY for r in batch["records"])
                    for batch in result["batches"]):
                errors.append("BR-DTX-UDID-095 Legacy 不允许追加 / No Legacy UDI_DI.POST")
            if service_type == "DEVICE.POST" and include_udi_post:
                for batch in result["batches"]:
                    if batch["service_type"] == "UDI_DI.POST":
                        for item in batch["records"]:
                            errors.extend(self._registered_parent_errors(item))
            batch_codes = [code for batch in result["batches"] for code in batch["codes"]]
            if len(batch_codes) != len(record_ids) or len(set(batch_codes)) != len(batch_codes):
                result["errors"].append("导出分片计划与选中记录数量不一致，已阻止导出以避免漏传或重复。")
            if len(result["batches"]) > 1:
                result["warnings"].append(
                    f"按发送方、Basic 依赖关系及官方 XSD {get_tool_xsd_version()} 分组，单个 XML 同类 payload entity 最多 "
                    f"{BULK_UPLOAD_ENTITY_LIMIT} 条；本次将自动拆分为 {len(result['batches'])} 个 XML。"
                )
            if any(batch.get("depends_on") for batch in result["batches"]):
                result["requires_udi_post"] = True
                result["include_udi_post"] = include_udi_post
                if not include_udi_post:
                    errors.append("同一 Basic 选择了多个 UDI。请每个 Basic 只选一条，或明确勾选同时生成后续 UDI_DI.POST。 "
                                  "Select one UDI per Basic or explicitly include follow-up UDI_DI.POST files.")
                result["warnings"].append(
                    "本次包含跨 service 顺序导出：请先上传对应 DEVICE.POST 并确认 EUDAMED 成功，再上传依赖的 UDI_DI.POST。"
                )
        return result

    def _registered_parent_errors(self, item):
        uid = item["udi_code"]
        errors = []
        prior = self.repository.review("basic", item["basic_code"])
        if not prior and (item["basic"]["state"] == "registered" or
                          self.repository.review("registration_seen", item["basic_code"])):
            errors.append(f"{uid} 请先在 Basic 详情核实登记基线 / Verify registered Basic first (033)")
        if prior:
            current = rules.snapshot(dict(item["basic"], version=prior["version"]), "basic")
            for key, registered in prior["fields"].items():
                if registered != current["fields"].get(key):
                    errors.append(f"{uid} Basic {key} 与登记记录不同 / Registered Basic mismatch (033)")
        return errors

    def _certificate_warning_if_needed(self, warnings: list[str], basic: dict):
        payload = basic.get("payload") or {}
        cert_rows = basic.get("cert_rows") or []
        req_level = self._certificate_requirement_level(payload)
        if req_level == "none" and not cert_rows:
            return
        if not cert_rows:
            if req_level == "required":
                warnings.append(
                    f"Basic UDI-DI {basic.get('basic_code')} 属于 MDR Class III 或 Class IIb 植入且非 WET 器械（RULE-00187），"
                    "提交时须提供产品证书类型（Technical Documentation / Type Examination）与 Notified Body ID（证书号与修订号可选）；"
                    "当前未填写 Device Certificates，请在模板 Device Certificates sheet 补充。"
                )
            else:
                warnings.append(
                    f"Basic UDI-DI {basic.get('basic_code')} 可能触发 EUDAMED NB / certificate validation（如受 Type Examination Certificate 等产品证书覆盖），"
                    "但未填写 Device Certificates。请确认是否适用产品证书信息；如适用，"
                    "请在模板 Device Certificates sheet 填写 Certificate Type、Notified Body ID 等字段。"
                )
            return
        invalid_nb_codes = sorted({
            str(row.get("Notified Body ID") or "").strip()
            for row in cert_rows
            if row.get("Notified Body ID") and not self._valid_nb_actor_code(row.get("Notified Body ID"))
        })
        if invalid_nb_codes:
            warnings.append(
                f"Basic UDI-DI {basic.get('basic_code')} 的 Device Certificates 中 Notified Body ID / NANDO ID "
                f"格式可能无效：{', '.join(invalid_nb_codes)}。应填写 4 位数字，例如 0483；否则官方 XSD 可能拒绝 XML。"
            )
        # 方案 A：只检查【跨法规】证书（法规内部的 class→证书类型匹配规则模糊、易误报，交给用户判断）。
        # 例如 MDR 器械挂了 MDD/AIMDD/IVDD/IVDR 体系的证书类型 → 几乎肯定填错了法规。
        legislation = str(payload.get("Applicable Legislation") or "").strip().upper()
        if legislation not in self._CERT_LEGISLATIONS:
            return
        actual = sorted({self._certificate_type(row) for row in cert_rows if self._certificate_type(row)})
        mismatched = sorted({
            cert_type for cert_type in actual
            if self._certificate_legislation(cert_type) in self._CERT_LEGISLATIONS
            and self._certificate_legislation(cert_type) != legislation
        })
        if mismatched:
            warnings.append(
                f"Basic UDI-DI {basic.get('basic_code')} 的 Applicable Legislation 为 {legislation}，"
                f"但 Device Certificates 中存在其他法规体系的 Certificate Type：{', '.join(mismatched)}。"
                "请核对证书是否填错了法规。"
            )

    def _append_consistency_warnings(self, warnings: list[str], service_type: str, selected_records: list[dict]):
        if not selected_records:
            return
        if service_type == "Basic_UDI.PATCH":
            only_codes = {"basic": [item.get("basic_code", "") for item in selected_records], "udi": []}
        else:
            only_codes = {
                "basic": [item.get("basic_code", "") for item in selected_records],
                "udi": [item.get("udi_code", "") for item in selected_records],
            }
        for finding in self.repository.consistency_findings(only_codes=only_codes):
            prefix = "提示" if finding.get("severity") == "info" else "警告"
            warnings.append(f"{prefix} · {finding.get('message', '')}")

    # 证书类型枚举的前缀法规家族（来自官方 CertificateTypeEnum），用于跨法规检测。
    _CERT_LEGISLATIONS = frozenset({"MDR", "IVDR", "MDD", "AIMDD", "IVDD"})

    def _certificate_type(self, row: dict) -> str:
        value = str(row.get("Certificate Type") or "").strip()
        return value.split(" - ", 1)[0].strip() if " - " in value else value

    def _certificate_legislation(self, cert_type: str) -> str:
        """从 Certificate Type 枚举值（如 MDR_TYPE_EXAMINATION）取法规家族前缀（MDR）。"""
        value = str(cert_type or "").strip().upper()
        return value.split("_", 1)[0] if value else ""

    def _valid_nb_actor_code(self, value) -> bool:
        return bool(re.fullmatch(r"\d{4}", str(value or "").strip()))

    def _certificate_requirement_level(self, payload: dict) -> str:
        """Return 'required', 'conditional', or 'none' per RULE-00187."""
        legislation = str(payload.get("Applicable Legislation") or "").strip().upper()
        risk = str(payload.get("Risk Class") or "").strip()
        if legislation in {"MDD", "AIMDD", "IVDD"}:
            return "conditional"
        if legislation == "MDR":
            if risk == "Class III":
                return "required"
            if risk == "Class IIb":
                implantable = self._is_true(payload.get("Implantable"))
                is_wet = self._is_true(payload.get("Is Suture/Staple/Filling/Brace (IIb Implant)"))
                if implantable and not is_wet:
                    return "required"
                return "conditional"
        if legislation == "IVDR":
            if risk in {"Class C", "Class D"}:
                return "conditional"
            if risk == "Class B":
                if self._is_true(payload.get("Self-Testing (IVDR)")) or self._is_true(payload.get("Near Patient Testing (IVDR)")):
                    return "conditional"
        return "none"

    def _may_require_certificate_info(self, payload: dict) -> bool:
        return self._certificate_requirement_level(payload) != "none"

    def _validate_number_of_reuses(self, errors: list[str], warnings: list[str], item: dict):
        payload = item.get("payload") or {}
        raw = payload.get("Max Number of Reuses")
        if self._is_true(payload.get("Single Use Device")):
            if self._has_value(raw):
                normalized = self._normalised_number_of_reuses(raw)
                if normalized != "0":
                    warnings.append(
                        f"UDI-DI {item.get('udi_code')} 是一次性使用器械，Max Number of Reuses 将按官方 XML 输出 0；"
                        "请在模板中留空或填 0，避免误解。"
                    )
            return
        if not self._has_value(raw):
            return
        normalized = self._normalised_number_of_reuses(raw)
        if normalized is None:
            errors.append(
                f"UDI-DI {item.get('udi_code')} 的 Max Number of Reuses 必须填写整数："
                "一次性使用填 0；可重复使用但未声明最大次数请留空或填 -1；有明确上限时填正整数。"
            )
            return
        if int(normalized) < -1:
            errors.append(
                f"UDI-DI {item.get('udi_code')} 的 Max Number of Reuses 不能小于 -1。"
            )
        elif int(normalized) > 999999:
            errors.append(
                f"UDI-DI {item.get('udi_code')} 的 Max Number of Reuses 不能大于 999999（官方 XSD {get_tool_xsd_version()} / RULE-00160 上限）。"
            )

    def _legislation_group(self, legislation) -> str:
        leg = str(legislation or "").strip().upper()
        if leg in {"MDR", "MDD", "AIMDD"}:
            return "mdr_mdd"
        if leg in {"IVDR", "IVDD"}:
            return "ivdr_ivdd"
        return ""

    def _is_blank_bool(self, value) -> bool:
        return value is None or str(value).strip() == ""

    def _warn_blank_basic_booleans(self, warnings: list[str], basic_code: str, basic_payload: dict):
        profile = registration_profile(basic_payload)
        if profile == "PR":
            return
        group = self._legislation_group(basic_payload.get("Applicable Legislation"))
        fields = list(MANDATORY_BASIC_BOOLEANS.get("common_device", []))
        if group:
            fields += MANDATORY_BASIC_BOOLEANS.get(group, [])
        blank = [f for f in fields if self._is_blank_bool(basic_payload.get(f))]
        if blank:
            warnings.append(
                f"Basic UDI-DI {basic_code} 的必填布尔字段留空，导出将按 false 处理，"
                f"请确认是否确为 FALSE：{', '.join(blank)}"
            )

    def _warn_blank_udi_booleans(self, warnings: list[str], item: dict):
        payload = item.get("payload") or {}
        basic_payload = item.get("basic_payload") or {}
        profile = registration_profile(basic_payload or payload)
        group = self._legislation_group(basic_payload.get("Applicable Legislation") or payload.get("Applicable Legislation"))
        fields = list(MANDATORY_UDI_BOOLEANS.get("all", []))
        if group:
            fields += MANDATORY_UDI_BOOLEANS.get(group, [])
        if profile == "PR":
            fields = ["Device Labelled as Sterile", "Needs Sterilisation Before Use", "Trade Name Applicable"]
        if profile == "IVDR":
            fields += MANDATORY_UDI_BOOLEANS.get("ivdr", [])
        blank = [f for f in fields if self._is_blank_bool(payload.get(f))]
        if blank:
            warnings.append(
                f"UDI-DI {item.get('udi_code')} 的必填布尔字段留空，导出将按 false 处理，"
                f"请确认是否确为 FALSE：{', '.join(blank)}"
            )

    def _warn_quantity_of_device(self, warnings: list[str], item: dict):
        payload = item.get("payload") or {}
        profile = registration_profile(item.get("basic_payload") or payload)
        value = payload.get("Quantity of Device")
        if profile in {"MDR", "IVDR"} and not self._has_value(value):
            warnings.append(
                f"UDI-DI {item.get('udi_code')} 是 Regulation Device，Quantity of Device 为空；"
                "EUDAMED 可能要求填写销售单元中的设备数量。"
            )
        if profile in {"MDEU", "IVDEU"} and self._has_value(value):
            warnings.append(
                f"UDI-DI {item.get('udi_code')} 是 Legacy Device，Quantity of Device 不会输出到 XML。"
            )

    def _validate_pr_udi_fields(self, errors: list[str], item: dict):
        payload = item["payload"]
        fields = ("Quantity of Device", "Single Use Device", "Max Number of Reuses", "Containing Latex",
                  "Reprocessed Single Use Device", "New Device (IVDR)", "Direct Marking",
                  "DM DI Same as UDI-DI", "DM DI Code", "DM Issuing Entity",
                  "Unit of Use DI Code", "Unit of Use Issuing Entity")
        unsupported = [field for field in fields if self._has_value(payload.get(field))]
        for key, label in (("market_rows", "Market Info"), ("clinical_size_rows", "Clinical Sizes"),
                           ("annex_xvi_rows", "Annex XVI Purposes")):
            if item.get(key):
                unsupported.append(label)
        if unsupported:
            errors.append(f"UDI-DI {item['udi_code']}: PRUDIDIDataType 不支持 {', '.join(unsupported)}。"
                          "请核对注册类别，仅在确认字段不适用后清空。")

    def _warn_legacy_production_identifiers(self, warnings: list[str], item: dict):
        payload = item.get("payload") or {}
        profile = registration_profile(item.get("basic_payload") or payload)
        if profile not in {"MDEU", "IVDEU"}:
            return
        selected = [field for field in PRODUCTION_IDENTIFIER_MAP if self._is_true(payload.get(field))]
        if selected:
            warnings.append(
                f"UDI-DI {item.get('udi_code')} 是 Legacy Device（MDD/AIMDD/IVDD）；"
                f"UDI-PI 类型字段 {', '.join(selected)} 不会输出到 XML。"
            )

    def _warn_legacy_eudamed_di_derivation(self, warnings: list[str], item: dict):
        payload = item.get("payload") or {}
        basic_payload = item.get("basic_payload") or {}
        profile = registration_profile(basic_payload or payload)
        if not self._is_legacy_profile(profile):
            return
        udi_code = str(payload.get("UDI-DI Code") or "").strip()
        raw_udi_issuing_entity = str(payload.get("UDI-DI Issuing Entity") or "").strip()
        udi_issuing_entity = self._issuing_entity(raw_udi_issuing_entity)
        if not udi_code or not raw_udi_issuing_entity or udi_issuing_entity == "EUDAMED":
            return
        expected_code = self._legacy_eudamed_di_from_udi(udi_code)
        supplied_code = str(
            basic_payload.get("Basic UDI-DI Code")
            or item.get("basic_code")
            or payload.get("Parent Basic UDI-DI")
            or ""
        ).strip()
        supplied_entity = self._issuing_entity(basic_payload.get("Issuing Entity"))
        if supplied_code == expected_code and supplied_entity == "EUDAMED":
            return
        warnings.append(
            f"Legacy Device UDI-DI {udi_code} 已有发码机构 {udi_issuing_entity}：XML 中 EUDAMED DI 将自动派生为 "
            f"{expected_code}，issuing entity 固定为 EUDAMED；模板中的 Basic UDI-DI Code / Issuing Entity "
            "仅用于本地关联，本次 XML 不会原样使用。"
        )

    def _validate_legacy_identifiers(self, errors: list[str], item: dict):
        payload = item.get("payload") or {}
        basic_payload = item.get("basic_payload") or {}
        if not self._is_legacy_profile(registration_profile(basic_payload or payload)):
            return
        try:
            resolve_legacy_identifiers(basic_payload, payload)
        except LegacyIdentifierError as exc:
            errors.append(f"Legacy Device {item.get('udi_code') or payload.get('UDI-DI Code')}: {exc}")

    def _warn_website_url_selection(self, warnings: list[str], item: dict):
        payload = item.get("payload") or {}
        public_url = str(payload.get("Public Website") or "").strip()
        additional_url = str(payload.get("Additional Information URL") or "").strip()
        legacy_eifu_url = str(payload.get("eIFU URL") or "").strip()
        if legacy_eifu_url:
            warnings.append(
                f"UDI-DI {item.get('udi_code')} 填写了旧字段 eIFU URL；0.9.6 模板曾明确该字段不输出到 XML，"
                "因此本工具不会自动把它写入 EUDAMED。若该链接确实要作为官方 URL for additional information 提交，"
                "请人工复制到当前模板的 UDI - Additional Information URL / eIFU webpage。"
            )
        if public_url and additional_url and public_url != additional_url:
            warnings.append(
                f"UDI-DI {item.get('udi_code')} 同时填写了 Public Website 和 URL for additional information；"
                "EUDAMED DTX 只有一个 URL for additional information（XML 元素 udidi:website），"
                "本工具将优先输出 Public Website。"
            )

    def _website_url(self, payload: dict) -> str:
        return (
            str(payload.get("Public Website") or "").strip()
            or str(payload.get("Additional Information URL") or "").strip()
        )

    def plan_export_batches(self, service_type: str, records: list[dict]) -> list[dict]:
        service_type = canonical_service_type(service_type)
        by_sender = {}
        for item in records:
            basic = item.get("basic_payload") or item.get("payload") or {}
            by_sender.setdefault(self._sender_code_from_basic(basic), []).append(item)
        batches = []
        for sender, group in sorted(by_sender.items()):
            planned = (self._plan_device_post_batches(group) if service_type == "DEVICE.POST"
                       else self._plan_simple_batches(service_type, group))
            offset = len(batches)
            for batch in planned:
                batch["sender"] = sender
                batch["sequence"] += offset
                if batch["depends_on"]:
                    batch["depends_on"] += offset
            batches.extend(planned)
        return batches

    def _plan_simple_batches(self, service_type: str, records: list[dict]) -> list[dict]:
        sorted_records = sorted(records, key=lambda item: int(item["id"]))
        batches = []
        for chunk in self._chunks(sorted_records, BULK_UPLOAD_ENTITY_LIMIT):
            batches.append(
                self._batch(
                    sequence=len(batches) + 1,
                    service_type=service_type,
                    payload_entity=self._payload_entity(service_type),
                    records=chunk,
                    dependency="无业务依赖，顺序仅用于核对。",
                    dependency_en="No business dependency; order is for tracking only.",
                )
            )
        return batches

    def _payload_entity(self, service_type: str) -> str:
        return {
            "Basic_UDI.PATCH": "device:BasicUDI",
            "MARKET_INFO.PUT": "mktinfo:DTXMarketInfo",
            "PACKAGE_UDI.PUT": "device:DTXPackageUDI",
            "PRODUCT_DESIGNER.PUT": "pd:DTXProductDesigner",
        }.get(service_type, "device:UDIDIData")

    def _plan_device_post_batches(self, records: list[dict]) -> list[dict]:
        grouped = {}
        for item in sorted(records, key=lambda row: (self._device_post_group_key(row), int(row["id"]))):
            grouped.setdefault(self._device_post_group_key(item), []).append(item)

        device_batches = []
        udi_post_batches = []
        device_groups = []
        for basic_code in sorted(grouped):
            rows = grouped[basic_code]
            # Regulation Device: 一个 Device = [1..1] BasicUDI + [1..1] UDIDIData，且同一个
            # Basic 在一次 DEVICE.POST 里只能创建一次；同一 Basic 的其余 UDI-DI 走 UDI_DI.POST。
            # Legacy Device with assigned UDI-DI: group key is the derived B-<UDI-DI>, so every
            # assigned UDI-DI creates its own Device/EUDAMED DI instead of sharing the template Basic code.
            first_chunk = rows[:1]
            device_groups.append((basic_code, first_chunk))
            for chunk in self._chunks(rows[1:], BULK_UPLOAD_ENTITY_LIMIT):
                udi_post_batches.append(
                    self._batch(
                        sequence=0,
                        service_type="UDI_DI.POST",
                        payload_entity="device:UDIDIData",
                        records=chunk,
                        basic_code=basic_code,
                        depends_on_basic=basic_code,
                        dependency=(
                            f"依赖 Basic UDI-DI / EUDAMED DI {basic_code} 的 DEVICE.POST 成功；"
                            "请保存官方 response 后再上传。"
                        ),
                        dependency_en=(
                            f"Depends on a successful DEVICE.POST for Basic UDI-DI / EUDAMED DI {basic_code}; "
                            "keep the official response before uploading this file."
                        ),
                    )
                )

        current_groups = []
        current_count = 0
        for basic_code, first_chunk in device_groups:
            if current_groups and current_count + len(first_chunk) > BULK_UPLOAD_ENTITY_LIMIT:
                device_batches.append(self._device_post_bin(current_groups))
                current_groups = []
                current_count = 0
            current_groups.append((basic_code, first_chunk))
            current_count += len(first_chunk)
        if current_groups:
            device_batches.append(self._device_post_bin(current_groups))

        batches = device_batches + udi_post_batches
        for index, batch in enumerate(batches, start=1):
            batch["sequence"] = index
            if batch.get("depends_on_basic"):
                for prior in batches:
                    if prior["service_type"] == "DEVICE.POST" and batch["depends_on_basic"] in prior.get("basic_codes", []):
                        batch["depends_on"] = prior["sequence"]
                        break
        return batches

    def _device_post_bin(self, groups: list[tuple[str, list[dict]]]) -> dict:
        records = [item for _, chunk in groups for item in chunk]
        basic_codes = [basic_code for basic_code, _ in groups]
        batch = self._batch(
            sequence=0,
            service_type="DEVICE.POST",
            payload_entity="device:Device",
            records=records,
            basic_code="",
            dependency="创建 Basic UDI-DI / EUDAMED DI + 对应 UDI-DI；多个标识已按 300 条上限合并装箱。",
            dependency_en="Create Basic UDI-DIs / EUDAMED DIs and first UDI-DIs; multiple identifiers are packed together up to the 300-entity limit.",
        )
        batch["basic_codes"] = basic_codes
        return batch

    def _batch(
        self,
        sequence: int,
        service_type: str,
        payload_entity: str,
        records: list[dict],
        dependency: str,
        dependency_en: str,
        basic_code: str = "",
        depends_on_basic: str = "",
    ) -> dict:
        return {
            "sequence": sequence,
            "service_type": service_type,
            "payload_entity": payload_entity,
            "record_count": len(records),
            "record_ids": [item["id"] for item in records],
            "codes": [item.get("udi_code") or item.get("basic_code") for item in records],
            "basic_codes": sorted({str(item.get("basic_code") or basic_code or "") for item in records if item.get("basic_code") or basic_code}),
            "basic_code": basic_code,
            "depends_on_basic": depends_on_basic,
            "depends_on": None,
            "dependency": dependency,
            "dependency_en": dependency_en,
            "records": records,
        }

    def _chunks(self, records: list[dict], size: int):
        for index in range(0, len(records), size):
            chunk = records[index:index + size]
            if chunk:
                yield chunk

    def _validate_package_rows(self, errors: list[str], item: dict):
        rows = item.get("package_rows") or []
        if not rows:
            return
        udi_code = item["payload"].get("UDI-DI Code")
        package_by_code = {}
        for row in rows:
            package_code = str(row.get("Package UDI-DI Code") or "").strip()
            if not package_code:
                errors.append(f"UDI-DI {udi_code} 的 Package Info 缺少 Package UDI-DI Code。")
                continue
            if package_code == udi_code:
                errors.append(f"{udi_code} 包装代码与根标识相同 / Duplicate root identifier")
            if package_code in package_by_code:
                errors.append(f"UDI-DI {udi_code} 的 Package UDI-DI Code {package_code} 重复。")
            package_by_code[package_code] = row
            if not row.get("Package Issuing Entity"):
                errors.append(f"Package UDI-DI {package_code} 缺少 Package Issuing Entity。")
            if not self._positive_integer(row.get("Quantity per Package")):
                errors.append(f"Package UDI-DI {package_code} 的 Quantity per Package 必须为正整数。")
            child_code = str(row.get("Contains DI Code") or "").strip() or udi_code
            if child_code == package_code:
                errors.append(f"Package UDI-DI {package_code} 不能包含自己。")

        valid_children = {udi_code} | set(package_by_code.keys())
        edges = {}
        for row in rows:
            package_code = str(row.get("Package UDI-DI Code") or "").strip()
            child_code = str(row.get("Contains DI Code") or "").strip() or udi_code
            if child_code not in valid_children:
                errors.append(f"Package UDI-DI {package_code} 的 child DI {child_code} 不存在于该 UDI-DI 包装结构。")
            if package_code and child_code in package_by_code and child_code != package_code:
                edges[package_code] = child_code
        reported_cycles = set()
        for package_code in list(edges):
            cycle = self._package_cycle(package_code, edges)
            if cycle:
                cycle_key = frozenset(cycle)
                if cycle_key in reported_cycles:
                    continue
                reported_cycles.add(cycle_key)
                errors.append(f"UDI-DI {udi_code} 的 Package Info 存在循环包含关系：{' -> '.join(cycle)}。")

    def _validate_market_rows(self, errors: list[str], item: dict, require_rows: bool = False):
        rows = item.get("market_rows") or []
        udi_code = item.get("udi_code") or item.get("payload", {}).get("UDI-DI Code", "")
        if require_rows and not rows:
            errors.append(f"UDI-DI {udi_code} 没有 Market Info，无法生成 MARKET_INFO.PUT。")
            return
        if not rows:
            return
        countries = [self._country_code(row.get("Country Code")) for row in rows]
        if any(c not in ENUM_SOURCES["country_code"] for c in countries):
            errors.append(f"{udi_code} 无效的市场国家 / Invalid market country")
        if not all(countries) or len(countries) != len(set(countries)):
            errors.append(f"{udi_code} BR-DTX-UDID-098 请核对缺失或重复的市场国家 / Missing or duplicate country")
        first_market_count = sum(
            1 for row in rows
            if self._is_true(row.get("Originally Placed on Market"))
        )
        if first_market_count != 1:
            errors.append(
                f"UDI-DI {udi_code} 的 Market Info 中 Originally Placed on Market 必须且只能有一条 TRUE。"
            )

    def _validate_mdr_detail_rows(self, errors: list[str], warnings: list[str], item: dict):
        profile = registration_profile(item.get("basic_payload") or item.get("payload") or {})
        clinical_rows = item.get("clinical_size_rows") or []
        annex_rows = item.get("annex_xvi_rows") or []
        udi_code = item.get("udi_code") or item.get("payload", {}).get("UDI-DI Code", "")

        if profile == "PR":
            return  # These rows are blocking errors in _validate_pr_udi_fields.
        if profile != "MDR":
            if clinical_rows:
                warnings.append(f"UDI-DI {udi_code} 填写了 Clinical Sizes，本工具暂未开放此路径 / Not supported by this tool for this profile.")
            if annex_rows:
                warnings.append(f"UDI-DI {udi_code} 填写了 Annex XVI Purposes，但该结构仅适用于 MDR UDI-DI；导出时会忽略。")
            return

        self._validate_clinical_size_rows(errors, item)
        self._validate_annex_xvi_rows(errors, item)

    def _validate_basic_enum_fields(self, errors: list[str], basic_code: str, payload: dict):
        special_device = self._special_device_code(payload.get("Special Device Type"), payload)
        raw_special_device = str(payload.get("Special Device Type") or "").strip()
        if is_retired_orthopedic(raw_special_device):
            errors.append(f"Basic UDI-DI {basic_code}: {RETIRED_ORTHOPEDIC_MESSAGE}")
        elif raw_special_device and not special_device:
            errors.append(
                f"Basic UDI-DI {basic_code} 的 Special Device Type 不是当前法规对应的官方枚举；普通器械请留空。"
            )

        ii_b_exception = payload.get("Is Suture/Staple/Filling/Brace (IIb Implant)")
        if ii_b_exception not in ("", None) and not self._valid_bool_token(ii_b_exception):
            errors.append(
                f"Basic UDI-DI {basic_code} 的 Is Suture/Staple/Filling/Brace (IIb Implant)（WET）必须为 TRUE/FALSE。"
            )
        else:
            legislation = str(payload.get("Applicable Legislation") or "").strip().upper()
            risk = str(payload.get("Risk Class") or "").strip()
            is_mdr_iib_implantable = (
                legislation == "MDR" and risk == "Class IIb" and self._is_true(payload.get("Implantable"))
            )
            if is_mdr_iib_implantable and not self._has_value(ii_b_exception):
                errors.append(
                    f"Basic UDI-DI {basic_code} 为 MDR Class IIb 植入器械，按 RULE-00182 必须明确填写 "
                    "Is Suture/Staple/Filling/Brace (IIb Implant)（Art. 52(4) MDR WET：TRUE 或 FALSE）。"
                )
            elif not is_mdr_iib_implantable and self._is_true(ii_b_exception):
                errors.append(
                    f"Basic UDI-DI {basic_code} 非 MDR Class IIb 植入器械，按 RULE-00182 不适用 WET / IIb_implantable_exceptions，请留空或填 FALSE。"
                )

    def _validate_clinical_size_rows(self, errors: list[str], item: dict):
        rows = item.get("clinical_size_rows") or []
        if not rows:
            return
        udi_code = item.get("udi_code") or item.get("payload", {}).get("UDI-DI Code", "")
        type_codes = {self._enum_code(value) for value in ENUM_SOURCES.get("clinical_size_type", [])}
        unit_codes = {self._enum_code(value) for value in ENUM_SOURCES.get("clinical_size_unit", [])}
        for row in rows:
            size_type = str(self._enum_code(row.get("Clinical Size Type")) or "").strip()
            unit = str(self._enum_code(row.get("Measure Unit")) or "").strip()
            precision = str(row.get("Precision") or "").strip()
            if not size_type:
                errors.append(f"UDI-DI {udi_code} 的 Clinical Sizes 缺少 Clinical Size Type。")
            elif size_type not in type_codes:
                errors.append(f"UDI-DI {udi_code} 的 Clinical Size Type {size_type} 不在官方枚举中。")
            if size_type == "CST999" and not row.get("Clinical Size Type Description"):
                errors.append(f"UDI-DI {udi_code} 的 Clinical Size Type 为 CST999 - OTHER 时必须填写 Clinical Size Type Description。")
            if precision not in {"Range", "Value", "Text"}:
                errors.append(f"UDI-DI {udi_code} 的 Clinical Sizes Precision 必须为 Range、Value 或 Text。")
                continue
            if precision == "Range":
                if not self._is_number(row.get("Minimum")):
                    errors.append(f"UDI-DI {udi_code} 的 Clinical Sizes Precision=Range 时 Minimum 必须填写数字。")
                if not self._is_number(row.get("Maximum")):
                    errors.append(f"UDI-DI {udi_code} 的 Clinical Sizes Precision=Range 时 Maximum 必须填写数字。")
                self._validate_clinical_size_unit(errors, udi_code, unit, unit_codes, row)
            elif precision == "Value":
                if not self._is_number(row.get("Value")):
                    errors.append(f"UDI-DI {udi_code} 的 Clinical Sizes Precision=Value 时 Value 必须填写数字。")
                self._validate_clinical_size_unit(errors, udi_code, unit, unit_codes, row)
            elif not row.get("Text Value"):
                errors.append(f"UDI-DI {udi_code} 的 Clinical Sizes Precision=Text 时 Text Value 必须填写。")

    def _validate_clinical_size_unit(self, errors: list[str], udi_code: str, unit: str, unit_codes: set[str], row: dict):
        if not unit:
            errors.append(f"UDI-DI {udi_code} 的 Clinical Sizes Precision=Range/Value 时必须填写 Measure Unit。")
        elif unit not in unit_codes:
            errors.append(f"UDI-DI {udi_code} 的 Clinical Sizes Measure Unit {unit} 不在官方枚举中。")
        if unit == "MU999" and not row.get("Measure Unit Description"):
            errors.append(f"UDI-DI {udi_code} 的 Measure Unit 为 MU999 - OTHER 时必须填写 Measure Unit Description。")

    def _validate_annex_xvi_rows(self, errors: list[str], item: dict):
        rows = item.get("annex_xvi_rows") or []
        if not rows:
            return
        udi_code = item.get("udi_code") or item.get("payload", {}).get("UDI-DI Code", "")
        annex_codes = {self._enum_code(value) for value in ENUM_SOURCES.get("annex_xvi_nmd", [])}
        for row in rows:
            value = str(self._enum_code(row.get("Non-Medical Device Type")) or "").strip()
            if not value:
                errors.append(f"UDI-DI {udi_code} 的 Annex XVI Purposes 缺少 Non-Medical Device Type。")
            elif value not in annex_codes:
                errors.append(f"UDI-DI {udi_code} 的 Annex XVI Non-Medical Device Type {value} 不在官方枚举中。")

    def _positive_integer(self, value) -> bool:
        try:
            return int(str(value).strip()) > 0
        except (TypeError, ValueError):
            return False

    def _is_number(self, value) -> bool:
        if value in (None, ""):
            return False
        try:
            float(str(value).strip())
            return True
        except (TypeError, ValueError):
            return False

    def _package_cycle(self, start: str, edges: dict[str, str]) -> list[str]:
        seen = []
        current = start
        while current in edges:
            if current in seen:
                return seen[seen.index(current):] + [current]
            seen.append(current)
            current = edges[current]
        return []

    def _validate_basic_actor_and_fields(self, errors: list[str], basic: dict, profile: str):
        payload = basic["payload"]
        code = basic["basic_code"]
        if profile != "PR":
            for index, row in enumerate(basic.get("cert_rows") or [], 1):
                if not rules.valid_certificate_expiry(row.get("Expiry Date")):
                    errors.append(f"Basic {code} · Device Certificates #{index} · Expiry Date "
                                  "必须为有效日期 / Enter a valid date (YYYY-MM-DD).")
            self._validate_authorised_representative(errors, code, payload)
            if payload.get("PR Medical Purpose Language"):
                errors.append(f"Basic {code}: PR Medical Purpose Language 仅适用于 PR/SPP。")
            return
        if not str(payload.get("Additional Description") or "").strip() or str(payload.get("PR Medical Purpose Language") or "").lower() not in ENUM_SOURCES["language"]:
            errors.append(f"Basic {code}: 请填写 PR 医疗目的 (Basic - Additional Description) 及 PR Medical Purpose Language。")
        fields = (MANDATORY_BASIC_BOOLEANS["common_device"] + MANDATORY_BASIC_BOOLEANS["mdr_mdd"]
                  + MANDATORY_BASIC_BOOLEANS["ivdr_ivdd"] + ["Authorised Representative SRN",
                  "Special Device Type", "Medicinal Product Device", "Presence of Medicinal Substance",
                  "Is Suture/Staple/Filling/Brace (IIb Implant)"])
        unsupported = [field for field in fields if self._has_value(payload.get(field))]
        if basic.get("cert_rows"):
            unsupported.append("Device Certificates")
        if unsupported:
            errors.append(f"Basic {code}: 本工具的 PRBasicUDIType 路径不输出 {', '.join(unsupported)}。"
                          "请核对类别和字段适用性，再编辑 Basic。")

    def _validate_authorised_representative(self, errors: list[str], basic_code: str, payload: dict):
        manufacturer_srn = str(payload.get("Manufacturer SRN") or "").strip()
        ar_srn = str(payload.get("Authorised Representative SRN") or "").strip()
        if manufacturer_srn and manufacturer_srn[:2].upper() not in EU_COUNTRY_CODES and not ar_srn:
            errors.append(
                f"Basic UDI-DI {basic_code} 的制造商 SRN 为 {manufacturer_srn}，"
                "属于非欧盟/EEA 制造商，缺少 Authorised Representative SRN（BR-UDID-018）。"
            )

    def _build_device_post(self, udis: list[dict]):
        payload_nodes = []
        sender_code = ""
        for item in udis:
            basic = item["basic"]
            if not basic:
                continue
            payload_nodes.append(self._build_device_node(basic, item))
            sender_code = sender_code or self._sender_code_from_basic(basic["payload"])
        return self._build_push_message(
            recipient_service_id="DEVICE",
            recipient_operation="POST",
            payload_nodes=payload_nodes,
            sender_code=sender_code,
            sender_service_id="DEVICE",
            sender_operation="POST",
        )

    def _build_udi_post(self, udis: list[dict]):
        payload_nodes = [self._build_udi_data_node(item, include_version=False) for item in udis]
        sender_code = self._sender_code_from_udi_rows(udis)
        return self._build_push_message(
            recipient_service_id="UDI_DI",
            recipient_operation="POST",
            payload_nodes=payload_nodes,
            sender_code=sender_code,
            sender_service_id="REPLY_SERVICE",
            sender_operation="GET",
        )

    def _build_basic_patch(self, basics: list[dict]):
        payload_nodes = [self._build_basic_patch_node(item) for item in basics]
        sender_code = self._sender_code_from_basic_rows(basics)
        return self._build_push_message(
            recipient_service_id="BASIC_UDI",
            recipient_operation="PATCH",
            payload_nodes=payload_nodes,
            sender_code=sender_code,
            sender_service_id="REPLY_SERVICE",
            sender_operation="GET",
        )

    def _build_udi_patch(self, udis: list[dict]):
        payload_nodes = [self._build_udi_data_node(item, include_version=True) for item in udis]
        sender_code = self._sender_code_from_udi_rows(udis)
        return self._build_push_message(
            recipient_service_id="UDI_DI",
            recipient_operation="PATCH",
            payload_nodes=payload_nodes,
            sender_code=sender_code,
            sender_service_id="REPLY_SERVICE",
            sender_operation="GET",
        )

    def _validate_product_designer(self, errors, item, required=False):
        data = item["payload"]
        values = {k: str(v or "").strip() for k, v in data.items() if k.startswith("Product Designer ")}
        srn = values.get("Product Designer SRN", "")
        name = values.get("Product Designer Organisation Name", "")
        details = any(v for k, v in values.items() if k not in {"Product Designer SRN", "Product Designer ID"})
        prefix = f"UDI-DI {item['udi_code']} Original manufacturer: "
        if values.get("Product Designer ID"):
            errors.append(prefix + "Product Designer ID 是旧版内部字段，不能上传；请使用 SRN 或组织名称。")
        if not (srn or name or details):
            if required:
                errors.append(prefix + "请填写 SRN 或组织名称；空白不会用于删除原始制造商。")
            return
        if registration_profile(item.get("basic_payload") or data) == "PR":
            errors.append(prefix + "独立 PR/SPP 暂不支持原始制造商上传。")
        if srn and srn == item["basic_payload"].get("Manufacturer SRN"):
            errors.append(prefix + "BR-UDID-724 制造商不能是其自身 / Same manufacturer")
        if name and (not all(values.get("Product Designer " + k) for k in ("Country", "Post Code", "City"))
                     or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", values.get("Product Designer Email", ""))):
            errors.append(prefix + "BR-UDID-725 请填写 / Required: Country, Post Code, City, Product Designer Email")
        if srn and details:
            errors.append(prefix + "SRN 与组织信息只能选择一种，不能同时填写。")
        if srn:
            if not re.fullmatch(r"[A-Z]{2}-MF-[0-9]{9}", srn):
                errors.append(prefix + f"Product Designer SRN（{srn}）格式无效，请填写制造商 Actor ID/SRN（例如 DE-MF-000000001）。")
            elif srn[:2] not in ENUM_SOURCES["designer_country"]:
                errors.append(
                    prefix
                    + f"Product Designer SRN（{srn}）的国家前缀 {srn[:2]} 不在当前官方 XSD 国家枚举（224 项）中，请核对并更正（工具保留原值不自动删改）。"
                )
        if details and not name:
            errors.append(prefix + "组织信息必须包含 Organisation Name。")
        address_fields = ("Country", "Post Code", "City", "Street", "Street Number")
        if any(values.get("Product Designer " + f) for f in address_fields):
            if not values.get("Product Designer Country") or not values.get("Product Designer Post Code"):
                errors.append(prefix + "填写地址时 Country 和 Post Code 必填。")
        country = values.get("Product Designer Country")
        if country and country not in ENUM_SOURCES["designer_country"]:
            errors.append(
                prefix
                + f"Product Designer Country 代码 {country} 不在当前官方 XSD 国家枚举（224 项）中，请核对并更正（工具保留原值不自动删改）。"
            )
        for field, limit in (("Organisation Name", 2000), ("City", 500), ("Street", 500), ("Post Code", 120), ("Street Number", 120)):
            if len(values.get("Product Designer " + field, "")) > limit:
                errors.append(prefix + f"{field} 超过 {limit} 字符。")

    def _append_product_designer(self, parent, data, prefix="udidi"):
        srn = str(data.get("Product Designer SRN") or "").strip()
        name = str(data.get("Product Designer Organisation Name") or "").strip()
        if not (srn or name):
            return
        actor = ET.SubElement(parent, qn(prefix, "productDesignerActor"))
        if prefix == "pda":
            self._text(actor, "e", "version", str(int(data["Original Manufacturer Current Version"]) + 1))
        if srn:
            self._text(actor, "udidi", "productDesignerActorCode", srn)
            return
        organisation = ET.SubElement(actor, qn("udidi", "productDesignerOrganisation"))
        if data.get("Product Designer Country"):
            address = ET.SubElement(organisation, qn("party", "geographicAddress"))
            for field, tag in (("City", "city"), ("Country", "country"), ("Post Code", "postCode"), ("Street", "street"), ("Street Number", "streetNum")):
                self._text(address, "address", tag, data.get("Product Designer " + field))
        contacts = ET.SubElement(organisation, qn("party", "contactsDetails"))
        contact = ET.SubElement(contacts, qn("address", "contactDetail"))
        self._text(contact, "address", "eMail", data["Product Designer Email"])
        self._text(contact, "address", "public", "true")
        text = ET.SubElement(organisation, qn("udidi", "organizationName"))
        self._text(text, "lsn", "language", "ANY")  # BR-UDID-718
        self._text(text, "lsn", "textValue", name)

    def _build_product_designer_put(self, udis):
        nodes = []
        for item in udis:
            node = ET.Element(qn("pd", "DTXProductDesigner"))
            data = item["payload"]
            self._append_identifier(node, "pda", "uDIDIIdentifier", data.get("UDI-DI Code"), data.get("UDI-DI Issuing Entity"))
            self._append_product_designer(node, data, prefix="pda")
            nodes.append(node)
        return self._build_push_message(
            recipient_service_id="PRODUCT_DESIGNER", recipient_operation="PUT",
            payload_nodes=nodes, sender_code=self._sender_code_from_udi_rows(udis),
            sender_service_id="REPLY_SERVICE", sender_operation="GET",
        )

    def _build_market_info_put(self, udis: list[dict]):
        payload_nodes = [self._build_market_info_node(item) for item in udis]
        sender_code = self._sender_code_from_udi_rows(udis)
        return self._build_push_message(
            recipient_service_id="MARKET_INFO",
            recipient_operation="PUT",
            payload_nodes=payload_nodes,
            sender_code=sender_code,
            sender_service_id="REPLY_SERVICE",
            sender_operation="GET",
        )

    def _build_package_udi_put(self, udis: list[dict]):
        payload_nodes = [self._build_package_udi_node(item) for item in udis]
        sender_code = self._sender_code_from_udi_rows(udis)
        return self._build_push_message(
            recipient_service_id="PACKAGE_UDI",
            recipient_operation="PUT",
            payload_nodes=payload_nodes,
            sender_code=sender_code,
            sender_service_id="REPLY_SERVICE",
            sender_operation="GET",
        )

    def _build_push_message(
        self,
        recipient_service_id: str,
        recipient_operation: str,
        payload_nodes: list[ET.Element],
        sender_code: str,
        sender_service_id: str,
        sender_operation: str,
    ):
        root = ET.Element(
            qn("m", "Push"),
            {
                "version": get_tool_xsd_version(),
                qn("xsi", "schemaLocation"): SCHEMA_LOCATION,
            },
        )
        ET.SubElement(root, qn("m", "conversationID")).text = str(uuid.uuid4())
        ET.SubElement(root, qn("m", "correlationID")).text = str(uuid.uuid4())
        ET.SubElement(root, qn("m", "creationDateTime")).text = utc_now()
        ET.SubElement(root, qn("m", "messageID")).text = str(uuid.uuid4())

        recipient = ET.SubElement(root, qn("m", "recipient"))
        self._append_endpoint(
            recipient,
            node_actor_code="EUDAMED",
            node_id=RECIPIENT_NODE_ID,
            service_id=recipient_service_id,
            service_operation=recipient_operation,
        )

        payload = ET.SubElement(root, qn("m", "payload"))
        for node in payload_nodes:
            payload.append(node)
        self._declare_xsi_type_namespaces(root)

        sender = ET.SubElement(root, qn("m", "sender"))
        self._append_endpoint(
            sender,
            node_actor_code=sender_code or "LOCAL_BULK_UPLOAD",
            node_id="",
            service_id=sender_service_id,
            service_operation=sender_operation,
        )
        return root

    def _declare_xsi_type_namespaces(self, root: ET.Element):
        type_prefixes = {
            str(value).split(":", 1)[0]
            for element in root.iter()
            for key, value in element.attrib.items()
            if key == qn("xsi", "type") and isinstance(value, str) and ":" in value
        }
        for prefix in type_prefixes:
            uri = NS.get(prefix)
            if uri and not self._namespace_used_in_tags(root, uri):
                root.set(f"xmlns:{prefix}", uri)

    def _namespace_used_in_tags(self, root: ET.Element, uri: str) -> bool:
        namespace = f"{{{uri}}}"
        return any(str(element.tag).startswith(namespace) for element in root.iter())

    def _append_endpoint(
        self,
        parent: ET.Element,
        node_actor_code: str,
        node_id: str,
        service_id: str,
        service_operation: str,
    ):
        node = ET.SubElement(parent, qn("m", "node"))
        ET.SubElement(node, qn("s", "nodeActorCode")).text = node_actor_code
        if node_id:
            ET.SubElement(node, qn("s", "nodeID")).text = node_id

        service = ET.SubElement(parent, qn("m", "service"))
        ET.SubElement(service, qn("s", "serviceID")).text = service_id
        ET.SubElement(service, qn("s", "serviceOperation")).text = service_operation

    def _build_device_node(self, basic: dict, item: dict):
        profile = registration_profile(basic["payload"])
        device = ET.Element(qn("device", "Device"))
        device.set(qn("xsi", "type"), f"device:{profile}DeviceType")
        if profile in {"MDEU", "IVDEU"}:
            device.append(self._build_device_udi_node(item, profile, include_version=False))
            device.append(
                self._build_device_basic_node(
                    basic["payload"],
                    basic["cmr_rows"],
                    basic.get("cert_rows", []),
                    include_version=False,
                    item=item,
                )
            )
            return device
        device.append(self._build_device_basic_node(basic["payload"], basic["cmr_rows"], basic.get("cert_rows", []), include_version=False))
        device.append(self._build_device_udi_node(item, profile, include_version=False))
        return device

    def _build_basic_patch_node(self, basic: dict):
        profile = registration_profile(basic["payload"])
        node = ET.Element(qn("device", "BasicUDI"))
        node.set(qn("xsi", "type"), self._basic_patch_type(profile))
        self._build_basic_body(node, basic["payload"], basic["cmr_rows"], basic.get("cert_rows", []), profile, include_version=True, version=basic["version"])
        return node

    def _build_udi_data_node(self, item: dict, include_version: bool):
        profile = registration_profile(item.get("basic_payload") or item["payload"])
        node = ET.Element(qn("device", "UDIDIData"))
        node.set(qn("xsi", "type"), self._udi_data_type(profile))
        self._build_udi_body(node, item, profile, include_version=include_version)
        return node

    def _build_market_info_node(self, item: dict):
        payload = item["payload"]
        node = ET.Element(qn("mktinfo", "DTXMarketInfo"))
        self._append_identifier(
            node,
            "marketinfo",
            "uDIDIIdentifier",
            payload.get("UDI-DI Code"),
            payload.get("UDI-DI Issuing Entity"),
        )
        self._append_market_information(node, item.get("market_rows") or [], container_prefix="marketinfo",
                                        version=int(payload["Market Current Version"]) + 1)
        profile = registration_profile(item["basic_payload"])
        self._text(node, "marketinfo", "deviceCriterion", "LEGACY" if profile in rules.LEGACY else "STANDARD")
        return node

    def _build_package_udi_node(self, item: dict):
        payload = item["payload"]
        node = ET.Element(qn("device", "DTXPackageUDI"))
        self._append_identifier(
            node,
            "udidi",
            "udiIdentifier",
            payload.get("UDI-DI Code"),
            payload.get("UDI-DI Issuing Entity"),
        )
        self._append_packages(node, item.get("package_rows") or [], payload, int(payload["Package Current Version"]) + 1)
        return node

    def _build_device_basic_node(
        self,
        data: dict,
        cmr_rows: list[dict],
        cert_rows: list[dict],
        include_version: bool,
        item: dict | None = None,
    ):
        profile = registration_profile(data)
        legacy_tags = {"MDEU": "MDEUDI", "IVDEU": "IVDEUDI"}
        tag = legacy_tags.get(profile) or ("PRBasicUDI" if profile == "PR" else f"{profile}BasicUDI")
        node = ET.Element(qn("device", tag))
        if profile in {"MDR", "IVDR"}:
            node.set(qn("xsi", "type"), f"device:{profile}BasicUDIType")
        self._build_basic_body(node, data, cmr_rows, cert_rows, profile, include_version=include_version, item=item)
        return node

    def _build_device_udi_node(self, item: dict, profile: str, include_version: bool):
        legacy_tags = {"MDEU": "MDEUData", "IVDEU": "IVDEUData"}
        tag = legacy_tags.get(profile) or ("PRUDIDIData" if profile == "PR" else f"{profile}UDIDIData")
        node = ET.Element(qn("device", tag))
        if profile in {"MDR", "IVDR"}:
            node.set(qn("xsi", "type"), f"device:{profile}UDIDIDataType")
        self._build_udi_body(node, item, profile, include_version=include_version)
        return node

    def _build_basic_body(
        self,
        parent: ET.Element,
        data: dict,
        cmr_rows: list[dict],
        cert_rows: list[dict],
        profile: str,
        include_version: bool,
        version: str = "",
        item: dict | None = None,
    ):
        if include_version:
            next_ver, ver_err = self._next_patch_version(version)
            if ver_err or not next_ver:
                raise ValueError(ver_err or "Invalid Basic UDI-DI version for PATCH.")
            ET.SubElement(parent, qn("e", "version")).text = next_ver

        self._text(parent, "basicudi", "riskClass", RISK_CLASS_MAP.get(data.get("Risk Class", ""), data.get("Risk Class", "")))
        self._append_basic_model(parent, data)
        basic_code, basic_issuing_entity = self._legacy_basic_identifier(data, profile, item=item)
        self._append_identifier(parent, "basicudi", "identifier", basic_code, basic_issuing_entity)

        if profile == "PR":
            self._append_language_texts(
                parent,
                "basicudi",
                "medicinalPurpose",
                [(data["PR Medical Purpose Language"], data["Additional Description"])],
            )
            self._text(parent, "basicudi", "PRActorCode", data.get("Manufacturer SRN"))
            self._text(parent, "basicudi", "type", DEVICE_TYPE_MAP[str(data["Device Type"]).strip()])
            return

        self._bool(parent, "basicudi", "animalTissuesCells", data.get("Presence of Animal Tissues"))
        self._text(parent, "basicudi", "ARActorCode", data.get("Authorised Representative SRN"))
        self._bool(parent, "basicudi", "humanTissuesCells", data.get("Presence of Human Tissues"))
        self._text(parent, "basicudi", "MFActorCode", data.get("Manufacturer SRN"))
        self._append_device_certificates(parent, cert_rows)

        if profile in {"IVDR", "IVDEU"}:
            self._text(parent, "basicudi", "specialDevice", self._special_device_code(data.get("Special Device Type"), data))
            self._bool(parent, "commondi", "companionDiagnostics", data.get("Companion Diagnostic (IVDR)"))
            self._bool(parent, "commondi", "instrument", data.get("Instrument (IVDR)"))
            self._bool(parent, "commondi", "kit", data.get("Is it a Kit") if self._has_value(data.get("Is it a Kit")) else data.get("Kit (IVDR)"))
            self._bool(parent, "commondi", "microbialSubstances", data.get("Microbial Origin (IVDR)"))
            self._bool(parent, "commondi", "nearPatientTesting", data.get("Near Patient Testing (IVDR)"))
            self._bool(parent, "commondi", "professionalTesting", data.get("Professional Testing (IVDR)"))
            self._bool(parent, "commondi", "reagent", data.get("Reagent"))
            self._bool(parent, "commondi", "selfTesting", data.get("Self-Testing (IVDR)"))
            return

        self._bool(parent, "basicudi", "humanProductCheck", data[rules.HUMAN])
        is_mdr_iib_implantable = (
            profile == "MDR"
            and str(data.get("Risk Class") or "").strip() == "Class IIb"
            and self._is_true(data.get("Implantable"))
        )
        if is_mdr_iib_implantable and self._has_value(data.get("Is Suture/Staple/Filling/Brace (IIb Implant)")):
            self._bool(parent, "basicudi", "IIb_implantable_exceptions", data.get("Is Suture/Staple/Filling/Brace (IIb Implant)"))
        self._bool(parent, "basicudi", "medicinalProductCheck", data.get("Medicinal Product Device"))
        self._text(parent, "basicudi", "specialDevice", self._special_device_code(data.get("Special Device Type"), data))
        self._text(parent, "basicudi", "type", DEVICE_TYPE_MAP[str(data["Device Type"]).strip()])
        self._bool(parent, "commondi", "active", data.get("Active Device"))
        self._bool(parent, "commondi", "administeringMedicine", data.get("Administer Medicine"))
        self._bool(parent, "commondi", "implantable", data.get("Implantable"))
        self._bool(parent, "commondi", "measuringFunction", data.get("Measuring Function"))
        self._bool(parent, "commondi", "reusable", data.get("Reusable Surgical Instrument"))
        if profile == "MDEU":
            self._text(parent, "eudi", "applicableLegislation", data.get("Applicable Legislation"))

    def _append_device_certificates(self, parent: ET.Element, rows: list[dict]):
        rows = [row for row in (rows or []) if row.get("Certificate Type") and row.get("Notified Body ID")]
        if not rows:
            return
        container = ET.SubElement(parent, qn("basicudi", "deviceCertificateLinks"))
        for row in rows:
            link = ET.SubElement(container, qn("links", "deviceCertificateLink"))
            self._text(link, "links", "certificateNumber", row.get("Certificate Number"))
            self._text(link, "links", "expiryDate", row.get("Expiry Date"))
            self._text(link, "links", "NBActorCode", row.get("Notified Body ID"))
            self._text(link, "links", "certificateRevisionNumber", row.get("Revision Number"))
            self._text(link, "links", "certificateType", self._enum_code(row.get("Certificate Type")))

    def _build_udi_body(self, parent: ET.Element, item: dict, profile: str, include_version: bool):
        data = item["payload"]
        basic_payload = item["basic_payload"]
        if include_version:
            next_ver, ver_err = self._next_patch_version(item.get("version"))
            if ver_err or not next_ver:
                raise ValueError(ver_err or "Invalid UDI-DI version for PATCH.")
            ET.SubElement(parent, qn("e", "version")).text = next_ver

        self._append_identifier(parent, "udidi", "identifier", data.get("UDI-DI Code"), data.get("UDI-DI Issuing Entity"))
        status = ET.SubElement(parent, qn("udidi", "status"))
        ET.SubElement(status, qn("commondi", "code")).text = DEVICE_STATUS_MAP.get(
            data.get("Device Status", ""), data.get("Device Status", "")
        )

        description_errors = additional_description_errors(data, basic_payload)
        if description_errors:
            raise ValueError("\n".join(message for _, message in description_errors))
        description = str(data.get("Additional Description") or "").strip()
        if description:
            self._append_language_texts(
                parent,
                "udidi",
                "additionalDescription",
                [(str(data["Description Language"]).strip(), description)],
            )

        basic_code, basic_issuing_entity = self._legacy_basic_identifier(
            basic_payload,
            profile,
            item=item,
            fallback_code=data.get("Parent Basic UDI-DI"),
        )
        self._append_identifier(parent, "udidi", "basicUDIIdentifier", basic_code, basic_issuing_entity)
        mdn_codes = data.get("Nomenclature Code") or basic_payload.get("EMDN Code")
        if mdn_codes not in (None, ""):
            normalized_emdn, emdn_err = self._validate_emdn_codes(mdn_codes)
            if emdn_err:
                raise ValueError(emdn_err)
            self._text(parent, "udidi", "MDNCodes", normalized_emdn)

        production_values = [code for field, code in PRODUCTION_IDENTIFIER_MAP.items() if self._is_true(data.get(field))]
        if production_values and profile not in {"MDEU", "IVDEU"}:
            self._text(parent, "udidi", "productionIdentifier", " ".join(production_values))

        self._text(parent, "udidi", "referenceNumber", data.get("Reference Number"))
        if data.get("Secondary UDI-DI Code"):
            self._append_identifier(
                parent,
                "udidi",
                "secondaryIdentifier",
                data.get("Secondary UDI-DI Code"),
                data.get("Secondary Issuing Entity"),
            )
        self._bool(parent, "udidi", "sterile", data.get("Device Labelled as Sterile"))
        self._bool(parent, "udidi", "sterilization", data.get("Needs Sterilisation Before Use"))

        trade_names = self._trade_name_values(item)
        if self._is_true(data.get("Trade Name Applicable")) and trade_names:
            self._append_language_texts(
                parent,
                "udidi",
                "tradeNames",
                trade_names,
            )

        self._text(parent, "udidi", "website", self._website_url(data))
        self._append_storage_conditions(parent, item["storage_rows"])
        if not include_version and profile not in rules.LEGACY:
            self._append_packages(parent, item["package_rows"], data)
        self._append_warnings(parent, item["warning_rows"])
        if profile == "PR":
            return
        self._text(parent, "udidi", "numberOfReuses", self._number_of_reuses(data))
        if data.get("Device Status") == "On the EU market" and (
                not include_version or self._is_true(data.get("Correct First Market"))):
            self._append_market_information(parent, item["market_rows"])
        if profile not in rules.LEGACY:
            self._append_device_marking(parent, data)
        if profile in {"MDR", "IVDR"} and self._has_value(data.get("Quantity of Device")):
            self._text(parent, "udidi", "baseQuantity", data.get("Quantity of Device"))

        if not include_version:
            self._append_product_designer(parent, data)

        if profile == "MDR":
            self._append_annex_xvi(parent, item.get("annex_xvi_rows") or [])
        if profile == "IVDR":
            self._bool(parent, "udidi", "newDevice", data.get("New Device (IVDR)"))
            return
        if profile == "IVDEU":
            return

        self._bool(parent, "udidi", "latex", data.get("Containing Latex"))
        self._bool(parent, "udidi", "reprocessed", data.get("Reprocessed Single Use Device"))
        self._append_substances(parent, [r for r in item.get("substance_rows") or []
            if profile == "MDR" or self._normal_substance_type(r.get("Substance Type")) in {rules.BLOOD, rules.DRUG}])
        if profile == "MDR":
            self._append_clinical_sizes(parent, item.get("clinical_size_rows") or [])

    def _append_basic_model(self, parent: ET.Element, data: dict):
        model = (data.get("Device Model") or "").strip()
        name = (data.get("Device Name/Model") or "").strip()
        if name:
            model_name = ET.SubElement(parent, qn("basicudi", "modelName"))
            if model and model != name:
                ET.SubElement(model_name, qn("commondi", "model")).text = model
            ET.SubElement(model_name, qn("commondi", "name")).text = name
            return
        ET.SubElement(parent, qn("basicudi", "model")).text = model or data.get("Basic UDI-DI Code") or ""

    def _append_identifier(self, parent: ET.Element, prefix: str, tag: str, code: str, issuing_entity: str):
        node = ET.SubElement(parent, qn(prefix, tag))
        ET.SubElement(node, qn("commondi", "DICode")).text = str(code or "")
        ET.SubElement(node, qn("commondi", "issuingEntityCode")).text = self._issuing_entity(issuing_entity)
        return node

    def _append_language_texts(self, parent: ET.Element, prefix: str, tag: str, values: list[tuple[str, str]]):
        filtered = [(lang, text) for lang, text in values if text]
        if not filtered:
            return None
        container = ET.SubElement(parent, qn(prefix, tag))
        for language, text in filtered:
            name = ET.SubElement(container, qn("lsn", "name"))
            ET.SubElement(name, qn("lsn", "language")).text = (language or "EN").upper()
            ET.SubElement(name, qn("lsn", "textValue")).text = str(text)
        return container

    def _trade_name_values(self, item: dict) -> list[tuple[str, str]]:
        data = item["payload"]
        rows = item.get("trade_name_rows") or []
        values = []
        if data.get("Trade Name"):
            values.append((data.get("Trade Name Language") or "EN", data.get("Trade Name")))
        for row in rows:
            values.append((row.get("Language") or "EN", row.get("Trade Name")))

        seen = set()
        deduped = []
        for language, text in values:
            key = (str(language or "").strip().upper(), str(text or "").strip())
            if not key[1] or key in seen:
                continue
            seen.add(key)
            deduped.append(key)
        return deduped

    def _enum_code(self, value):
        if isinstance(value, str) and " - " in value:
            return value.split(" - ", 1)[0].strip()
        return value

    def _normal_substance_type(self, value) -> str:
        code = str(self._enum_code(value) or "").strip()
        if not code:
            return ""
        if code in SUBSTANCE_TYPE_EXPORT_MAP:
            return code
        return SUBSTANCE_TYPE_ALIASES.get(code.upper().replace("-", " ").replace("/", " "))

    def _special_device_code(self, value, payload: dict) -> str:
        text = str(self._enum_code(value) or "").strip()
        if not text:
            return ""
        values = self._special_device_values_for_payload(payload)
        allowed_codes = {str(self._enum_code(item) or "").strip() for item in values}
        if text in allowed_codes:
            return text
        normalized_code = text.upper().replace(" ", "_").replace("-", "_")
        if normalized_code in allowed_codes:
            return normalized_code

        legacy_map = {
            "SOFTWARE": "SOFTWARE",
            "STANDARD SOFT CONTACT LENSES": "STANDARD_SOFT_CONTACT_LENSES",
            "RIGID GAS PERMEABLE": "RIGID_GAS_PERMEABLE",
            "MADE TO ORDER": "MADE_TO_ORDER",
            "SPECTACLES FRAMES": "SPECTACLES_FRAMES",
            "SPECTACLES LENSES": "SPECTACLES_LENSES",
            "READY MADE SPECTACLES": "READY_MADE_SPECTACLES",
        }
        suffix = legacy_map.get(text.upper().replace("_", " ").replace("-", " "))
        if suffix:
            preferred_code = f"{self._special_device_preferred_prefix(payload)}_{suffix}"
            if preferred_code in allowed_codes:
                return preferred_code

        label_matches = []
        for item in values:
            code, label = self._split_enum_label(item)
            if label and label.lower() == text.lower():
                label_matches.append(code)
        if len(label_matches) == 1:
            return label_matches[0]
        if label_matches:
            preferred = self._special_device_preferred_prefix(payload)
            for code in label_matches:
                if code.startswith(preferred):
                    return code

        return ""

    def _special_device_values_for_payload(self, payload: dict) -> list[str]:
        legislation = str(payload.get("Applicable Legislation") or "").strip().upper()
        if legislation in {"IVDR", "IVDD"}:
            return ENUM_SOURCES.get("special_device_ivdr", [])
        return ENUM_SOURCES.get("special_device_mdr", [])

    def _special_device_preferred_prefix(self, payload: dict) -> str:
        legislation = str(payload.get("Applicable Legislation") or "").strip().upper()
        if legislation in {"MDR", "MDD", "AIMDD", "IVDR", "IVDD"}:
            return legislation
        profile = registration_profile(payload)
        return {"MDEU": "MDD", "IVDEU": "IVDD"}.get(profile, profile)

    def _split_enum_label(self, value: str) -> tuple[str, str]:
        text = str(value or "")
        if " - " in text:
            return tuple(text.split(" - ", 1))  # type: ignore[return-value]
        return text, ""

    def _valid_bool_token(self, value) -> bool:
        if isinstance(value, bool):
            return True
        return str(value or "").strip().upper() in {"TRUE", "FALSE", "YES", "NO", "Y", "N", "1", "0"}

    def _comment_language(self, language, code: str, other_code: str) -> str:
        if code == other_code:
            return (language or "").upper()
        return ""

    def _append_market_information(self, parent: ET.Element, market_rows: list[dict], container_prefix: str = "udidi", version=None):
        if not market_rows:
            return
        node = ET.SubElement(parent, qn(container_prefix, "marketInfos"))
        if version is not None:
            self._text(node, "e", "version", str(version))
        for row in market_rows:
            item = ET.SubElement(node, qn("marketinfo", "marketInfo"))
            self._text(item, "marketinfo", "country", self._country_code(row.get("Country Code")))
            self._text(item, "marketinfo", "endDate", row.get("End Date"))
            self._bool(item, "marketinfo", "originalPlacedOnTheMarket", row.get("Originally Placed on Market"))
            self._text(item, "marketinfo", "startDate", row.get("Start Date"))

    def _country_code(self, value) -> str:
        return rules.market_country(value)

    def _append_warnings(self, parent: ET.Element, rows: list[dict]):
        if not rows:
            return
        container = ET.SubElement(parent, qn("udidi", "criticalWarnings"))
        for row in rows:
            node = ET.SubElement(container, qn("commondi", "warning"))
            if row.get("Comment"):
                comments = ET.SubElement(node, qn("commondi", "comments"))
                name = ET.SubElement(comments, qn("lsn", "name"))
                self._text(name, "lsn", "language", self._comment_language(
                    row.get("Language"), self._enum_code(row.get("Warning Type")), "CW999"
                ))
                ET.SubElement(name, qn("lsn", "textValue")).text = str(row.get("Comment"))
            self._text(node, "commondi", "warningValue", self._enum_code(row.get("Warning Type")))

    def _append_storage_conditions(self, parent: ET.Element, rows: list[dict]):
        if not rows:
            return
        container = ET.SubElement(parent, qn("udidi", "storageHandlingConditions"))
        for row in rows:
            node = ET.SubElement(container, qn("commondi", "condition"))
            if row.get("Description"):
                comments = ET.SubElement(node, qn("commondi", "comments"))
                name = ET.SubElement(comments, qn("lsn", "name"))
                self._text(name, "lsn", "language", self._comment_language(
                    row.get("Language"), self._enum_code(row.get("Storage Condition Type")), "SHC099"
                ))
                ET.SubElement(name, qn("lsn", "textValue")).text = str(row.get("Description"))
            self._text(node, "commondi", "storageHandlingConditionValue", self._enum_code(row.get("Storage Condition Type")))

    def _append_annex_xvi(self, parent: ET.Element, rows: list[dict]):
        values = [self._enum_code(row.get("Non-Medical Device Type")) for row in (rows or [])]
        values = [str(value).strip() for value in values if str(value or "").strip()]
        if not values:
            return
        container = ET.SubElement(parent, qn("udidi", "annexXVINonMedicalDeviceTypes"))
        for value in dict.fromkeys(values):
            self._text(container, "udidi", "nmdType", value)

    def _append_clinical_sizes(self, parent: ET.Element, rows: list[dict]):
        rows = rows or []
        if not rows:
            return
        container = ET.SubElement(parent, qn("udidi", "clinicalSizes"))
        for row in rows:
            precision = str(row.get("Precision") or "").strip()
            type_name = {
                "Range": "commondi:RangeClinicalSizeType",
                "Value": "commondi:ValueClinicalSizeType",
                "Text": "commondi:TextClinicalSizeType",
            }.get(precision)
            if not type_name:
                continue
            size = ET.SubElement(container, qn("commondi", "clinicalSize"))
            size.set(qn("xsi", "type"), type_name)
            self._text(size, "commondi", "clinicalSizeType", self._enum_code(row.get("Clinical Size Type")))
            if row.get("Clinical Size Type Description"):
                self._append_language_texts(
                    size,
                    "commondi",
                    "clinicalSizeDescription",
                    [(row.get("Description Language") or "EN", row.get("Clinical Size Type Description"))],
                )
            if precision == "Range":
                self._text(size, "commondi", "maximum", row.get("Maximum"))
                self._text(size, "commondi", "minimum", row.get("Minimum"))
                self._text(size, "commondi", "valueUnit", self._enum_code(row.get("Measure Unit")))
                self._append_measure_unit_description(size, row)
            elif precision == "Value":
                self._text(size, "commondi", "value", row.get("Value"))
                self._text(size, "commondi", "valueUnit", self._enum_code(row.get("Measure Unit")))
                self._append_measure_unit_description(size, row)
            elif precision == "Text":
                self._text(size, "commondi", "text", row.get("Text Value"))
        if len(container) == 0:
            parent.remove(container)

    def _append_measure_unit_description(self, parent: ET.Element, row: dict):
        if not row.get("Measure Unit Description"):
            return
        self._append_language_texts(
            parent,
            "commondi",
            "measureUnitDescription",
            [(row.get("Measure Unit Description Language") or "EN", row.get("Measure Unit Description"))],
        )

    def _append_packages(self, parent: ET.Element, package_rows: list[dict], payload: dict, version=None):
        if not package_rows:
            return
        package_by_code = {
            str(row.get("Package UDI-DI Code") or "").strip(): row
            for row in package_rows
            if str(row.get("Package UDI-DI Code") or "").strip()
        }
        container = ET.SubElement(parent, qn("udidi", "packages"))
        if version is not None:
            self._text(container, "e", "version", str(version))

        def depth(row):
            visited = set()
            while str(row.get("Contains DI Code") or "").strip() in package_by_code:
                child = str(row["Contains DI Code"]).strip()
                if child in visited:
                    raise ValueError("Package cycle")
                visited.add(child)
                row = package_by_code[child]
            return len(visited)

        for row in sorted(package_rows, key=depth, reverse=True):
            if not row.get("Package UDI-DI Code") or not row.get("Quantity per Package"):
                continue
            child_code = str(row.get("Contains DI Code") or "").strip() or payload.get("UDI-DI Code")
            child_issuing = row.get("Contains DI Issuing Entity") or self._package_child_issuing(
                child_code,
                package_by_code,
                payload,
            )
            node = ET.SubElement(container, qn("udidi", "package"))
            self._append_identifier(
                node,
                "udidi",
                "identifier",
                row.get("Package UDI-DI Code"),
                row.get("Package Issuing Entity"),
            )
            status = ET.SubElement(node, qn("udidi", "status"))
            ET.SubElement(status, qn("commondi", "code")).text = DEVICE_STATUS_MAP.get(
                payload.get("Device Status", ""), payload.get("Device Status", "")
            )
            self._append_identifier(
                node,
                "udidi",
                "child",
                child_code,
                child_issuing,
            )
            self._text(node, "udidi", "numberOfItems", row.get("Quantity per Package"))
        if len(container) == 0:
            parent.remove(container)

    def _package_child_issuing(self, child_code: str, package_by_code: dict[str, dict], payload: dict):
        if child_code in package_by_code:
            return package_by_code[child_code].get("Package Issuing Entity")
        return payload.get("UDI-DI Issuing Entity")

    def _append_substances(self, parent: ET.Element, rows: list[dict]):
        if not rows:
            return
        container = ET.SubElement(parent, qn("udidi", "substances"))
        for group in rules.group_substances(rows):
            row = group[0]
            normal_type = self._normal_substance_type(row.get("Substance Type"))
            if not normal_type:
                continue
            substance = ET.SubElement(container, qn("udidi", "substance"))
            substance.set(qn("xsi", "type"), self._substance_type(normal_type))
            if row.get("Substance Name"):
                names = ET.SubElement(substance, qn("udidi", "names"))
                for translation in group:
                    name = ET.SubElement(names, qn("lsn", "name"))
                    if not (row.get("CAS Code") or row.get("EC Code")):
                        self._text(name, "lsn", "language", translation["Language"].strip().upper())
                    self._text(name, "lsn", "textValue", translation["Substance Name"])
            if normal_type in {"CMR 1A", "CMR 1B", "Endocrine Disrupting"}:
                self._text(substance, "udidi", "CASCode", row.get("CAS Code"))
                self._text(substance, "udidi", "ECCode", row.get("EC Code"))
            if normal_type != "Endocrine Disrupting":
                self._text(substance, "udidi", "type", self._substance_value(normal_type))
        if len(container) == 0:
            parent.remove(container)

    def _append_device_marking(self, parent: ET.Element, data: dict):
        has_direct = self._is_true(data.get("Direct Marking")) and (
            self._is_true(data.get("DM DI Same as UDI-DI")) or data.get("DM DI Code")
        )
        has_unit_of_use = bool(data.get("Unit of Use DI Code"))
        if not has_direct and not has_unit_of_use:
            return
        node = ET.SubElement(parent, qn("udidi", "deviceMarking"))
        if has_direct:
            direct = ET.SubElement(node, qn("udidi", "directMarkingDI"))
            ET.SubElement(direct, qn("commondi", "DICode")).text = (
                data.get("UDI-DI Code") if self._is_true(data.get("DM DI Same as UDI-DI")) else str(data.get("DM DI Code") or "")
            )
            ET.SubElement(direct, qn("commondi", "issuingEntityCode")).text = self._issuing_entity(
                data.get("UDI-DI Issuing Entity") if self._is_true(data.get("DM DI Same as UDI-DI")) else data.get("DM Issuing Entity")
            )
            return
        unit = ET.SubElement(node, qn("udidi", "unitOfUseIdentifier"))
        ET.SubElement(unit, qn("commondi", "DICode")).text = str(data.get("Unit of Use DI Code") or "")
        ET.SubElement(unit, qn("commondi", "issuingEntityCode")).text = self._issuing_entity(
            data.get("Unit of Use Issuing Entity")
        )

    def _is_legacy_profile(self, profile: str) -> bool:
        return profile in {"MDEU", "IVDEU"}

    def _legacy_eudamed_di_from_udi(self, udi_code) -> str:
        code = str(udi_code or "").strip()
        return f"B-{code}" if code else ""

    def _legacy_basic_identifier(
        self,
        data: dict,
        profile: str,
        item: dict | None = None,
        fallback_code=None,
    ) -> tuple[str, str]:
        payload = (item or {}).get("payload") or {}
        if self._is_legacy_profile(profile):
            final_di = str(payload.get("Legacy EUDAMED DI") or data.get("Legacy EUDAMED DI") or "").strip()
            if final_di:
                return final_di, "EUDAMED"
            try:
                resolution = resolve_legacy_identifiers(data, payload)
            except LegacyIdentifierError:
                resolution = None
            if resolution:
                return resolution.eudamed_di, "EUDAMED"
        udi_code = str(payload.get("UDI-DI Code") or "").strip()
        raw_udi_issuing_entity = str(payload.get("UDI-DI Issuing Entity") or "").strip()
        udi_issuing_entity = self._issuing_entity(raw_udi_issuing_entity)
        if (
            self._is_legacy_profile(profile)
            and udi_code
            and raw_udi_issuing_entity
            and udi_issuing_entity != "EUDAMED"
        ):
            return self._legacy_eudamed_di_from_udi(udi_code), "EUDAMED"
        code = fallback_code if fallback_code is not None else data.get("Basic UDI-DI Code")
        return str(code or "").strip(), self._issuing_entity(data.get("Issuing Entity"))

    def _device_post_group_key(self, item: dict) -> str:
        basic_payload = item.get("basic_payload") or item.get("payload") or {}
        profile = registration_profile(basic_payload)
        code, _ = self._legacy_basic_identifier(basic_payload, profile, item=item)
        return code or str(item.get("basic_code") or "")

    def _basic_patch_type(self, profile: str) -> str:
        if profile == "MDEU":
            return "eudi:MDEUDIType"
        if profile == "IVDEU":
            return "eudi:IVDEUDIType"
        if profile == "PR":
            return "basicudi:PRBasicUDIType"
        return f"device:{profile}BasicUDIType"

    def _udi_data_type(self, profile: str) -> str:
        if profile == "MDEU":
            return "eudididata:MDEUDataType"
        if profile == "IVDEU":
            return "eudididata:IVDEUDataType"
        if profile == "PR":
            return "udidi:PRUDIDIDataType"
        return f"udidi:{profile}UDIDIDataType"

    def _substance_type(self, substance_type: str) -> str:
        return SUBSTANCE_TYPE_EXPORT_MAP.get(substance_type or "", ("", ""))[0]

    def _substance_value(self, substance_type: str) -> str:
        return SUBSTANCE_TYPE_EXPORT_MAP.get(substance_type or "", ("", ""))[1]

    def _sender_code_from_basic(self, payload: dict) -> str:
        return (
            payload.get("Manufacturer SRN")
            or payload.get("Authorised Representative SRN")
            or "LOCAL_BULK_UPLOAD"
        )

    def _sender_code_from_basic_rows(self, basics: list[dict]) -> str:
        for item in basics:
            code = self._sender_code_from_basic(item["payload"])
            if code:
                return code
        return "LOCAL_BULK_UPLOAD"

    def _sender_code_from_udi_rows(self, udis: list[dict]) -> str:
        for item in udis:
            basic_payload = item.get("basic_payload") or {}
            code = self._sender_code_from_basic(basic_payload)
            if code:
                return code
        return "LOCAL_BULK_UPLOAD"

    def _issuing_entity(self, value) -> str:
        return ISSUING_ENTITY_MAP.get(str(value or "GS1").strip(), str(value or "GS1").strip() or "GS1")

    def _number_of_reuses(self, data: dict):
        if self._is_true(data.get("Single Use Device")):
            return "0"
        raw = data.get("Max Number of Reuses")
        if self._has_value(raw):
            normalized = self._normalised_number_of_reuses(raw)
            return normalized if normalized is not None else raw
        # Official XSD annotation for numberOfReuses:
        # -1 = maximum number of reuses not defined / not applicable
        #  0 = single-use device
        # >0 = limited maximum number of reuses
        return "-1"

    def _next_patch_version(self, value) -> tuple[str | None, str | None]:
        """Convert user-provided current EUDAMED version (>=1) into next PATCH submission version (current + 1)."""
        if value is None or isinstance(value, bool):
            return None, "缺少当前版本号（请填写 EUDAMED 当前正整数版本号，例如 1；导出 PATCH XML 时自动提交当前版本+1）。"
        if isinstance(value, float):
            if not value.is_integer():
                return None, f"当前版本号（{value}）必须为正整数（例如 1），不能包含小数。"
            text = str(int(value))
        else:
            text = str(value).strip()
        if not text:
            return None, "缺少当前版本号（请填写 EUDAMED 当前正整数版本号，例如 1；导出 PATCH XML 时自动提交当前版本+1）。"
        if not re.fullmatch(r"[+-]?\d+", text):
            return None, f"当前版本号（{text}）必须为正整数（例如 1），导出 PATCH XML 时自动提交当前版本+1。"
        current = int(text)
        if current <= 0:
            return None, f"当前版本号（{text}）必须为大于等于 1 的正整数（不使用 0 绕过平台版本一致性检查）。"
        return str(current + 1), None

    def _validate_emdn_codes(self, value) -> tuple[str, str | None]:
        text = "" if value is None else str(value).strip()
        if not text:
            return "", "缺少 Nomenclature Code / EMDN Code。"
        if re.search(r"[,;，；、]", text):
            return "", "包含逗号/分号/顿号等非法分隔符，多个 EMDN 码请使用空格分隔（工具保留原输入不自动替换）。"
        return " ".join(text.split()), None

    def _normalised_number_of_reuses(self, value):
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, float):
            if not value.is_integer():
                return None
            return str(int(value))
        text = str(value).strip()
        if not text:
            return None
        compact = text.upper().replace(" ", "")
        if text in {"-", "不适用", "未定义", "无"} or compact in {
            "N/A",
            "NA",
            "NOTAPPLICABLE",
            "NOTDEFINED",
            "UNDEFINED",
        }:
            return "-1"
        if not re.fullmatch(r"[+-]?\d+", text):
            return None
        return str(int(text))

    def _text(self, parent: ET.Element, prefix: str, tag: str, value):
        if value in (None, ""):
            return None
        node = ET.SubElement(parent, qn(prefix, tag))
        node.text = str(value)
        return node

    def _bool(self, parent: ET.Element, prefix: str, tag: str, value):
        node = ET.SubElement(parent, qn(prefix, tag))
        node.text = "true" if self._is_true(value) else "false"
        return node

    def _is_true(self, value) -> bool:
        return rules.truth(value)

    def _has_value(self, value) -> bool:
        return value not in (None, "")
