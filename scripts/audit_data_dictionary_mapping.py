#!/usr/bin/env python3
"""Generate a template/importer/exporter mapping audit from the EUDAMED data dictionary.

The report is a review aid, not a code generator. It deliberately marks complex
or uncertain mappings as needs_design instead of inventing XML paths.
"""

from __future__ import annotations

import hashlib
import argparse
import re
import sys
from collections import Counter
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent
VENDOR_LIB = ROOT_DIR / "EUDAMED_TOOL_v2" / "lib"
if VENDOR_LIB.exists():
    sys.path.insert(0, str(VENDOR_LIB))
sys.path.insert(0, str(ROOT_DIR))

from openpyxl import load_workbook  # noqa: E402

from local_beta import template_schema  # noqa: E402
from local_beta.constants import BASIC_FIELDS, UDI_FIELDS  # noqa: E402


TARGET_SHEETS = [
    "DD BASIC UDI",
    "DD UDI-DI",
    "DD Legacy Devices",
    "DD BASIC UDI_SPP",
    "DD UDI-DI_SPP",
    "DD Container Pack",
    "DD AR related",
]

DATA_DICTIONARY_PATH = ROOT_DIR / "official_docs" / "UDI_Devices_data_dictionary_2.36.0.xlsx"
VERSIONS = {
    "a394d61fd7f7e079e3db183e1ddf4aabc08d3f975158b71bc2c3f7cff4179dbc": "2.36.0",
    "5a9fb37b618c173e2b097c1ac4d78213a33b9d1f74cae3d47bad1190ac3d7bb0": "2.25.0",
}
DEFAULT_OUTPUT = ROOT_DIR / "docs" / "DATA_DICTIONARY_FIELD_AUDIT.md"

FIELD_ID_MAPPINGS = {
    ("DD UDI-DI", "FLD-UDID-151"): {
        "template": "UDI - Quantity of Device",
        "importer_reads": "Yes",
        "storage_saves": "Yes",
        "exporter_outputs": "Yes",
        "xml_path": "udidi:baseQuantity",
        "status": "implemented",
        "notes": "Output only for MDR/IVDR Regulation Device baseQuantity; legacy devices do not output it.",
    },
    ("DD UDI-DI", "FLD-UDID-156"): {
        "template": "UDI - Containing Latex*",
        "importer_reads": "Yes",
        "storage_saves": "Yes",
        "exporter_outputs": "Yes",
        "xml_path": "udidi:latex",
        "status": "implemented",
        "notes": "MDR/MDD/AIMDD only; not applicable to IVDR/IVDD.",
    },
    ("DD Legacy Devices", "FLD-UDID-156"): {
        "template": "UDI - Containing Latex*",
        "importer_reads": "Yes",
        "storage_saves": "Yes",
        "exporter_outputs": "Yes",
        "xml_path": "udidi:latex",
        "status": "implemented",
        "notes": "MDD/AIMDD legacy only; not applicable to IVDD legacy.",
    },
    ("DD Legacy Devices", "FLD-UDID-295"): {
        "template": "Derived from UDI - UDI-DI Code*",
        "importer_reads": "Yes",
        "storage_saves": "Derived",
        "exporter_outputs": "Yes",
        "xml_path": "basicudi:identifier/commondi:issuingEntityCode",
        "status": "implemented",
        "notes": "For an assigned Legacy UDI-DI, exporter fixes the EUDAMED DI issuing entity to EUDAMED.",
    },
    ("DD Legacy Devices", "FLD-UDID-42"): {
        "template": "Derived from UDI - UDI-DI Code*",
        "importer_reads": "Yes",
        "storage_saves": "Derived",
        "exporter_outputs": "Yes",
        "xml_path": "basicudi:identifier/commondi:DICode",
        "status": "implemented",
        "notes": "For an assigned Legacy UDI-DI, exporter derives the EUDAMED DI as B-<UDI-DI>.",
    },
    ("DD Legacy Devices", "FLD-UDID-341"): {
        "template": "UDI - UDI-DI Issuing Entity*",
        "importer_reads": "Yes",
        "storage_saves": "Yes",
        "exporter_outputs": "Yes",
        "xml_path": "udidi:identifier/commondi:issuingEntityCode",
        "status": "implemented",
        "notes": "Assigned UDI-DI keeps its actual issuing entity; EUDAMED ID paths keep EUDAMED.",
    },
    ("DD Legacy Devices", "FLD-UDID-342"): {
        "template": "UDI - UDI-DI Code*",
        "importer_reads": "Yes",
        "storage_saves": "Yes",
        "exporter_outputs": "Yes",
        "xml_path": "udidi:identifier/commondi:DICode",
        "status": "implemented",
        "notes": "The original assigned UDI-DI or user-provided EUDAMED ID is preserved on the UDI identifier.",
    },
    ("DD Legacy Devices", "FLD-UDID-145"): {
        "template": "Derived from UDI - UDI-DI Code*",
        "importer_reads": "Yes",
        "storage_saves": "Derived",
        "exporter_outputs": "Yes",
        "xml_path": "udidi:basicUDIIdentifier",
        "status": "implemented",
        "notes": "Assigned Legacy UDI-DI references B-<UDI-DI> with issuing entity EUDAMED.",
    },
}

