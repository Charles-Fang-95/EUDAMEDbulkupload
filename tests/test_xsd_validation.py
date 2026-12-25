"""全量官方 XSD validation 回归测试。

对每个 (service × profile) 组合 + 每个字段变体造一份结构完整的合法数据，
导出 XML 并校验通过打包的官方生产 XSD（service/Message.xsd 的全局 Push 元素）。

注意：这只校验【结构层 XSD 合法性】，不等于 EUDAMED 的业务规则（条件必填、actor
注册状态、证书匹配等只有 Playground 实测才知道）。它的作用是保证任何改动 exporter /
模板的代码不会把任意法规/service 的 XML 结构搞坏。

运行：
    python3 -m unittest tests.test_xsd_validation
lxml 未安装时整模块自动跳过（lxml 仅测试需要，工具本身不打包它）。

PR（System / Procedure Pack）走官方 PRUDIDIDataType，只能输出基础 UDI-DI
字段；numberOfReuses / marketInfos / deviceMarking / latex / reprocessed 等
device-only 字段不得输出。
"""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from local_beta import constants
from local_beta.storage import Repository
import local_beta.exporter as exporter_module
from local_beta.exporter import BetaXMLExporter

try:
    import lxml.etree as ET

    HAS_LXML = True
except Exception:  # pragma: no cover
    HAS_LXML = False

MESSAGE_XSD = (
    constants.OFFICIAL_DOCS_DIR / "unpacked" / "xsd_production" / "service" / "Message.xsd"
)

_SCHEMA = None


def _schema():
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = ET.XMLSchema(ET.parse(str(MESSAGE_XSD)))
    return _SCHEMA


# profile -> 造数据所需的法规 / 设备类型 / 风险等级 / (legacy) 证书类型
PROFILES = {
    "MDR": dict(legislation="MDR", device_type="Regular Device", risk="Class IIa"),
    "IVDR": dict(legislation="IVDR", device_type="Regular Device", risk="Class B"),
    "MDD": dict(legislation="MDD", device_type="Regular Device", risk="Class IIa", cert="MDD_III"),
    "AIMDD": dict(legislation="AIMDD", device_type="Regular Device", risk="AIMDD", cert="AIMDD_III"),
    "IVDD": dict(legislation="IVDD", device_type="Regular Device", risk="IVD General", cert="IVDD_VII_5"),
    "PR": dict(legislation="MDR", device_type="System", risk="Class III"),
}
# 目前结构正确、应全程 XSD 通过的 profile。
WORKING_PROFILES = ["MDR", "IVDR", "MDD", "AIMDD", "IVDD"]


def _basic_payload(code: str, cfg: dict) -> dict:
    return {
        "Basic UDI-DI Code": code,
        "Issuing Entity": "GS1",
        "Manufacturer SRN": "DE-MF-000000001",  # EU 制造商，免 AR 必填
        "Risk Class": cfg["risk"],
        "Applicable Legislation": cfg["legislation"],
        "Device Type": cfg["device_type"],
        "Device Name/Model": "Test Device",
        "EMDN Code": "W0101",
        "Active Device": "TRUE",
        "Measuring Function": "FALSE",
        "Administer Medicine": "FALSE",
        "Implantable": "FALSE",
        "Reusable Surgical Instrument": "FALSE",
        "Presence of Human Tissues": "FALSE",
        "Presence of Animal Tissues": "FALSE",
        "Companion Diagnostic (IVDR)": "FALSE",
        "Near Patient Testing (IVDR)": "FALSE",
        "Self-Testing (IVDR)": "FALSE",
        "Professional Testing (IVDR)": "FALSE",
        "Instrument (IVDR)": "FALSE",
        "Microbial Origin (IVDR)": "FALSE",
        "Reagent": "FALSE",
        "Is it a Kit": "FALSE",
    }


def _udi_payload(code: str, basic_code: str) -> dict:
    return {
        "UDI-DI Code": code,
        "UDI-DI Issuing Entity": "GS1",
        "Parent Basic UDI-DI": basic_code,
        "Device Status": "On the EU market",
        "Reference Number": "REF-" + code,
        "Quantity of Device": "1",
        "Single Use Device": "FALSE",
        "Device Labelled as Sterile": "FALSE",
        "Needs Sterilisation Before Use": "FALSE",
        "Trade Name Applicable": "FALSE",
        "Containing Latex": "FALSE",
        "Reprocessed Single Use Device": "FALSE",
        "New Device (IVDR)": "FALSE",
    }


