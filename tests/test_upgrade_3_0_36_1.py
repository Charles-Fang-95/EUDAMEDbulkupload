import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

import openpyxl

import local_beta.app as app_module
import local_beta.constants as constants
import local_beta.exporter as exporter_module
import local_beta.importer as importer_module
import local_beta.storage as storage_module
import local_beta.xsd_version as xsd_version
from local_beta.template_schema import ENUM_SOURCES
from local_beta.views import history_page
from scripts.check_official_updates import inspect_xsd_zip, safe_extract_zip

try:
    from lxml import etree as lxml_etree
except ImportError:  # pragma: no cover
    lxml_etree = None


ROOT_DIR = Path(__file__).resolve().parents[1]
MESSAGE_XSD = ROOT_DIR / "official_docs" / "unpacked" / "xsd_production" / "service" / "Message.xsd"


class XsdVersionAndBlockingTests(unittest.TestCase):
    def test_zip_extraction_rejects_traversal_with_both_separator_styles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for entry in ("../escape.xsd", "..\\escape.xsd"):
                with self.subTest(entry=entry):
                    archive = root / "unsafe.zip"
                    with zipfile.ZipFile(archive, "w") as z:
                        z.writestr(entry, "<schema/>")
                    with self.assertRaisesRegex(ValueError, "Unsafe ZIP entry"):
                        safe_extract_zip(archive, root / "unpacked")
                    self.assertFalse((root / "escape.xsd").exists())

    def test_extract_three_and_four_segment_versions_with_strict_boundaries(self):
        self.assertEqual(
            xsd_version._extract_xsd_version("Platform 2.36.3 - XSD schemas (v 3.0.36.2)"),
            "3.0.36.2",
        )
        self.assertEqual(
            xsd_version._extract_xsd_version("XSD schemas above version (v 3.0.30)"),
            "3.0.30",
        )
        self.assertEqual(
            xsd_version._extract_xsd_version("XSD schemas (v 3.0.36.2.2)"),
            "",
        )
        self.assertEqual(
            xsd_version._extract_xsd_version("No schema version mentioned here"),
            "",
        )

    def test_local_xsd_version_matches_declared_3_0_36_2(self):
        self.assertEqual(xsd_version.get_tool_xsd_version(), "3.0.36.2")
        self.assertEqual(xsd_version.get_local_xsd_version(), "3.0.36.2")
        self.assertTrue(len(xsd_version.get_local_xsd_bundle_sha256()) == 64)

    def test_bundle_hash_is_identical_with_windows_path_ordering(self):
        class WindowsOrderedPath(type(Path())):
            def __lt__(self, other):
                return PureWindowsPath(self.as_posix()) < PureWindowsPath(other.as_posix())

        root = ROOT_DIR / "official_docs" / "unpacked" / "xsd_production"
        count, digest = xsd_version._compute_bundle_snapshot(WindowsOrderedPath(root))
        self.assertEqual(count, constants.EXPECTED_XSD_FILE_COUNT)
        self.assertEqual(digest, constants.EXPECTED_XSD_BUNDLE_SHA256)

    def test_offline_report_never_claims_ok_and_missing_local_blocks(self):
        offline = xsd_version.build_xsd_version_report(check_online=False)
        self.assertEqual(offline["status"], "local_only")
        self.assertEqual(offline["target_environment"], "production")

        app = object.__new__(app_module.App)
        blocked_missing = app._xsd_blocking_result(
            "DEVICE.POST",
            {"tool_version": "3.0.36.2", "local_xsd_version": ""},
        )
        self.assertIsNotNone(blocked_missing)
        self.assertEqual(blocked_missing["action"], "blocked")

        blocked_mismatch = app._xsd_blocking_result(
            "DEVICE.POST",
            {"tool_version": "3.0.36.2", "local_xsd_version": "3.0.30"},
        )
        self.assertIsNotNone(blocked_mismatch)
        self.assertEqual(blocked_mismatch["action"], "blocked")

        allowed = app._xsd_blocking_result(
            "DEVICE.POST",
            {"tool_version": "3.0.36.2", "local_xsd_version": "3.0.36.2"},
        )
        self.assertIsNone(allowed)

    def test_missing_or_corrupt_local_message_xsd_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.xsd"
            with patch.object(xsd_version, "LOCAL_MESSAGE_XSD", missing):
                self.assertEqual(xsd_version.get_local_xsd_version(), "")

            corrupt = Path(tmp) / "corrupt.xsd"
            corrupt.write_text("<not-valid-xml", encoding="utf-8")
            with patch.object(xsd_version, "LOCAL_MESSAGE_XSD", corrupt):
                self.assertEqual(xsd_version.get_local_xsd_version(), "")

    def test_incomplete_xsd_bundle_with_only_message_type_blocks_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            partial_root = Path(tmp) / "xsd_production"
            msg_target = partial_root / "service" / "Message" / "MessageType.xsd"
            msg_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(
                ROOT_DIR / "official_docs" / "unpacked" / "xsd_production" / "service" / "Message" / "MessageType.xsd",
                msg_target,
            )
            with patch.object(xsd_version, "LOCAL_MESSAGE_XSD", msg_target):
                report = xsd_version.build_xsd_version_report(check_online=False)
                self.assertEqual(report["local_xsd_version"], "3.0.36.2")
                self.assertFalse(report["local_xsd_bundle_ok"])
                self.assertEqual(report["local_xsd_file_count"], 1)
                self.assertEqual(report["status"], "corrupt_local")

                app = object.__new__(app_module.App)
                blocked = app._xsd_blocking_result("DEVICE.POST", report)
                self.assertIsNotNone(blocked)
                self.assertEqual(blocked["action"], "blocked")

                # Verify hash is computed fresh without stale path caching
                h1 = xsd_version.get_local_xsd_bundle_sha256()
                (partial_root / "extra.xsd").write_text("<xs:schema/>", encoding="utf-8")
                h2 = xsd_version.get_local_xsd_bundle_sha256()
                self.assertNotEqual(h1, h2)