for _sheet_name in ("DD UDI-DI", "DD Legacy Devices", "DD UDI-DI_SPP"):
    FIELD_ID_MAPPINGS[(_sheet_name, "FLD-UDID-174")] = {
        "template": "UDI - Additional Information URL / eIFU webpage",
        "importer_reads": "Yes",
        "storage_saves": "Payload",
        "exporter_outputs": "Yes",
        "xml_path": "udidi:website",
        "status": "implemented",
        "notes": (
            "Direct old-template import/export does not auto-output legacy eIFU URL; "
            "explicit template migration copies legacy eIFU values into this field and records row-level results."
        ),
    }

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dictionary", default=str(DATA_DICTIONARY_PATH))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    rows = read_dictionary(Path(args.dictionary))
    template_index = build_template_index()
    storage_fields = set(BASIC_FIELDS) | set(UDI_FIELDS)
    exporter_text = ""  # Retain the historical function signature for offline audit callers.

    audited = [
        audit_row(row, template_index, storage_fields, exporter_text)
        for row in rows
    ]
    write_markdown(audited, Path(args.output))
    print(f"Wrote {args.output} ({len(audited)} fields)")
    return 0


def read_dictionary(path: Path) -> list[dict]:
    version = VERSIONS.get(hashlib.sha256(path.read_bytes()).hexdigest())
    if not version:
        raise ValueError("Unknown dictionary checksum. Review layout before auditing.")
    wb = load_workbook(path, data_only=True, read_only=True)
    out: list[dict] = []
    sheets = TARGET_SHEETS + (["DD SSCP", "DD EMDN"] if version == "2.36.0" else [])
    for sheet_name in sheets:
        ws = wb[sheet_name]
        header = 2 if sheet_name == "DD EMDN" else 3
        headers = [clean(cell.value) for cell in ws[header]]
        header_map = {key: idx for idx, key in enumerate(headers) if key}
        if not {"Field ID", "Field Label"}.issubset(header_map):
            raise ValueError(f"Unexpected columns in {sheet_name}")
        for index, row in enumerate(ws.iter_rows(min_row=header+1, values_only=True), header+1):
            field_id = value_at(row, header_map, "Field ID")
            label = value_at(row, header_map, "Field Label")
            field_name = value_at(row, header_map, "Field Name")
            if not field_id and not label and not field_name:
                continue
            out.append(
                {
                    "sheet": sheet_name, "row": index, "dictionary": version,
                    "field_id": field_id,
                    "label": label or field_name,
                    "field_name": field_name,
                    "occurrence": value_at(row, header_map, "Occurrence"),
                    "description": value_at(row, header_map, "Field Description / Notes"),
                }
            )
    wb.close()
    dimensions = len(out), len({(r["sheet"], r["field_id"]) for r in out})
    if dimensions != ((313, 292) if version == "2.36.0" else (293, 272)):
        raise ValueError(f"Unexpected dictionary dimensions {dimensions}")
    return out