@unittest.skipUnless(HAS_LXML, "lxml not installed (test-only dependency)")
class XSDValidationBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        exporter_module.EXPORT_DIR = self.tmp / "exports"
        exporter_module.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        self.repo = Repository(db_path=self.tmp / "test.db")
        self.exporter = BetaXMLExporter(self.repo)
        self._n = 0

    def _uid(self, prefix: str) -> str:
        self._n += 1
        return f"{prefix}{self._n:04d}"

    def _seed(self, profile, version="", market_rows=None, package_rows=None,
              clinical_size_rows=None, annex_xvi_rows=None, cert_rows=None, udi_over=None,
              warning_rows=None, storage_rows=None, trade_name_rows=None, basic_over=None):
        cfg = PROFILES[profile]
        bcode, ucode = self._uid("B"), self._uid("U")
        certs = cert_rows
        if certs is None and "cert" in cfg:
            certs = [{"Certificate Type": cfg["cert"], "Notified Body ID": "1234",
                      "Certificate Number": "C-1", "Expiry Date": "2030-01-01"}]
        basic = _basic_payload(bcode, cfg)
        if profile == "PR":
            basic = {key: basic[key] for key in ("Basic UDI-DI Code", "Issuing Entity", "Risk Class",
                     "Applicable Legislation", "Device Type", "Device Name/Model", "EMDN Code")}
            basic.update({"Registration Entity Type": "PR/SPP", "Manufacturer SRN": "DE-PR-000000001",
                          "Additional Description": "Synthetic medical purpose", "PR Medical Purpose Language": "de"})
        if profile in {"MDR", "MDD", "AIMDD"}:
            basic.update({"Human Blood or Plasma Derivative": "FALSE", "Medicinal Product Device": "FALSE"})
        if basic_over:
            basic.update(basic_over)
        bcode = str(basic["Basic UDI-DI Code"])
        self.repo.upsert_basic(import_id=1, row_number=4, payload=basic,
                               cmr_rows=[], cert_rows=certs or [], version=version)
        udi = _udi_payload(ucode, bcode)
        if profile == "PR":
            for field in ("Single Use Device", "Quantity of Device", "Containing Latex",
                          "Reprocessed Single Use Device", "New Device (IVDR)"):
                del udi[field]
            if market_rows is None:
                market_rows = []
            udi.update({"Additional Description": "Synthetic system description", "Description Language": "en"})
        udi.update({"Market Current Version": "0", "Package Current Version": "0"})
        if udi_over:
            udi.update(udi_over)
        effective_ucode = str(udi["UDI-DI Code"])
        if market_rows is None:
            market_rows = [{"Country Code": "IT", "Originally Placed on Market": "TRUE"}]
        # 自动把 UDI-DI Code 填进所有关联明细行，调用方不用关心实际 code
        def _link(rows):
            return [dict(r, **{"UDI-DI Code": effective_ucode}) for r in (rows or [])]
        self.repo.upsert_udi(import_id=1, row_number=4, payload=udi,
                             market_rows=_link(market_rows), warning_rows=_link(warning_rows),
                             storage_rows=_link(storage_rows),
                             package_rows=_link(package_rows), trade_name_rows=_link(trade_name_rows),
                             clinical_size_rows=_link(clinical_size_rows),
                             annex_xvi_rows=_link(annex_xvi_rows), version=version)
        bid = next(b["id"] for b in self.repo.list_basics(limit=999) if b["basic_code"] == bcode)
        uid = next(u["id"] for u in self.repo.list_udis(limit=999) if u["udi_code"] == effective_ucode)
        if version:
            from local_beta.submission import snapshot
            for scope, item in [("basic", self.repo.get_basic(bid)), ("udi", self.repo.get_udi(uid))]:
                self.repo.record_review(scope, item[scope + "_code"], snapshot(item, scope), "synthetic baseline")
        return bid, uid

    def _xmls(self, service, record_ids):
        result = self.exporter.export(service, record_ids)
        self.assertFalse(result.get("errors"),
                         msg=f"{service} 导出预检报错（fixture 不合法）：{result.get('errors')}")
        fp = result["file_path"]
        if str(fp).endswith(".zip"):
            zf = zipfile.ZipFile(fp)
            return [zf.read(n) for n in zf.namelist() if n.endswith(".xml")]
        return [Path(fp).read_bytes()]

    def _assert_valid(self, service, record_ids, label):
        schema = _schema()
        for xml in self._xmls(service, record_ids):
            doc = ET.fromstring(xml)
            if not schema.validate(doc):
                errs = "\n".join(e.message for e in schema.error_log)
                self.fail(f"[{label}] {service} 未通过官方 XSD：\n{errs}")