class Upgrade30361BusinessRulesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.export_dir = Path(self.tmp.name) / "exports"
        self.export_dir.mkdir(parents=True, exist_ok=True)
        self.p_db = patch.object(storage_module, "DB_PATH", self.db_path)
        self.p_exp = patch.object(exporter_module, "EXPORT_DIR", self.export_dir)
        self.p_db.start()
        self.p_exp.start()
        self.repo = storage_module.Repository(self.db_path)
        self.exporter = exporter_module.BetaXMLExporter(self.repo)

    def tearDown(self):
        self.p_db.stop()
        self.p_exp.stop()
        self.tmp.cleanup()

    def _seed(self, *, basic_over=None, udi_over=None, version="", certs=None):
        basic_payload = {
            "Basic UDI-DI Code": "694249539TESTBUDI01XX",
            "Issuing Entity": "GS1",
            "Manufacturer SRN": "DE-MF-000000001",
            "Risk Class": "Class IIa",
            "Applicable Legislation": "MDR",
            "Registration Entity Type": "Device",
            "Device Type": "Regular Device",
            "Device Name/Model": "Test Device",
            "EMDN Code": "A010101",
            "Active Device": "FALSE",
            "Measuring Function": "FALSE",
            "Administer Medicine": "FALSE",
            "Implantable": "FALSE",
            "Reusable Surgical Instrument": "FALSE",
            "Presence of Human Tissues": "FALSE",
            "Presence of Animal Tissues": "FALSE",
            "Medicinal Product Device": "FALSE",
            "Human Blood or Plasma Derivative": "FALSE",
        }
        if basic_over:
            basic_payload.update(basic_over)
        udi_payload = {
            "Parent Basic UDI-DI": basic_payload["Basic UDI-DI Code"],
            "UDI-DI Code": "06942495390010",
            "UDI-DI Issuing Entity": "GS1",
            "Device Status": "On the EU market",
            "Quantity of Device": "1",
            "Single Use Device": "FALSE",
            "Max Number of Reuses": "-1",
            "Device Labelled as Sterile": "FALSE",
            "Needs Sterilisation Before Use": "FALSE",
            "Containing Latex": "FALSE",
            "Reprocessed Single Use Device": "FALSE",
            "Direct Marking": "FALSE",
            "Trade Name Applicable": "TRUE",
            "Trade Name": "Test Trade",
            "Trade Name Language": "ANY",
            "Reference Number": "REF-001",
            "Nomenclature Code": "A010101",
            "Nomenclature System": "EMDN",
            "PI Lot/Batch Number": "TRUE",
        }
        if udi_over:
            udi_payload.update(udi_over)

        bcode = str(basic_payload["Basic UDI-DI Code"])
        ucode = str(udi_payload["UDI-DI Code"])
        self.repo.upsert_basic(
            import_id=1,
            row_number=4,
            payload=basic_payload,
            cmr_rows=[],
            cert_rows=certs or [],
            version=version,
        )
        self.repo.upsert_udi(
            import_id=1,
            row_number=4,
            payload=udi_payload,
            trade_name_rows=[],
            market_rows=[
                {
                    "UDI-DI Code": ucode,
                    "Country Code": "DE",
                    "Placed on Market": "TRUE",
                    "Originally Placed on Market": "TRUE",
                }
            ],
            warning_rows=[],
            storage_rows=[],
            package_rows=[],
            clinical_size_rows=[],
            annex_xvi_rows=[],
            version=version,
        )
        bid = next(b["id"] for b in self.repo.list_basics(limit=999) if b["basic_code"] == bcode)
        uid = next(u["id"] for u in self.repo.list_udis(limit=999) if u["udi_code"] == ucode)
        return bid, uid

    def test_country_enum_counts_and_removed_codes_blocked_for_country_and_srn(self):
        self.assertEqual(len(ENUM_SOURCES["designer_country"]), 224)
        self.assertEqual(len(ENUM_SOURCES["country_code"]), 32)
        self.assertNotIn("AW", ENUM_SOURCES["designer_country"])

        _, uid_country = self._seed(
            udi_over={
                "Product Designer Organisation Name": "Old Designer Ltd",
                "Product Designer Country": "AW",
                "Product Designer Post Code": "12345",
            }
        )
        res_country = self.exporter.validate("PRODUCT_DESIGNER.PUT", [uid_country])
        self.assertTrue(any("AW" in e and "Product Designer Country" in e for e in res_country["errors"]))
        # Stored value must remain untouched
        stored = self.repo.get_udis_by_ids([uid_country])[0]["payload"]
        self.assertEqual(stored["Product Designer Country"], "AW")

        _, uid_srn = self._seed(
            udi_over={
                "UDI-DI Code": "06942495390027",
                "Product Designer SRN": "AW-MF-000000001",
            }
        )
        res_srn = self.exporter.validate("PRODUCT_DESIGNER.PUT", [uid_srn])
        self.assertTrue(any("AW" in e and "Product Designer SRN" in e for e in res_srn["errors"]))

    def test_number_of_reuses_bounds_and_numeric_zero(self):
        # Numeric 0 and float 0.0 must normalize to "0", never None
        self.assertEqual(self.exporter._normalised_number_of_reuses(0), "0")
        self.assertEqual(self.exporter._normalised_number_of_reuses(0.0), "0")
        self.assertEqual(self.exporter._normalised_number_of_reuses("0"), "0")
        self.assertEqual(self.exporter._normalised_number_of_reuses(999999), "999999")
        self.assertIsNone(self.exporter._normalised_number_of_reuses(1.5))

        _, uid_neg2 = self._seed(udi_over={"UDI-DI Code": "06942495390101", "Max Number of Reuses": "-2"})
        self.assertTrue(any("-1" in e for e in self.exporter.validate("DEVICE.POST", [uid_neg2])["errors"]))

        _, uid_over = self._seed(udi_over={"UDI-DI Code": "06942495390102", "Max Number of Reuses": "1000000"})
        self.assertTrue(any("999999" in e for e in self.exporter.validate("DEVICE.POST", [uid_over])["errors"]))

        _, uid_max = self._seed(udi_over={"UDI-DI Code": "06942495390103", "Max Number of Reuses": "999999"})
        res_max = self.exporter.export("DEVICE.POST", [uid_max])
        self.assertEqual(res_max["errors"], [])
        if lxml_etree is not None:
            schema = lxml_etree.XMLSchema(lxml_etree.parse(str(MESSAGE_XSD)))
            schema.assertValid(lxml_etree.parse(res_max["file_path"]))

        _, uid_zero_single = self._seed(
            udi_over={"UDI-DI Code": "06942495390104", "Single Use Device": "TRUE", "Max Number of Reuses": 0}
        )
        res_zero = self.exporter.validate("DEVICE.POST", [uid_zero_single])
        self.assertEqual(res_zero["errors"], [])
        self.assertFalse(any("Max Number of Reuses" in w for w in res_zero["warnings"]))

    def test_wet_rule_00182_and_certificate_rule_00187(self):
        # MDR Class IIb + Implantable=TRUE + WET=FALSE + no cert -> strong RULE-00187 warning
        _, uid_non_wet = self._seed(
            basic_over={
                "Basic UDI-DI Code": "694249539WET01XX",
                "Risk Class": "Class IIb",
                "Implantable": "TRUE",
                "Is Suture/Staple/Filling/Brace (IIb Implant)": "FALSE",
            },
            udi_over={"UDI-DI Code": "06942495390201"},
        )
        res_non_wet = self.exporter.validate("DEVICE.POST", [uid_non_wet])
        self.assertEqual(res_non_wet["errors"], [])
        self.assertTrue(any("RULE-00187" in w for w in res_non_wet["warnings"]))

        # MDR Class IIb + Implantable=TRUE + blank WET -> blocked by RULE-00182
        _, uid_blank_wet = self._seed(
            basic_over={
                "Basic UDI-DI Code": "694249539WET02XX",
                "Risk Class": "Class IIb",
                "Implantable": "TRUE",
                "Is Suture/Staple/Filling/Brace (IIb Implant)": "",
            },
            udi_over={"UDI-DI Code": "06942495390202"},
        )
        res_blank_wet = self.exporter.validate("DEVICE.POST", [uid_blank_wet])
        self.assertTrue(any("RULE-00182" in e for e in res_blank_wet["errors"]))

        # Non-applicable device (Class I non-implantable) with WET=TRUE -> blocked by RULE-00182
        _, uid_invalid_wet = self._seed(
            basic_over={
                "Basic UDI-DI Code": "694249539WET03XX",
                "Risk Class": "Class I",
                "Implantable": "FALSE",
                "Is Suture/Staple/Filling/Brace (IIb Implant)": "TRUE",
            },
            udi_over={"UDI-DI Code": "06942495390203"},
        )
        res_invalid_wet = self.exporter.validate("DEVICE.POST", [uid_invalid_wet])
        self.assertTrue(any("RULE-00182" in e for e in res_invalid_wet["errors"]))

        # Historical Class I with WET=FALSE -> allowed, and XML must NOT emit IIb_implantable_exceptions
        _, uid_hist_false = self._seed(
            basic_over={
                "Basic UDI-DI Code": "694249539WET04XX",
                "Risk Class": "Class I",
                "Implantable": "FALSE",
                "Is Suture/Staple/Filling/Brace (IIb Implant)": "FALSE",
            },
            udi_over={"UDI-DI Code": "06942495390204"},
        )
        res_hist = self.exporter.export("DEVICE.POST", [uid_hist_false])
        self.assertEqual(res_hist["errors"], [])
        xml_text = Path(res_hist["file_path"]).read_text(encoding="utf-8")
        self.assertNotIn("IIb_implantable_exceptions", xml_text)

    def test_patch_version_contract_increments_without_mutating_db(self):
        bid, uid = self._seed(version="1")
        from local_beta.submission import confirm_snapshot
        confirm_snapshot(self.repo, "basic", self.repo.get_basic(bid), "synthetic registration")
        confirm_snapshot(self.repo, "udi", self.repo.get_udi(uid), "synthetic registration")
        # Export twice: both must output version 2, and DB must still store "1"
        for _ in range(2):
            res_u = self.exporter.export("UDI_DI.PATCH", [uid])
            self.assertEqual(res_u["errors"], [])
            root_u = ET.parse(res_u["file_path"]).getroot()
            ver_u = next(el.text for el in root_u.iter() if el.tag.endswith("}version"))
            self.assertEqual(ver_u, "2")

            res_b = self.exporter.export("Basic_UDI.PATCH", [bid])
            self.assertEqual(res_b["errors"], [])
            root_b = ET.parse(res_b["file_path"]).getroot()
            ver_b = next(el.text for el in root_b.iter() if el.tag.endswith("}version"))
            self.assertEqual(ver_b, "2")

        self.assertEqual(self.repo.get_udis_by_ids([uid])[0]["version"], "1")
        self.assertEqual(self.repo.get_basics_by_ids([bid])[0]["version"], "1")

        # Version 2 -> outputs 3
        bid2, uid2 = self._seed(
            basic_over={"Basic UDI-DI Code": "694249539VER2XX"},
            udi_over={"UDI-DI Code": "06942495390302"},
            version="2",
        )
        confirm_snapshot(self.repo, "udi", self.repo.get_udi(uid2), "synthetic registration")
        res_u2 = self.exporter.export("UDI_DI.PATCH", [uid2])
        self.assertEqual(res_u2["errors"], [])
        root_u2 = ET.parse(res_u2["file_path"]).getroot()
        self.assertEqual(next(el.text for el in root_u2.iter() if el.tag.endswith("}version")), "3")

        # Version 0 / negative / non-integer -> blocked
        for bad_ver, suffix in (("0", "01"), ("-1", "02"), ("abc", "03"), ("", "04")):
            b_bad, u_bad = self._seed(
                basic_over={"Basic UDI-DI Code": f"694249539BAD{suffix}XX"},
                udi_over={"UDI-DI Code": f"069424953904{suffix}"},
                version=bad_ver,
            )
            self.assertTrue(self.exporter.validate("UDI_DI.PATCH", [u_bad])["errors"])
            self.assertTrue(self.exporter.validate("Basic_UDI.PATCH", [b_bad])["errors"])

    def test_emdn_separator_validation_and_whitespace_normalization(self):
        for bad_emdn, suffix in (("A0101, A0102", "01"), ("A0101;A0102", "02"), ("A0101、A0102", "03")):
            _, uid = self._seed(
                udi_over={"UDI-DI Code": f"069424953905{suffix}", "Nomenclature Code": bad_emdn}
            )
            res = self.exporter.validate("DEVICE.POST", [uid])
            self.assertTrue(any("空格分隔" in e for e in res["errors"]))
            self.assertEqual(self.repo.get_udis_by_ids([uid])[0]["payload"]["Nomenclature Code"], bad_emdn)

        _, uid_ok = self._seed(
            udi_over={"UDI-DI Code": "06942495390599", "Nomenclature Code": "A0101   A0102\tA0103"}
        )
        res_ok = self.exporter.export("DEVICE.POST", [uid_ok])
        self.assertEqual(res_ok["errors"], [])
        root = ET.parse(res_ok["file_path"]).getroot()
        mdn = next(el.text for el in root.iter() if el.tag.endswith("}MDNCodes"))
        self.assertEqual(mdn, "A0101 A0102 A0103")

    def test_export_metadata_traceability_and_legacy_history_rendering(self):
        _, uid = self._seed()
        res = self.exporter.export("DEVICE.POST", [uid])
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["target_environment"], "production")
        self.assertEqual(res["schema_version"], "3.0.36.2")
        self.assertEqual(res["tool_version"], constants.TOOL_VERSION)
        self.assertEqual(len(res["schema_bundle_sha256"]), 64)

        # Render history with both a new export row and a legacy row lacking metadata
        exports = list(self.repo.recent_exports())
        legacy_row = {
            "id": 999,
            "service_type": "DEVICE.POST",
            "record_count": 1,
            "created_at": "2026-05-01T00:00:00Z",
            "file_path": "/tmp/old.xml",
            "validation_json": json.dumps({"errors": []}),
        }
        html_out = history_page(exports + [legacy_row])
        self.assertIn("production / 3.0.36.2", html_out)
        self.assertIn("未知", html_out)

        # Verify manifest.csv carries environment, schema version, bundle sha256, and tool version
        csv_text = self.exporter._manifest_csv(res["files"])
        self.assertIn("target_environment,schema_version,schema_bundle_sha256,tool_version", csv_text)
        self.assertIn(f"production,3.0.36.2,{res['schema_bundle_sha256']},{constants.TOOL_VERSION}", csv_text)

    def test_real_excel_import_numeric_text_reuses_and_v215_removed_country_code(self):
        # 1. Real v2.16 workbook with numeric 0, text "0", numeric 999999, numeric 1000000
        v216_src = ROOT_DIR / "EUDAMED_Template_v2.16.xlsx"
        self.assertTrue(v216_src.exists())
        wb_path = Path(self.tmp.name) / "reuses_v216.xlsx"
        wb = openpyxl.load_workbook(v216_src)
        ws = wb["MDR"]
        headers = {str(ws.cell(1, c).value).strip(): c for c in range(1, ws.max_column + 1) if ws.cell(1, c).value}

        def _set(row_idx, col_name, val):
            ws.cell(row_idx, headers[col_name], value=val)

        sample_rows = [
            (4, "06942495391001", True, 0),          # numeric int 0
            (5, "06942495391002", True, "0"),        # text "0"
            (6, "06942495391003", False, 999999),    # numeric int 999999 (valid max)
            (7, "06942495391004", False, 1000000),   # numeric int 1000000 (over max)
        ]
        ws_mkt = wb["Market Info"]
        mkt_headers = {str(ws_mkt.cell(1, c).value).strip(): c for c in range(1, ws_mkt.max_column + 1) if ws_mkt.cell(1, c).value}
        for idx, (r, ucode, single_use, reuses) in enumerate(sample_rows):
            bcode = f"694249539XL{idx:02d}XX"
            _set(r, "Basic - Basic UDI-DI Code", bcode)
            _set(r, "Basic - Issuing Entity", "GS1")
            _set(r, "Basic - Manufacturer SRN*", "DE-MF-000000001")
            _set(r, "Basic - Risk Class*", "Class IIa")
            _set(r, "Basic - Applicable Legislation*", "MDR")
            _set(r, "Basic - Registration Entity Type", "Device")
            _set(r, "Basic - Device Type*", "Regular Device")
            _set(r, "Basic - Device Name*", f"Excel Device {idx}")
            _set(r, "Basic - EMDN Code*", "A010101")
            _set(r, "Basic - Active Device", "FALSE")
            _set(r, "Basic - Measuring Function", "FALSE")
            _set(r, "Basic - Administer Medicine", "FALSE")
            _set(r, "Basic - Implantable", "FALSE")
            _set(r, "Basic - Reusable Surgical Instrument", "FALSE")
            _set(r, "Basic - Presence of Human Tissues", "FALSE")
            _set(r, "Basic - Presence of Animal Tissues", "FALSE")
            _set(r, "Basic - Medicinal Product Device", "FALSE")
            _set(r, "UDI - UDI-DI Code", ucode)
            _set(r, "UDI - UDI-DI Issuing Entity", "GS1")
            _set(r, "UDI - Device Status*", "On the EU market")
            _set(r, "UDI - Quantity of Device", 1)
            _set(r, "UDI - Single Use Device", "TRUE" if single_use else "FALSE")
            _set(r, "UDI - Max Number of Reuses", reuses)
            _set(r, "UDI - Device Labelled as Sterile*", "FALSE")
            _set(r, "UDI - Needs Sterilisation Before Use", "FALSE")
            _set(r, "UDI - Containing Latex", "FALSE")
            _set(r, "UDI - Reprocessed Single Use Device", "FALSE")
            _set(r, "UDI - Direct Marking", "FALSE")
            _set(r, "UDI - Trade Name Applicable*", "TRUE")
            _set(r, "UDI - Trade Name", f"Excel Trade {idx}")
            _set(r, "UDI - Trade Name Language", "ANY")
            _set(r, "UDI - Reference Number*", f"XL-REF-{idx}")
            _set(r, "UDI - Nomenclature Code*", "A010101")
            _set(r, "UDI - PI Lot/Batch Number", "TRUE")

            ws_mkt.cell(4 + idx, mkt_headers["UDI-DI Code*"], value=ucode)
            ws_mkt.cell(4 + idx, mkt_headers["Country Code*"], value="DE")
            ws_mkt.cell(4 + idx, mkt_headers["Originally Placed on Market*"], value="TRUE")
        wb.save(wb_path)

        importer = importer_module.WorkbookImporter(self.repo)
        with patch.object(importer_module, "EXPORT_DIR", Path(self.tmp.name)):
            summary = importer.import_workbook(wb_path)
        self.assertFalse(summary["validation"]["errors"], summary["validation"]["errors"])

        by_code = {u["udi_code"]: u for u in self.repo.list_udis(limit=100)}
        from local_beta.submission import confirm_absence, pending_declarations
        self.assertIn("155", str(self.exporter.validate("DEVICE.POST", [by_code["06942495391001"]["id"]])["errors"]))
        confirm_absence(self.repo, [d for _, _, high, d in pending_declarations(self.repo) if not high], "synthetic review")
        # Numeric 0, text "0", numeric 999999 -> valid
        for ok_code in ("06942495391001", "06942495391002", "06942495391003"):
            res = self.exporter.validate("DEVICE.POST", [by_code[ok_code]["id"]])
            self.assertEqual(res["errors"], [], f"Unexpected error for {ok_code}: {res['errors']}")
        # Numeric 1000000 -> blocked
        res_over = self.exporter.validate("DEVICE.POST", [by_code["06942495391004"]["id"]])
        self.assertTrue(any("999999" in e for e in res_over["errors"]))

        # 2. Real v2.15 workbook containing removed country code "AW" -> imports preserving raw value, blocks at export
        v215_src = ROOT_DIR / "EUDAMED_Template_v2.15.xlsx"
        self.assertTrue(v215_src.exists())
        v215_path = Path(self.tmp.name) / "legacy_country_v215.xlsx"
        wb15 = openpyxl.load_workbook(v215_src)
        ws15 = wb15["MDR"]
        h15 = {str(ws15.cell(1, c).value).strip(): c for c in range(1, ws15.max_column + 1) if ws15.cell(1, c).value}
        ws15.cell(4, h15["Basic - Basic UDI-DI Code"], value="694249539V215XX")
        ws15.cell(4, h15["Basic - Issuing Entity"], value="GS1")
        ws15.cell(4, h15["Basic - Manufacturer SRN*"], value="DE-MF-000000001")
        ws15.cell(4, h15["Basic - Risk Class*"], value="Class IIa")
        ws15.cell(4, h15["Basic - Applicable Legislation*"], value="MDR")
        ws15.cell(4, h15["Basic - Registration Entity Type"], value="Device")
        ws15.cell(4, h15["Basic - Device Type*"], value="Regular Device")
        ws15.cell(4, h15["Basic - Device Name*"], value="Legacy Country Device")
        ws15.cell(4, h15["Basic - EMDN Code*"], value="A010101")
        ws15.cell(4, h15["UDI - UDI-DI Code"], value="06942495392150")
        ws15.cell(4, h15["UDI - UDI-DI Issuing Entity"], value="GS1")
        ws15.cell(4, h15["UDI - Device Status*"], value="On the EU market")
        ws15.cell(4, h15["UDI - Single Use Device"], value="TRUE")
        ws15.cell(4, h15["UDI - Device Labelled as Sterile*"], value="FALSE")
        ws15.cell(4, h15["UDI - Containing Latex"], value="FALSE")
        ws15.cell(4, h15["UDI - Trade Name Applicable*"], value="TRUE")
        ws15.cell(4, h15["UDI - Trade Name"], value="Legacy Country Trade")
        ws15.cell(4, h15["UDI - Trade Name Language"], value="ANY")
        ws15.cell(4, h15["UDI - Reference Number*"], value="REF-V215")
        ws15.cell(4, h15["UDI - Nomenclature Code*"], value="A010101")
        ws15.cell(4, h15["UDI - Product Designer Organisation Name"], value="Legacy Designer")
        ws15.cell(4, h15["UDI - Product Designer Country"], value="AW")
        ws15.cell(4, h15["UDI - Product Designer Post Code"], value="00001")
        ws15_mkt = wb15["Market Info"]
        h15_mkt = {str(ws15_mkt.cell(1, c).value).strip(): c for c in range(1, ws15_mkt.max_column + 1) if ws15_mkt.cell(1, c).value}
        ws15_mkt.cell(4, h15_mkt["UDI-DI Code*"], value="06942495392150")
        ws15_mkt.cell(4, h15_mkt["Country Code*"], value="DE")
        ws15_mkt.cell(4, h15_mkt["Originally Placed on Market*"], value="TRUE")
        wb15.save(v215_path)

        with patch.object(importer_module, "EXPORT_DIR", Path(self.tmp.name)):
            summary15 = importer.import_workbook(v215_path)
        self.assertFalse(summary15["validation"]["errors"], summary15["validation"]["errors"])
        by_code2 = {u["udi_code"]: u for u in self.repo.list_udis(limit=100)}
        rec15 = by_code2["06942495392150"]
        self.assertEqual(rec15["payload"]["Product Designer Country"], "AW")
        res15 = self.exporter.validate("PRODUCT_DESIGNER.PUT", [rec15["id"]])
        self.assertTrue(any("AW" in e and "Product Designer Country" in e for e in res15["errors"]))