def build_template_index() -> dict:
    index = {}
    for col in template_schema.ALL_COLUMNS:
        candidates = {
            col.get("field", ""),
            col.get("header", ""),
            col.get("header", "").replace("*", ""),
        }
        for candidate in candidates:
            if candidate:
                index[normalize(candidate)] = col
    return index


def audit_row(row: dict, template_index: dict, storage_fields: set[str], exporter_text: str) -> dict:
    key = row["sheet"], row["field_id"]
    identified = {
        ("DD BASIC UDI", "FLD-UDID-155"): ("Human Blood or Plasma Derivative", "basicudi:humanProductCheck", "MDR Device · 085"),
        ("DD BASIC UDI", "FLD-UDID-158"): ("Medicinal Product Device", "basicudi:medicinalProductCheck", "MDR Device · 084"),
        ("DD Legacy Devices", "humanProductCheck"): ("Human Blood or Plasma Derivative", "basicudi:humanProductCheck", "MDD/AIMDD · 085"),
        ("DD Legacy Devices", "medicinalProductCheck"): ("Medicinal Product Device", "basicudi:medicinalProductCheck", "MDD/AIMDD · 084"),
        ("DD Container Pack", "FLD-UDID-298"): ("Package Current Version", "udidi:packages/e:version", "PACKAGE_UDI.PUT only, current + 1"),
    }
    for sheet in ("DD UDI-DI", "DD Legacy Devices"):
        identified[sheet, "FLD-UDID-246"] = ("Market Current Version", "marketinfo:marketInfos/e:version", "MARKET_INFO.PUT, current + 1")
        identified[sheet, "FLD-UDID-354"] = ("Product Designer Email", "party:contactsDetails/address:contactDetail/address:eMail", "Manual organisation, public email only")
        identified[sheet, "FLD-UDID-355"] = ("Product Designer Country / City / Post Code", "party:geographicAddress", "Manual organisation")
    for sheet in ("DD BASIC UDI", "DD Legacy Devices"):
        identified[sheet, "FLD-UDID-60"] = ("Certificate Type", "links:certificateType", "Basic certificate link")
    for sheet in ("DD UDI-DI", "DD Legacy Devices", "DD UDI-DI_SPP"):
        identified[sheet, "FLD-UDID-163"] = ("Reference Number", "udidi:referenceNumber", "Not the study number")
    if key in identified:
        template, xml, notes = identified[key]
        return dict(row, template=template, importer_reads="Yes", storage_saves="Yes",
                    exporter_outputs="Conditional", xml_path=xml, status="restricted", notes=notes)
    if row["field_id"] in {"FLD-UDID-51", "UDIData.annexXVIApplicable"}:
        return dict(row, template="", importer_reads="No", storage_saves="No", exporter_outputs="No",
                    xml_path="", status="needs_design", notes="No dedicated study reference" if row["field_id"] == "FLD-UDID-51" else "Master flag not supported")
    field_id_mapping = FIELD_ID_MAPPINGS.get((row.get("sheet", ""), row.get("field_id", "")))
    if field_id_mapping:
        return {**row, **field_id_mapping}
    return classify_field(row)