class ServiceProfileMatrix(XSDValidationBase):
    """7 service × 5 个结构正确的 profile，全程 XSD 校验。"""

    def test_production_cw019_in_post_and_patch(self):
        _, uid = self._seed("MDR", version="1", warning_rows=[{"Warning Type": "CW019 - Type CF applied part"}])
        for service in ("DEVICE.POST", "UDI_DI.POST", "UDI_DI.PATCH"):
            with self.subTest(service=service):
                doc = ET.fromstring(self._xmls(service, [uid])[0])
                self.assertEqual(doc.get("version"), "3.0.36.2")
                self.assertEqual(doc.xpath("//*[local-name()='warningValue']/text()"), ["CW019"])
                _schema().assertValid(doc)
                doc.set("version", "3.0.36.1")
                self.assertFalse(_schema().validate(doc))

    def test_device_post(self):
        for p in WORKING_PROFILES:
            with self.subTest(profile=p):
                _, uid = self._seed(p)
                self._assert_valid("DEVICE.POST", [uid], f"DEVICE.POST/{p}")

    def test_udi_post(self):
        for p in WORKING_PROFILES:
            with self.subTest(profile=p):
                _, uid = self._seed(p)
                if p in ("MDD", "AIMDD", "IVDD"):
                    self.assertIn("Legacy", str(self.exporter.export("UDI_DI.POST", [uid])["errors"]))
                else:
                    self._assert_valid("UDI_DI.POST", [uid], f"UDI_DI.POST/{p}")

    def test_basic_patch(self):
        for p in WORKING_PROFILES:
            with self.subTest(profile=p):
                bid, _ = self._seed(p, version="1")
                self._assert_valid("Basic_UDI.PATCH", [bid], f"Basic_UDI.PATCH/{p}")

    def test_udi_patch(self):
        for p in WORKING_PROFILES:
            with self.subTest(profile=p):
                _, uid = self._seed(p, version="1")
                self._assert_valid("UDI_DI.PATCH", [uid], f"UDI_DI.PATCH/{p}")

    def test_market_info_put(self):
        for p in WORKING_PROFILES:
            with self.subTest(profile=p):
                _, uid = self._seed(p)
                self._assert_valid("MARKET_INFO.PUT", [uid], f"MARKET_INFO.PUT/{p}")

    def test_package_udi_put(self):
        pkg = [{"Package UDI-DI Code": "16942495390017", "Package Issuing Entity": "GS1", "Quantity per Package": "10"}]
        for p in WORKING_PROFILES:
            with self.subTest(profile=p):
                _, uid = self._seed(p, package_rows=pkg)
                if p in ("MDD", "AIMDD", "IVDD"):
                    self.assertIn("Legacy", str(self.exporter.export("PACKAGE_UDI.PUT", [uid])["errors"]))
                else:
                    self._assert_valid("PACKAGE_UDI.PUT", [uid], f"PACKAGE_UDI.PUT/{p}")

    def test_market_and_package_updates_use_official_put_operation_and_accept_old_aliases(self):
        _, market_uid = self._seed("MDR")
        _, package_uid = self._seed(
            "MDR",
            package_rows=[{
                "Package UDI-DI Code": "16942495390017",
                "Package Issuing Entity": "GS1",
                "Quantity per Package": "10",
            }],
        )
        for requested, uid, expected_service in (
            ("MARKET_INFO.PUT", market_uid, "MARKET_INFO"),
            ("MARKET_INFO.PATCH", market_uid, "MARKET_INFO"),
            ("PACKAGE_UDI.PUT", package_uid, "PACKAGE_UDI"),
            ("PACKAGE_UDI.PATCH", package_uid, "PACKAGE_UDI"),
        ):
            with self.subTest(requested=requested):
                result = self.exporter.export(requested, [uid])
                self.assertFalse(result.get("errors"), result.get("errors"))
                self.assertEqual(result["service_type"], requested.replace(".PATCH", ".PUT"))
                root = ET.fromstring(Path(result["file_path"]).read_bytes())
                recipient = root.xpath("./*[local-name()='recipient']")[0]
                self.assertEqual(
                    recipient.xpath("string(./*[local-name()='service']/*[local-name()='serviceID'])"),
                    expected_service,
                )
                self.assertEqual(
                    recipient.xpath("string(./*[local-name()='service']/*[local-name()='serviceOperation'])"),
                    "PUT",
                )