class OfficialUpdateMonitorTests(unittest.TestCase):
    def test_environment_specific_warning_counts_and_drift(self):
        from scripts import check_official_updates as monitor
        manifest = monitor.load_manifest()
        envs = manifest["environments"]
        self.assertEqual(envs["production"]["expected_xsd_version"], constants.SCHEMA_VERSION)
        self.assertEqual(envs["production"]["enum_baseline"]["critical_warning_count"], 424)
        self.assertEqual(envs["playground"]["enum_baseline"]["critical_warning_count"], 423)
        for env in envs.values():
            env["sources"] = {"xsd_schemas": {"url": "https://example.invalid/xsd", "size": 1,
                                              "sha256": monitor.hashlib.sha256(b"x").hexdigest()}}
        with patch.object(monitor, "fetch_text", return_value=""), patch.object(monitor, "fetch_bytes", return_value=b"x"), \
             patch.object(monitor, "inspect_xsd_zip", return_value={"xsd_version": "3.0.36.1", "critical_warning_count": 423}):
            report = monitor.check_remote(manifest, "playground")
            self.assertFalse(report["changed"])
            self.assertIn("Playground", monitor.markdown_report(report))
            envs["playground"]["enum_baseline"]["critical_warning_count"] = 424
            self.assertTrue(monitor.check_remote(manifest, "playground")["changed"])

    def test_inspect_xsd_zip_handles_backslash_entries_and_country_enums(self):
        # Build a temporary Windows-style backslash ZIP directly from tracked unpacked XSDs
        # so this test passes in any clean CI checkout without relying on untracked .zip files.
        unpacked = ROOT_DIR / "official_docs" / "unpacked" / "xsd_production"
        self.assertTrue(unpacked.is_dir())
        with tempfile.TemporaryDirectory() as tmp:
            xsd_zip = Path(tmp) / "xsd_backslash_test.zip"
            with zipfile.ZipFile(xsd_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for path in sorted(unpacked.rglob("*")):
                    if path.is_file():
                        win_rel = path.relative_to(unpacked).as_posix().replace("/", "\\")
                        zf.writestr(win_rel, path.read_bytes())
            info = inspect_xsd_zip(xsd_zip)
            self.assertEqual(info["errors"], [])
            self.assertEqual(info["xsd_version"], "3.0.36.2")
            self.assertEqual(info["xsd_file_count"], 69)
            self.assertEqual(info["critical_warning_count"], 424)
            self.assertEqual(info["country_count"], 32)
            self.assertEqual(info["country_enum_count"], 224)
            self.assertEqual(info["noneu_country_enum_count"], 192)

    def test_inspect_xsd_zip_errors_on_missing_message_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_zip = Path(tmp) / "empty.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("dummy.txt", "hello")
            info = inspect_xsd_zip(bad_zip)
            self.assertEqual(info["xsd_version"], "")
            self.assertTrue(any("MessageType.xsd" in e for e in info["errors"]))


if __name__ == "__main__":
    unittest.main()