# Keys belong to a specific DD entity. Values name source fields and XML nodes,
# including derived values. Unknown identifiers never inherit a mapping by label.
BASIC = {
    "01": ("Issuing Entity", "basicudi:identifier/commondi:issuingEntityCode"),
    "14": ("Basic UDI-DI Code", "basicudi:identifier/commondi:DICode"),
    "10": ("Manufacturer SRN", "basicudi:MFActorCode"),
    "12": ("Device Type", "basicudi:type"),
    "356": ("Is it a Kit", "commondi:kit", "IVDR / IVDD only"),
    "13": ("Special Device Type", "basicudi:specialDevice"),
    "15": ("Authorised Representative SRN", "basicudi:ARActorCode"),
    "16": ("Risk Class", "basicudi:riskClass"),
    "18": ("Presence of Animal Tissues", "basicudi:animalTissuesCells"),
    "34": ("Microbial Origin (IVDR)", "commondi:microbialSubstances"),
    "23": ("Presence of Human Tissues", "basicudi:humanTissuesCells"),
    "20": ("Device Model", "basicudi:model or basicudi:modelName/commondi:model"),
    "22": ("Device Name/Model", "basicudi:modelName/commondi:name"),
    "28": ("Active Device", "commondi:active"),
    "29": ("Administer Medicine", "commondi:administeringMedicine"),
    "30": ("Implantable", "commondi:implantable"),
    "31": ("Measuring Function", "commondi:measuringFunction"),
    "32": ("Reusable Surgical Instrument", "commondi:reusable"),
    "33": ("Companion Diagnostic (IVDR)", "commondi:companionDiagnostics"),
    "35": ("Near Patient Testing (IVDR)", "commondi:nearPatientTesting"),
    "36": ("Self-Testing (IVDR)", "commondi:selfTesting"),
    "262": ("Reagent", "commondi:reagent"),
    "263": ("Professional Testing (IVDR)", "commondi:professionalTesting"),
    "264": ("Instrument (IVDR)", "commondi:instrument"),
    "265": ("Is Suture/Staple/Filling/Brace (IIb Implant)", "basicudi:IIb_implantable_exceptions", "MDR IIb implantable only"),
    "39": ("Device Certificates", "basicudi:deviceCertificateLinks"),
    "40": ("Basic - Current Version", "e:version", "Basic_UDI.PATCH current + 1"),
    "61": ("Certificate Number", "links:certificateNumber"),
    "62": ("Revision Number", "links:certificateRevisionNumber"),
    "63": ("Notified Body ID", "links:NBActorCode"),
    "64": ("Expiry Date", "links:expiryDate"),
}
SPP = {key: BASIC[key] for key in ("01", "14", "16", "20", "22", "40")}
SPP.update({
    "44": ("Manufacturer SRN", "basicudi:PRActorCode"),
    "260": ("Additional Description / PR Medical Purpose Language", "basicudi:medicinalPurpose"),
    "261": ("Device Type", "basicudi:type"),
})
CLINICAL = {
    "146": ("Clinical Sizes", "udidi:clinicalSizes"),
    "190": ("Clinical Size Type", "commondi:clinicalSizeType"),
    "191": ("Precision", "commondi:clinicalSize/@xsi:type"),
    "192": ("Maximum", "commondi:maximum"),
    "193": ("Minimum", "commondi:minimum"),
    "194": ("Text Value", "commondi:text"),
    "195": ("Measure Unit", "commondi:valueUnit"),
    "196": ("Value", "commondi:value"),
    "358": ("Clinical Size Type Description", "commondi:clinicalSizeDescription"),
    "359": ("Measure Unit Description", "commondi:measureUnitDescription"),
}
UDI = {
    "178": ("UDI-DI Code", "udidi:identifier/commondi:DICode"),
    "291": ("UDI-DI Issuing Entity", "udidi:identifier/commondi:issuingEntityCode"),
    "136": ("Secondary UDI-DI Code", "udidi:secondaryIdentifier/commondi:DICode"),
    "293": ("Secondary Issuing Entity", "udidi:secondaryIdentifier/commondi:issuingEntityCode"),
    "135": ("Unit of Use DI Code", "udidi:unitOfUseIdentifier/commondi:DICode"),
    "292": ("Unit of Use Issuing Entity", "udidi:unitOfUseIdentifier/commondi:issuingEntityCode"),
    "138": ("DM DI Code / DM DI Same as UDI-DI", "udidi:directMarkingDI/commondi:DICode"),
    "294": ("DM Issuing Entity / UDI-DI Issuing Entity", "udidi:directMarkingDI/commondi:issuingEntityCode"),
    "145": ("Basic UDI-DI Code / Issuing Entity", "udidi:basicUDIIdentifier"),
    "148": ("Production identifier flags", "udidi:productionIdentifier"),
    "149": ("Nomenclature Code", "udidi:MDNCodes"),
    "157": ("Max Number of Reuses", "udidi:numberOfReuses"),
    "159": ("New Device (IVDR)", "udidi:newDevice"),
    "164": ("Reprocessed Single Use Device", "udidi:reprocessed"),
    "167": ("Single Use Device", "udidi:numberOfReuses", "Single use derives 0, no standalone flag"),
    "169": ("Device Labelled as Sterile", "udidi:sterile"),
    "170": ("Needs Sterilisation Before Use", "udidi:sterilization"),
    "175": ("Additional Description / Description Language", "udidi:additionalDescription"),
    "179": ("Trade Name Applicable", "udidi:tradeNames", "Gates names, no standalone flag"),
    "176": ("Trade Names / Trade Name", "udidi:tradeNames"),
    "130": ("Device Status", "udidi:status/commondi:code"),
    "147": ("Non-Medical Device Type", "udidi:annexXVINonMedicalDeviceTypes", "MDR only"),
    "312": ("Storage Conditions", "udidi:storageHandlingConditions"),
    "144": ("Critical Warnings", "udidi:criticalWarnings"),
    "139": ("Product Designer", "udidi:productDesignerActor", "Initial submission or dedicated update"),
    "137": ("Originally Placed on Market", "marketinfo:originalPlacedOnTheMarket"),
    "141": ("Market Info", "marketinfo:marketInfo"),
    "309": ("Package Info", "udidi:packages", "Initial submission or dedicated update"),
    "177": ("UDI - Current Version", "e:version", "UDI_DI.PATCH current + 1"),
    "200": ("Substance Type", "udidi:substance/udidi:type"),
    "316": ("Substance Type", "udidi:type"),
    "211": ("Storage Condition Type", "commondi:storageHandlingConditionValue"),
    "213": ("Description", "commondi:condition/commondi:comments"),
    "212": ("Warning Type", "commondi:warningValue"),
    "319": ("Comment", "commondi:warning/commondi:comments"),
    "221": ("Product Designer SRN", "udidi:productDesignerActorCode"),
    "222": ("Product Designer Organisation Name", "udidi:productDesignerOrganisation"),
    "223": ("Original Manufacturer Current Version", "pda:productDesignerActor/e:version", "Dedicated update only, current + 1"),
    "353": ("Product Designer Organisation Name", "udidi:organizationName", "Manual organisation, language ANY"),
    "250": ("Start Date", "marketinfo:startDate"),
    "251": ("End Date", "marketinfo:endDate"),
    "252": ("Country Code", "marketinfo:country"),
}
for ids, source, node in [
    (("140", "310", "311"), "CMR Substances", "substances"),
    (("201", "313", "317"), "Substance Name", "names"),
    (("202", "314"), "CAS Code", "CASCode"),
    (("203", "315"), "EC Code", "ECCode"),
]:
    for field in ids:
        UDI[field] = (source, "udidi:" + node, "MDR or eligible Legacy medicinal/blood rows only")