class LegacyEudamedDIIdentifiers(XSDValidationBase):
    @staticmethod
    def _identifier_pair(node, child_name: str) -> tuple[str, str]:
        identifier = node.xpath(f"./*[local-name()='{child_name}']")[0]
        code = identifier.xpath("./*[local-name()='DICode']/text()")[0]
        issuing_entity = identifier.xpath("./*[local-name()='issuingEntityCode']/text()")[0]
        return code, issuing_entity

    def test_mdd_and_ivdd_assigned_udi_derive_eudamed_di(self):
        cases = [
            ("MDD", "MDEUData", "MDEUDI", "06947145553906"),
            ("IVDD", "IVDEUData", "IVDEUDI", "05012345678903"),
        ]
        for profile, udi_tag, basic_tag, udi_code in cases:
            with self.subTest(profile=profile):
                _, uid = self._seed(
                    profile, version="1",
                    udi_over={
                        "UDI-DI Code": udi_code,
                        "UDI-DI Issuing Entity": "GS1",
                    },
                )
                xml = self._xmls("DEVICE.POST", [uid])[0]
                doc = ET.fromstring(xml)
                self.assertTrue(_schema().validate(doc))

                udi_node = doc.xpath(f"//*[local-name()='{udi_tag}']")[0]
                basic_node = doc.xpath(f"//*[local-name()='{basic_tag}']")[0]

                self.assertEqual(self._identifier_pair(udi_node, "identifier"), (udi_code, "GS1"))
                self.assertEqual(
                    self._identifier_pair(udi_node, "basicUDIIdentifier"),
                    (f"B-{udi_code}", "EUDAMED"),
                )
                self.assertEqual(
                    self._identifier_pair(basic_node, "identifier"),
                    (f"B-{udi_code}", "EUDAMED"),
                )

                refused = self.exporter.export("UDI_DI.POST", [uid])
                self.assertIn("095", str(refused["errors"]))
                self.assertNotIn("file_path", refused)
                udi_patch_xml = self._xmls("UDI_DI.PATCH", [uid])[0]
                udi_patch_doc = ET.fromstring(udi_patch_xml)
                self.assertTrue(_schema().validate(udi_patch_doc))
                udi_patch_node = udi_patch_doc.xpath("//*[local-name()='UDIDIData']")[0]
                self.assertEqual(self._identifier_pair(udi_patch_node, "identifier"), (udi_code, "GS1"))
                self.assertEqual(
                    self._identifier_pair(udi_patch_node, "basicUDIIdentifier"),
                    (f"B-{udi_code}", "EUDAMED"),
                )

    def test_ivdd_eudamed_assigned_b_and_d_identifiers_validate_against_official_xsd(self):
        basic_code = "B-AF-MF-000000245AT"
        udi_code = "D-AF-MF-000000245AT"
        _, uid = self._seed(
            "IVDD",
            basic_over={
                "Basic UDI-DI Code": basic_code,
                "Issuing Entity": "EUDAMED",
            },
            udi_over={
                "UDI-DI Code": udi_code,
                "UDI-DI Issuing Entity": "EUDAMED",
            },
        )

        xml = self._xmls("DEVICE.POST", [uid])[0]
        doc = ET.fromstring(xml)
        self.assertTrue(_schema().validate(doc))
        udi_node = doc.xpath("//*[local-name()='IVDEUData']")[0]
        basic_node = doc.xpath("//*[local-name()='IVDEUDI']")[0]
        self.assertEqual(self._identifier_pair(udi_node, "identifier"), (udi_code, "EUDAMED"))
        self.assertEqual(self._identifier_pair(udi_node, "basicUDIIdentifier"), (basic_code, "EUDAMED"))
        self.assertEqual(self._identifier_pair(basic_node, "identifier"), (basic_code, "EUDAMED"))

    def test_mdd_aimdd_ivdd_generated_eudamed_pair_validates_against_production_xsd(self):
        from local_beta.legacy_identifiers import generate_eudamed_pair
        # The same stored DI cannot switch legislation between cases.
        for profile, udi_tag, basic_tag in [
            ("MDD", "MDEUData", "MDEUDI"),
            ("AIMDD", "MDEUData", "MDEUDI"),
            ("IVDD", "IVDEUData", "IVDEUDI"),
        ]:
            with self.subTest(profile=profile):
                body = {"MDD": "CR0233", "AIMDD": "CR0234", "IVDD": "CR0235"}[profile]
                basic_code, udi_code = generate_eudamed_pair(body)
                _, uid = self._seed(
                    profile,
                    basic_over={
                        "Basic UDI-DI Code": basic_code,
                        "Issuing Entity": "EUDAMED",
                        "Legacy EUDAMED DI": basic_code,
                    },
                    udi_over={
                        "UDI-DI Code": udi_code,
                        "UDI-DI Issuing Entity": "EUDAMED",
                        "Parent Basic UDI-DI": basic_code,
                        "Legacy Has Assigned UDI-DI": "FALSE",
                        "Legacy EUDAMED DI Input": body,
                        "Legacy EUDAMED DI": basic_code,
                        "Legacy EUDAMED ID": udi_code,
                        "Legacy Identifier Method": "generated_from_input",
                    },
                )
                xml = self._xmls("DEVICE.POST", [uid])[0]
                doc = ET.fromstring(xml)
                self.assertTrue(_schema().validate(doc))
                udi_node = doc.xpath(f"//*[local-name()='{udi_tag}']")[0]
                basic_node = doc.xpath(f"//*[local-name()='{basic_tag}']")[0]
                self.assertEqual(self._identifier_pair(udi_node, "identifier"), (udi_code, "EUDAMED"))
                self.assertEqual(self._identifier_pair(udi_node, "basicUDIIdentifier"), (basic_code, "EUDAMED"))
                self.assertEqual(self._identifier_pair(basic_node, "identifier"), (basic_code, "EUDAMED"))

    def test_mdr_and_ivdr_keep_user_basic_udi_identifier(self):
        for profile in ["MDR", "IVDR"]:
            with self.subTest(profile=profile):
                _, uid = self._seed(profile)
                record = self.repo.get_udi(uid)
                xml = self._xmls("DEVICE.POST", [uid])[0]
                doc = ET.fromstring(xml)
                self.assertTrue(_schema().validate(doc))

                basic_node = doc.xpath(f"//*[local-name()='{profile}BasicUDI']")[0]
                udi_node = doc.xpath(f"//*[local-name()='{profile}UDIDIData']")[0]
                expected = (record["basic_code"], "GS1")
                self.assertEqual(self._identifier_pair(basic_node, "identifier"), expected)
                self.assertEqual(self._identifier_pair(udi_node, "basicUDIIdentifier"), expected)
                self.assertNotEqual(record["basic_code"], f"B-{record['udi_code']}")


class FieldVariants(XSDValidationBase):
    """字段变体（结构层）——主要在 MDR 上。"""

    def test_clinical_sizes_three_variants(self):
        clinical = [
            {"Clinical Size Type": "CST1 - Acidity", "Precision": "Range", "Minimum": "1.0", "Maximum": "5.0", "Measure Unit": "MU01 - %"},
            {"Clinical Size Type": "CST999 - OTHER", "Clinical Size Type Description": "custom", "Precision": "Value", "Value": "3.5", "Measure Unit": "MU999 - OTHER", "Measure Unit Description": "cu"},
            {"Clinical Size Type": "CST1 - Acidity", "Precision": "Text", "Text Value": "large"},
        ]
        _, uid = self._seed("MDR", clinical_size_rows=clinical)
        self._assert_valid("DEVICE.POST", [uid], "ClinicalSizes(Range/Value/Text)")

    def test_annex_xvi_multi(self):
        annex = [
            {"Non-Medical Device Type": "CONTACT_LENSES - Contact Lenses"},
            {"Non-Medical Device Type": "EMR - High intensity electromagnetic radiation"},
        ]
        _, uid = self._seed("MDR", annex_xvi_rows=annex)
        self._assert_valid("DEVICE.POST", [uid], "AnnexXVI(multi)")

    def test_device_certificates(self):
        certs = [{"Certificate Type": "MDR_TYPE_EXAMINATION", "Notified Body ID": "1234", "Certificate Number": "C-9", "Expiry Date": "2030-01-01"}]
        _, uid = self._seed("MDR", cert_rows=certs)
        self._assert_valid("DEVICE.POST", [uid], "DeviceCertificates")

    def test_market_multi_country(self):
        market = [
            {"Country Code": "IT", "Originally Placed on Market": "TRUE"},
            {"Country Code": "DE", "Originally Placed on Market": "FALSE"},
            {"Country Code": "FR", "Originally Placed on Market": "FALSE"},
        ]
        _, uid = self._seed("MDR", market_rows=market)
        self._assert_valid("DEVICE.POST", [uid], "Market(multi-country)")
        self._assert_valid("MARKET_INFO.PUT", [uid], "MARKET_INFO.PUT(multi-country)")

    def test_number_of_reuses_variants(self):
        for single, maxr in [("TRUE", ""), ("FALSE", ""), ("FALSE", "5")]:
            with self.subTest(single=single, maxr=maxr):
                _, uid = self._seed("MDR", udi_over={"Single Use Device": single, "Max Number of Reuses": maxr})
                self._assert_valid("DEVICE.POST", [uid], f"reuses(single={single},max={maxr})")

    def test_additional_information_url_exports_but_legacy_eifu_does_not(self):
        _, legacy_uid = self._seed("MDR", udi_over={"eIFU URL": "https://example.com/legacy-eifu"})
        legacy_xml = self._xmls("DEVICE.POST", [legacy_uid])[0]
        self.assertNotIn(b"legacy-eifu", legacy_xml)
        self.assertNotIn(b"<udidi:website", legacy_xml)
        self.assertTrue(_schema().validate(ET.fromstring(legacy_xml)))

        _, additional_uid = self._seed("MDR", udi_over={"Additional Information URL": "https://example.com/additional-info"})
        additional_xml = self._xmls("DEVICE.POST", [additional_uid])[0]
        self.assertIn(b"https://example.com/additional-info", additional_xml)
        self.assertTrue(_schema().validate(ET.fromstring(additional_xml)))

    def test_device_marking_and_base_quantity_order_for_regulation_devices(self):
        clinical = [
            {"Clinical Size Type": "CST1 - Acidity", "Precision": "Value", "Value": "3.5", "Measure Unit": "MU01 - %"},
        ]
        annex = [{"Non-Medical Device Type": "CONTACT_LENSES - Contact Lenses"}]
        market = [
            {"Country Code": "IT", "Originally Placed on Market": "TRUE"},
            {"Country Code": "DE", "Originally Placed on Market": "FALSE"},
        ]
        common = {
            "Quantity of Device": "5",
            "Direct Marking": "TRUE",
            "DM DI Same as UDI-DI": "TRUE",
            "Trade Name Applicable": "TRUE",
            "Trade Name": "Direct marked test device",
            "Trade Name Language": "en",
        }
        for profile in ["MDR", "IVDR"]:
            with self.subTest(profile=profile):
                _, uid = self._seed(
                    profile,
                    market_rows=market,
                    clinical_size_rows=clinical if profile == "MDR" else None,
                    annex_xvi_rows=annex if profile == "MDR" else None,
                    udi_over=common,
                    warning_rows=[{"Warning Type": "CW001 - Biological risk"}],
                    storage_rows=[{"Storage Condition Type": "SHC001 - Keep dry"}],
                )
                self._assert_valid("DEVICE.POST", [uid], f"{profile}(deviceMarking+baseQuantity)")

    def test_legacy_profiles_tolerate_maximal_applicable_fields(self):
        package_rows = [{
            "Package UDI-DI Code": "16942495390017",
            "Package Issuing Entity": "GS1",
            "Quantity per Package": "10",
        }]
        common = {
            "Quantity of Device": "5",
            "Secondary UDI-DI Code": "26942495390014",
            "Secondary Issuing Entity": "GS1",
            "Direct Marking": "TRUE",
            "DM DI Same as UDI-DI": "FALSE",
            "DM DI Code": "36942495390011",
            "DM Issuing Entity": "GS1",
            "Unit of Use DI Code": "46942495390018",
            "Unit of Use Issuing Entity": "GS1",
            "PI Lot/Batch Number": "TRUE",
            "PI Expiration Date": "TRUE",
            "Trade Name Applicable": "TRUE",
            "Trade Name": "Legacy maximal device",
            "Trade Name Language": "en",
        }
        for profile in ["MDD", "AIMDD", "IVDD"]:
            with self.subTest(profile=profile):
                _, uid = self._seed(
                    profile,
                    package_rows=package_rows,
                    udi_over=common,
                    warning_rows=[{"Warning Type": "CW001 - Biological risk"}],
                    storage_rows=[{"Storage Condition Type": "SHC001 - Keep dry"}],
                )
                from local_beta.submission import confirm_snapshot
                self.assertIn("089", str(self.exporter.export("DEVICE.POST", [uid])["errors"]))
                confirm_snapshot(self.repo, "exclude", self.repo.get_udi(uid), "reviewed synthetic exclusions")
                self._assert_valid("DEVICE.POST", [uid], f"{profile}(maximal-applicable)")
                doc = ET.fromstring(self._xmls("DEVICE.POST", [uid])[0])
                self.assertFalse(doc.xpath('//*[local-name()="packages" or local-name()="deviceMarking"]'))

    def test_legacy_profiles_do_not_export_production_identifier(self):
        for profile in ["MDD", "AIMDD", "IVDD"]:
            with self.subTest(profile=profile):
                _, uid = self._seed(
                    profile,
                    udi_over={
                        "PI Lot/Batch Number": "TRUE",
                        "PI Expiration Date": "TRUE",
                        "PI Manufacturing Date": "TRUE",
                        "PI Serial Number": "TRUE",
                        "PI Software Identification": "TRUE",
                    },
                )
                xml = self._xmls("DEVICE.POST", [uid])[0]
                self.assertNotIn(b"productionIdentifier", xml)