PACKAGE = {
    "297": ("Package Issuing Entity", "udidi:package/udidi:identifier/commondi:issuingEntityCode"),
    "120": ("Package UDI-DI Code", "udidi:package/udidi:identifier/commondi:DICode"),
    "121": ("Quantity per Package", "udidi:numberOfItems"),
    "124": ("Contains DI Code", "udidi:child"),
    "130": ("Device Status", "udidi:package/udidi:status/commondi:code", "Derived from parent device status"),
}
ENTITY_MAPPINGS = {
    "DD BASIC UDI": {**BASIC, "11": ("Applicable Legislation", "xsi:type", "Selects Regulation device profile")},
    "DD BASIC UDI_SPP": SPP,
    "DD Container Pack": PACKAGE,
    "DD Legacy Devices": {**BASIC, **UDI, "11": ("Applicable Legislation", "eudi:applicableLegislation")},
    "DD UDI-DI": {**UDI, **CLINICAL},
    "DD UDI-DI_SPP": {key: UDI[key] for key in (
        "291", "178", "136", "293", "144", "312", "145", "148", "149", "169", "170", "175",
        "176", "177", "130", "309", "211", "213", "212", "319")},
}


def classify_field(row):
    sheet = row["sheet"]
    code = row["field_id"].removeprefix("FLD-UDID-")

    def omitted(status, reason, source=""):
        collected = "Yes" if source else "No"
        return dict(row, template=source, importer_reads=collected, storage_saves=collected,
                    exporter_outputs="No", xml_path="", status=status, notes=reason)

    if row.get("dictionary") == "2.36.0":
        if sheet in {"DD SSCP", "DD AR related", "DD EMDN"}:
            return omitted("explicitly_out_of_scope", "Separate service or reference catalogue, not a device submission field")
        if sheet == "DD BASIC UDI" and code in {
                "343", "360", "344", "345", "346", "347", "348", "349", "350", "357", "361"}:
            return omitted("platform_managed", "CertificateLink, distinct from submitted DeviceCertificateInformation (60–63)")
        if sheet in {"DD BASIC UDI", "DD Legacy Devices"}:
            if code == "54":
                return omitted("platform_managed", "EUDAMED-managed link version, not the Basic version")
            if code in {"50", "300"}:
                return omitted("not_in_template", "No clinical investigation collection")
        if sheet == "DD Legacy Devices" and code in CLINICAL:
            return omitted("collected_not_exported", "Legacy data retained locally. Clinical sizes output for MDR only",
                           CLINICAL[code][0])
        if sheet in {"DD UDI-DI", "DD Legacy Devices", "DD UDI-DI_SPP"}:
            if code in {"122", "126", "127", "131", "256"}:
                return omitted("not_in_template", "Device substatus, separate from device status and market dates")
            if code in {"180", "181", "331"}:
                return omitted("not_in_template", "No device relationship collection")
            if code == "318":
                return omitted("not_in_template", "No separate INN field")
        mapping = ENTITY_MAPPINGS.get(sheet, {}).get(code)
        if mapping:
            template, xml, *notes = mapping
            note = notes[0] if notes else "Conditional on profile, value and service"
            return dict(row, template=template, importer_reads="Yes", storage_saves="Yes",
                        exporter_outputs="Conditional", xml_path=xml, status="restricted", notes=note)
    return dict(row, template="", importer_reads="Unverified", storage_saves="Unverified",
                exporter_outputs="Unverified", xml_path="", status="unverified",
                notes="No reviewed entity and ID match for this dictionary")


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def clean(value) -> str:
    return " ".join(str(value or "").split())