class NegativePreflight(XSDValidationBase):
    """非法输入应被预检拦下（拦截逻辑不退化）。"""

    def test_invalid_reuses_blocks(self):
        _, uid = self._seed("MDR", udi_over={"Single Use Device": "FALSE", "Max Number of Reuses": "abc"})
        result = self.exporter.validate("DEVICE.POST", [uid])
        self.assertTrue(any("Reuses" in e for e in result["errors"]))

    def test_two_originally_placed_blocks(self):
        market = [
            {"Country Code": "IT", "Originally Placed on Market": "TRUE"},
            {"Country Code": "DE", "Originally Placed on Market": "TRUE"},
        ]
        _, uid = self._seed("MDR", market_rows=market)
        result = self.exporter.validate("DEVICE.POST", [uid])
        self.assertTrue(any("Originally Placed" in e or "TRUE" in e for e in result["errors"]))

    def test_pr_device_only_fields_block_export(self):
        _, uid = self._seed(
            "PR",
            udi_over={
                "Quantity of Device": "5",
                "Direct Marking": "TRUE",
                "DM DI Same as UDI-DI": "TRUE",
                "Single Use Device": "TRUE",
                "Containing Latex": "TRUE",
            },
        )
        result = self.exporter.validate("DEVICE.POST", [uid])
        self.assertTrue(any("PRUDIDIDataType" in error and "Containing Latex" in error for error in result["errors"]))

    def test_legacy_system_without_registration_category_blocks(self):
        _, uid = self._seed("MDD", basic_over={"Device Type": "System"})
        result = self.exporter.validate("DEVICE.POST", [uid])
        self.assertTrue(any("待确认" in error for error in result["errors"]))

    def test_invalid_notified_body_id_warns_before_xsd_rejection(self):
        certs = [{"Certificate Type": "MDR_TYPE_EXAMINATION", "Notified Body ID": "CN-NB-000000001"}]
        _, uid = self._seed("MDR", cert_rows=certs)
        result = self.exporter.validate("DEVICE.POST", [uid])
        self.assertFalse(result["errors"])
        self.assertTrue(any("NANDO ID" in warning and "4 位数字" in warning for warning in result["warnings"]))


class SystemProcedurePackProfile(XSDValidationBase):
    """System / Procedure Pack（PR）应输出官方 PRUDIDIDataType 允许的字段。"""

    def test_pr_device_post_is_valid(self):
        _, uid = self._seed("PR")
        self._assert_valid("DEVICE.POST", [uid], "DEVICE.POST/PR")

    def test_pr_udi_post_is_valid(self):
        _, uid = self._seed("PR")
        self._assert_valid("UDI_DI.POST", [uid], "UDI_DI.POST/PR")

    def test_pr_udi_patch_is_valid(self):
        _, uid = self._seed("PR", version="1")
        self._assert_valid("UDI_DI.PATCH", [uid], "UDI_DI.PATCH/PR")

    def test_pr_basic_patch_is_valid(self):
        basic_id, _ = self._seed("PR", version="1")
        self._assert_valid("Basic_UDI.PATCH", [basic_id], "Basic_UDI.PATCH/PR")

    def test_pr_package_put_is_valid(self):
        _, uid = self._seed(
            "PR",
            package_rows=[{
                "Package UDI-DI Code": "16942495390017",
                "Package Issuing Entity": "GS1",
                "Quantity per Package": "10",
            }],
        )
        self._assert_valid("PACKAGE_UDI.PUT", [uid], "PACKAGE_UDI.PUT/PR")


if __name__ == "__main__":
    unittest.main()