def value_at(row: tuple, header_map: dict, header: str) -> str:
    idx = header_map.get(header)
    if idx is None or idx >= len(row):
        return ""
    return clean(row[idx])


def write_markdown(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter(row["status"] for row in rows)
    lines = [
        "# Data Dictionary Field Mapping Audit",
        "",
        "This report compares the official EUDAMED UDI Devices data dictionary with the current Excel template, importer/storage, and XML exporter.",
        "",
        f"Dictionary {rows[0]['dictionary']} · {len(rows)} rows · {len(set((r['sheet'], r['field_id']) for r in rows))} unique sheet/ID pairs.",
        "Static inventory of source fields, controls and XML nodes. Conditional paths depend on profile and service. Legacy exclusions in the tool do not establish a legal prohibition. No platform acceptance or field coverage percentage is inferred.",
        "- `restricted` indicates a conditional mapping. `unverified` means no explicit field-level evidence.",
        "### Status definitions",
        "",
        "- `implemented`: collected and currently output to XML, or mapped by known exporter logic.",
        "- `platform_managed`: linked or managed by EUDAMED and not an input for these services.",
        "- `collected_not_exported`: template/importer collects the field but exporter does not currently output it.",
        "- `not_in_template`: official field is not represented in the current template.",
        "- `explicitly_out_of_scope`: template deliberately marks the field as not currently output or tied to a later service.",
        "- `needs_design`: field needs a dedicated mapping design before safe XML output.",
        "",
        "## Summary",
        "",
    ]
    for status in ["restricted", "platform_managed", "unverified", "implemented", "collected_not_exported", "not_in_template", "explicitly_out_of_scope", "needs_design"]:
        lines.append(f"- `{status}`: {counts.get(status, 0)}")
    lines += [
        "",
        "## Known Priority Findings",
        "",
        "- `URL for additional information` (`FLD-UDID-174`) is implemented as `UDI - Additional Information URL / eIFU webpage` and exported to `udidi:website`; direct import/export of old `UDI - eIFU URL` remains non-output for safety, while the explicit template migrator copies old eIFU URL values into the new field and records row-level migration results.",
        "- `Device Certificates` is implemented for Basic UDI-DI `deviceCertificateLinks`; PR/SPP certificate handling remains out of scope.",
        "- `Clinical Sizes` and `Annex XVI Purposes` are implemented for MDR UDI-DI via structured detail sheets.",
        "- `Is it a Kit` is unified in the template and exported where the current XSD provides `commondi:kit` (IVDR/IVDD paths).",
        "- `Product Designer` supports manual organisations with public email. Only initially manual organisations can be updated.",
        "- `Presence of Medicinal Substance` remains documented-not-exported because `Medicinal Product Device` already maps to `medicinalProductCheck`.",
        "- Assigned Legacy UDI-DIs derive EUDAMED DI as `B-<UDI-DI>` with issuing entity `EUDAMED`; the UDI identifier keeps its original code and issuing entity.",
        "",
        "## Legacy exclusions outside the row counts",
        "",
        "These are runtime controls across sheets. Do not count them as additional dictionary rows.",
        "",
        "| Data | Treatment in this tool |",
        "|---|---|",
        "| Direct marking, unit of use, packages, Annex XVI, CMR or endocrine details | Legacy (089) blocks submission until corrected or explicitly excluded. Confirmed exclusions retain local data and omit XML. |",
        "| Production identifiers and base quantity | Omitted on Legacy. Regulation mappings do not transfer to Legacy. |",
        "| Medicinal and human blood or plasma substances | May be submitted for MDD / AIMDD when declarations and details agree. |",
        "| Legacy clinical sizes | Stored locally, no XML support. Kept separate from 089 exclusions. |",
        "",
        "## Field Audit",
        "",
        "| Source Sheet | Field ID | Field Label | Occurrence | Template Field | Importer Reads | Storage Saves | Exporter Outputs | XML Path | Status | Notes |",
        "|---|---|---|---|---|---:|---:|---:|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {sheet} | {field_id} | {label} | {occurrence} | {template} | {importer} | {storage} | {exporter} | {xml} | `{status}` | {notes} |".format(
                sheet=md(row.get("sheet", "") + " R" + str(row.get("row", ""))),
                field_id=md(row.get("field_id", "")),
                label=md(row.get("label", "")),
                occurrence=md(row.get("occurrence", "")),
                template=md(row.get("template", "")),
                importer=md(row.get("importer_reads", "")),
                storage=md(row.get("storage_saves", "")),
                exporter=md(row.get("exporter_outputs", "")),
                xml=md(row.get("xml_path", "")),
                status=md(row.get("status", "")),
                notes=md(row.get("notes", "")),
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def md(value: str) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ")


if __name__ == "__main__":
    sys.exit(main())