class OriginalManufacturerTests(XSDValidationBase):
    def test_original_manufacturer_service_and_registration(self):
        variants = [
            {"Product Designer SRN": "DE-MF-000000002"},
            {"Product Designer Organisation Name": "Original & Manufacturer", "Product Designer Email": "qa@example.org", "Original Manufacturer Registration": "ORGANISATION", "Original Manufacturer Current Version": "1", "Product Designer Country": "CN", "Product Designer Post Code": "200000", "Product Designer City": "Shanghai", "Product Designer Street": "Example", "Product Designer Street Number": "12"},
        ]
        for profile in WORKING_PROFILES:
            for values in variants:
                _, uid = self._seed(profile, version="1", udi_over=values)
                for service in ("DEVICE.POST", "UDI_DI.POST", "UDI_DI.PATCH", "PRODUCT_DESIGNER.PUT"):
                    with self.subTest(profile=profile, service=service, values=values):
                        if ((service == "UDI_DI.POST" and profile in ("MDD","AIMDD","IVDD")) or
                                (service == "PRODUCT_DESIGNER.PUT" and "Product Designer SRN" in values)):
                            self.assertTrue(self.exporter.export(service, [uid])["errors"])
                            continue
                        self._assert_valid(service, [uid], "original manufacturer")
                        doc = ET.fromstring(self._xmls(service, [uid])[0])
                        self.assertEqual(len(doc.xpath('//*[local-name()="productDesignerActor"]')), int(service != "UDI_DI.PATCH"))
                        if "Product Designer Email" in values and service != "UDI_DI.PATCH":
                            self.assertEqual(doc.xpath('//*[local-name()="organizationName"]/*[local-name()="language"]/text()'), ["ANY"])
                            self.assertEqual(doc.xpath('//*[local-name()="eMail"]/text()'), ["qa@example.org"])
                            self.assertEqual(doc.xpath('//*[local-name()="public"]/text()'), ["true"])
                        if service == "PRODUCT_DESIGNER.PUT":
                            self.assertEqual(doc.xpath('//*[local-name()="recipient"]//*[local-name()="serviceOperation"]/text()'), ["PUT"])

    def test_original_manufacturer_invalid_inputs_are_blocked(self):
        variants = [{}, {"Product Designer ID": "internal-42"},
                    {"Product Designer SRN": "bad"},
                    {"Product Designer SRN": "DE-MF-000000002", "Product Designer Organisation Name": "Conflict"},
                    {"Product Designer Organisation Name": "Org", "Product Designer Country": "CN"},
                    {"Product Designer Organisation Name": "Org", "Product Designer Country": "XX", "Product Designer Post Code": "1"}]
        for values in variants:
            _, uid = self._seed("MDR", udi_over=values)
            self.assertTrue(self.exporter.validate("PRODUCT_DESIGNER.PUT", [uid])["errors"], values)

    def test_original_manufacturer_pr_is_blocked(self):
        _, uid = self._seed("PR", udi_over={"Product Designer SRN": "DE-MF-000000002"})
        for service in ("DEVICE.POST", "PRODUCT_DESIGNER.PUT"):
            self.assertTrue(self.exporter.validate(service, [uid])["errors"])

    def test_template_import_preserves_original_manufacturer_and_cw019(self):
        from unittest.mock import patch
        import openpyxl
        from local_beta.importer import WorkbookImporter
        from local_beta.template_schema import ENTRY_SHEETS, RELATED_SHEETS, columns_for_entry_sheet
        values = {"Nomenclature Code": "W0101", "Product Designer Organisation Name": "Factory <A>", "Product Designer Email": "qa@example.org", "Original Manufacturer Registration": "ORGANISATION", "Original Manufacturer Current Version": "1", "Product Designer Country": "CN", "Product Designer Post Code": "200000", "Product Designer City": "Shanghai"}
        _, uid = self._seed("MDR", udi_over=values)
        item = self.repo.get_udis_by_ids([uid])[0]
        basic = self.repo.get_basic_by_code(item["basic_code"])["payload"]
        for filename in (constants.TEMPLATE_FILENAME, constants.TEMPLATE_EN_FILENAME):
            wb = openpyxl.load_workbook(constants.ROOT_DIR / filename)
            for sheet in list(ENTRY_SHEETS) + list(RELATED_SHEETS):
                ws = wb[sheet]
                for row in ws.iter_rows(min_row=4):
                    for cell in row:
                        cell.value = None
            ws = wb["MDR"]
            for col, spec in enumerate(columns_for_entry_sheet("MDR"), 1):
                source = basic if spec["entity"] == "basic" else item["payload"]
                ws.cell(4, col).value = source.get(spec["field"])
            market = wb["Market Info"]
            for col, spec in enumerate(RELATED_SHEETS["Market Info"]["columns"], 1):
                market.cell(4, col).value = item["market_rows"][0].get(spec["field"])
            warning = wb["Critical Warnings"]
            enum_sheet = wb["Enumerations"]
            warning_col = next(c.column for c in enum_sheet[1] if c.value == "critical_warning")
            choice = next(c for c in enum_sheet.iter_cols(min_col=warning_col, max_col=warning_col))[1:]
            selected = next(c.value for c in choice if str(c.value).startswith("CW019 - "))
            self.assertEqual(selected, "CW019 - Type CF applied part")
            warning.cell(4, 2).value = item["udi_code"]
            warning.cell(4, 3).value = selected
            path = self.tmp / filename
            wb.save(path)
            imported = Repository(db_path=self.tmp / (filename + ".db"))
            with patch("local_beta.importer.EXPORT_DIR", self.tmp):
                result = WorkbookImporter(imported).import_workbook(path)
            self.assertFalse(result["validation"]["errors"], result["validation"]["errors"])
            records = imported.list_udis(limit=999)
            self.assertEqual(len(records), 1, result)
            row = imported.get_udis_by_ids([records[0]["id"]])[0]
            self.assertEqual(row["warning_rows"][0]["Warning Type"], "CW019")
            for field, value in values.items():
                self.assertEqual(row["payload"].get(field), value, (filename, field))
            output = BetaXMLExporter(imported).export("PRODUCT_DESIGNER.PUT", [row["id"]])
            self.assertFalse(output["errors"])
            doc = ET.parse(output["file_path"])
            self.assertTrue(_schema().validate(doc), _schema().error_log)
