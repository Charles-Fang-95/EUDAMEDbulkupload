"""Offline regression cases. Synthetic data only."""
import contextlib
import io
from pathlib import Path
from unittest.mock import patch

from local_beta import submission as rules, views
from local_beta.importer import WorkbookImporter
from local_beta.template_schema import columns_for_entry_sheet, RELATED_SHEETS
from local_beta.storage import Repository
from openpyxl import Workbook
from test_xsd_validation import XSDValidationBase, ET, _schema


class SubmissionSafety(XSDValidationBase):
    def xml(self, uid, service="DEVICE.POST"):
        doc = ET.fromstring(self._xmls(service, [uid])[0])
        _schema().assertValid(doc)
        return doc

    def blocked(self, uid, reason, service="DEVICE.POST"):
        for run in (self.exporter.validate, self.exporter.export):
            result = run(service, [uid])
            self.assertIn(reason, str(result["errors"]))
            self.assertNotIn("file_path", result)

    def set_substances(self, uid, rows):
        u = self.repo.get_udi(uid)
        self.repo.update_udi(uid, u["payload"], u["market_rows"], [], [], [], [], [], [],
                             u["version"], u["state"], "", substance_rows=rows)

    def test_declarations_four_combinations_and_both_directions(self):
        for law in ("MDR", "MDD", "AIMDD"):
            for blood, medicine in ((True,True),(True,False),(False,True),(False,False)):
                with self.subTest(law=law, blood=blood, medicine=medicine):
                    _, uid = self._seed(law, basic_over={rules.HUMAN: blood, rules.MEDICINE: medicine})
                    rows = [{"Substance Type":kind, "Language":"en", "Substance Name":kind}
                            for flag,kind in ((blood,rules.BLOOD),(medicine,rules.DRUG)) if flag]
                    self.set_substances(uid, rows)
                    doc = self.xml(uid)
                    for tag, flag in (("humanProductCheck",blood), ("medicinalProductCheck",medicine)):
                        self.assertEqual(doc.findtext(".//{*}"+tag), str(flag).lower())
                    self.assertEqual(len(doc.findall(".//{*}substance")), len(rows))
                    for kind, rule in ((rules.BLOOD,"085"),(rules.DRUG,"084")):
                        opposite = [r for r in rows if r["Substance Type"] != kind]
                        if opposite == rows:
                            opposite.append({"Substance Type":kind,"Language":"en","Substance Name":"other"})
                        self.set_substances(uid, opposite)
                        self.blocked(uid, rule)

    def test_substance_language_and_grouping(self):
        _, uid = self._seed("MDR")
        for kind in sorted(rules.RESTRICTED):
            row = {"Substance Type":kind, "Language":"ANY", "Substance Name":"One", "Substance Group":"1"}
            for key in ("CAS Code","EC Code"):
                one = dict(row, **{key:"50-00-0" if key == "CAS Code" else "200-001-8"})
                self.set_substances(uid, [one])
                doc = self.xml(uid)
                self.assertEqual(len(doc.findall(".//{*}substance")), 1)
                self.assertEqual(doc.findall(".//{*}substance//{*}language"), [])
                self.set_substances(uid, [one,dict(one, Language="fr")])
                self.blocked(uid,"094")
                self.set_substances(uid, [one,dict(one, Language="fr", **{"Substance Group": "2"})])
                self.blocked(uid,"094")
                self.set_substances(uid, [dict(one, **{key:"1"*13})])
                self.blocked(uid,"CAS")
            self.set_substances(uid, [row])
            self.blocked(uid,"094")
            self.set_substances(uid, [dict(row,Language="en"),dict(row,Language="de")])
            self.assertEqual(len(self.xml(uid).findall(".//{*}substance//{*}name")),2)
        for field, kind, _ in rules.FLAGS:
            _, other = self._seed("MDR", basic_over={field:True})
            drug = {"Substance Type":kind, "Language":"ANY", "Substance Name":"drug"}
            self.set_substances(other,[drug])
            self.blocked(other,"090")
            self.set_substances(other,[dict(drug,Language="en", **{"EC Code":"12"})])
            self.blocked(other,"CAS")

    def test_certificate_calendar_day_on_existing_records(self):
        cert = {"Certificate Type":"MDD_III", "Notified Body ID":"1234"}
        for expiry in ("2026-02-31", "2025-02-29", "2026-2-01", "20260201", "0000-01-01", "2026-13-01"):
            bid, uid = self._seed("MDD", version="1", cert_rows=[dict(cert, **{"Expiry Date":expiry})])
            self.blocked(uid, "Expiry Date", "DEVICE.POST")
            self.blocked(bid, "Expiry Date", "Basic_UDI.PATCH")
        for expiry in ("2028-02-29", ""):
            bid, uid = self._seed("MDD", version="1", cert_rows=[dict(cert, **{"Expiry Date":expiry})])
            for ident, service in ((uid, "DEVICE.POST"), (bid, "Basic_UDI.PATCH")):
                doc = self.xml(ident, service)
                self.assertEqual(doc.findtext(".//{*}expiryDate"), expiry or None)

    def test_046_by_status_and_actual_service(self):
        for law in ("MDR","IVDR","MDD","AIMDD","IVDD"):
            for correct in (False,True):
                _, uid = self._seed(law, version="1")
                u = self.repo.get_udi(uid)
                self.assertEqual(u["payload"]["Device Status"], "On the EU market")
                data = dict(u["payload"], **{"Device Status":"No longer placed on the EU market",
                                              "Correct First Market":correct, "Registered Market Countries":"IT"})
                self.repo.update_udi(uid,data,u["market_rows"],[],[],[],[],[],[],"1","registered","")
                if correct:
                    self.blocked(uid,"046","UDI_DI.PATCH")
                else:
                    for svc in ["UDI_DI.PATCH","DEVICE.POST"] + (["UDI_DI.POST"] if law in ("MDR","IVDR") else []):
                        doc = self.xml(uid,svc)
                        self.assertIsNone(doc.find(".//{*}marketInfos"))
                        self.assertEqual(doc.findtext(".//{*}status/{*}code"), "NO_LONGER_PLACED_ON_THE_MARKET")
                self.assertEqual(self.repo.get_udi(uid)["market_rows"], u["market_rows"])
        _, uid = self._seed("MDR",udi_over={"Device Status":"Not intended for the EU market"})
        for svc in ("DEVICE.POST","UDI_DI.POST"):
            self.assertIsNone(self.xml(uid,svc).find(".//{*}marketInfos"))

    def test_046_distinguishes_packaging_from_udi_status(self):
        package = {"Package UDI-DI Code":"16942495390017", "Package Issuing Entity":"GS1",
                   "Quantity per Package":"10"}
        for status in ("On the EU market", "No longer placed on the EU market"):
            _, uid = self._seed("MDR", package_rows=[package], udi_over={"Device Status":status})
            for service in ("DEVICE.POST", "UDI_DI.POST"):
                doc = self.xml(uid, service)
                self.assertIsNotNone(doc.find(".//{*}package/{*}status"))
                self.assertEqual(len(doc.findall(".//{*}marketInfos")), int(status == "On the EU market"))

    def test_mixed_patch_first_market_alias_and_046(self):
        for registered in ("GR","EL"):
            _, a = self._seed("MDR",version="1",market_rows=[{"Country Code":"GR","Originally Placed on Market":"TRUE"}],
                              udi_over={"Correct First Market":True,"Registered Market Countries":registered})
            _, b = self._seed("MDR",version="1",udi_over={"Device Status":"No longer placed on the EU market"})
            doc = ET.fromstring(self._xmls("UDI_DI.PATCH",[b,a])[0])
            _schema().assertValid(doc)
            countries = {n.findtext("{*}status/{*}code"):n.findtext("{*}marketInfos/{*}marketInfo/{*}country")
                         for n in doc.iter() if n.find("{*}status") is not None}
            self.assertEqual(countries, {"ON_THE_MARKET":"EL","NO_LONGER_PLACED_ON_THE_MARKET":None})

    def test_duplicate_other_language_by_property_and_udi(self):
        for key, field, code, text in (("warning_rows","Warning Type","CW999","Comment"),
                                        ("storage_rows","Storage Condition Type","SHC099","Description")):
            first = {field:code, text:"One", "Language":"en"}
            _, uid = self._seed("MDR", **{key:[first,dict(first,Language="EN")]})
            self.blocked(uid,"091")
            _, uid = self._seed("MDR", **{key:[first,dict(first,Language="fr")]})
            self.assertEqual(len(self.xml(uid).findall(".//{*}comments//{*}language")), 2)

    def test_registered_parent_requires_verified_baseline_even_after_status_change(self):
        bid, uid = self._seed("MDR")
        b = self.repo.get_basic(bid)
        for state in ("registered", "draft"):
            self.repo.update_basic(bid,b["payload"],[],[],"1",state,"")
            self.blocked(uid,"Verify registered Basic","UDI_DI.POST")
        rules.confirm_snapshot(self.repo,"basic",self.repo.get_basic(bid),"RA / register")
        self.xml(uid, "UDI_DI.POST")

    def test_aimdd_requires_individual_155_review(self):
        bid,_ = self._seed("AIMDD",basic_over={rules.HUMAN:"","Implantable":True})
        b,_,high,digest = next(rules.pending_declarations(self.repo))
        self.assertTrue(high)
        with self.assertRaises(ValueError):
            rules.confirm_absence(self.repo,[digest],"RA")
        self.assertEqual(self.repo.get_basic(bid)["payload"][rules.HUMAN],"")

    def test_correction_requires_separate_evidence_and_preserves_prior(self):
        bid, uid = self._seed("MDR", version="10")
        for scope, ident, get in (("basic",bid,self.repo.get_basic),("udi",uid,self.repo.get_udi)):
            record = get(ident)
            code = record[scope + "_code"]
            if scope == "basic":
                record["payload"]["Risk Class"] = "Class IIb"
                self.repo.update_basic(ident,record["payload"],[],[],"2","registered","")
            else:
                self.repo.update_udi(ident,record["payload"],record["market_rows"],[],[],[],[],[],[],"2","registered","")
            item = rules.review_context(self.repo,get(ident),scope)
            revision = rules.review_revision(item,scope)
            with self.assertRaises(ValueError):
                rules.confirm_snapshot(self.repo,scope,item,"ordinary")
            for rev,source,reason,typed,ack in [(revision,"","typo",code,True),(revision,"RA"," ",code,True),
                                              (revision,"RA","typo","bad",True),(revision,"RA","typo",code,False),
                                              ("expired","RA","typo",code,True)]:
                with self.assertRaises(ValueError):
                    rules.correct_baseline(self.repo,scope,ident,rev,source,reason,typed,ack)
            self.assertEqual(self.repo.review(scope,code)["version"],"10")
            rules.correct_baseline(self.repo,scope,ident,revision,"RA / register","typo",code,True)
            audit = self.repo.review("correction_"+scope,code)
            self.assertEqual((audit["previous"]["version"],audit["corrected"]["version"]),("10","2"))
            with self.assertRaises(ValueError):
                rules.correct_baseline(self.repo,scope,ident,revision,"RA / register","typo",code,True)
            self.xml(ident,"Basic_UDI.PATCH" if scope=="basic" else "UDI_DI.PATCH")

    def test_comment_languages(self):
        for warning, storage, language in (("CW001", "SHC001", "ANY"), ("CW999", "SHC099", "ANY"),
                                            ("CW999", "SHC099", "en")):
            _, uid = self._seed("MDR", warning_rows=[{"Warning Type": warning, "Comment":"test", "Language":language}],
                                storage_rows=[{"Storage Condition Type": storage, "Description":"test", "Language":language}])
            if warning == "CW999" and language == "ANY":
                self.blocked(uid, warning)
                self.blocked(uid, storage)
                continue
            doc = self.xml(uid)
            self.assertEqual(len(doc.findall(".//{*}comments")), 2)
            self.assertEqual([x.text for x in doc.findall(".//{*}comments//{*}language")],
                             ["EN", "EN"] if warning == "CW999" else [])

    def test_model_only_and_boolean_rules(self):
        _, uid = self._seed("MDR", basic_over={"Device Name/Model":"", "Device Model":"Model B","Active Device":"Y"})
        doc = self.xml(uid)
        self.assertEqual(doc.findtext(".//{*}model"), "Model B")
        self.assertEqual(doc.findtext(".//{*}active"), "true")
        for basic, udi, code in [
                ({"Device Name/Model":""}, {}, "066"), ({"Risk Class":"Class B"}, {}, "Risk Class"),
                ({"Risk Class":"Class I","Implantable":True}, {}, "00183"),
                ({"Implantable":True,"Reusable Surgical Instrument":True}, {}, "00184"),
                ({"Device Type":"System","Registration Entity Type":"Device","Special Device Type":"MDR_SOFTWARE"}, {}, "00186"),
                ({}, {"PI Software Identification":"Y"}, "104"),
                ({rules.HUMAN:"maybe"}, {}, "boolean"),
                ({rules.HISTORIC_MEDICINE:"TRUE"}, {}, "158")]:
            _, uid = self._seed("MDR",basic_over=basic,udi_over=udi)
            self.blocked(uid, code)

    def test_legacy_status_exclusions_and_alias(self):
        for profile in ("MDD","IVDD","AIMDD"):
            _, uid = self._seed(profile,udi_over={"Device Status":"Not intended for the EU market"})
            self.blocked(uid,"458")
            _, uid = self._seed(profile,version="1",udi_over={"Direct Marking":"TRUE","DM DI Same as UDI-DI":"TRUE"})
            self.blocked(uid,"089")
            self.blocked(uid,"Legacy","PACKAGE_UDI.PATCH")
            self.blocked(uid,"Legacy","UDI_DI.POST")
            rules.confirm_snapshot(self.repo, "exclude", self.repo.get_udi(uid), "test")
            for service in ("DEVICE.POST","UDI_DI.PATCH"):
                self.assertIsNone(self.xml(uid,service).find(".//{*}deviceMarking"))
            self.set_substances(uid,[{"Substance Type":"CMR 1B","Substance Name":"new","Language":"en"}])
            self.blocked(uid,"089")

    def test_legacy_mixed_substances_keep_blood(self):
        _, uid = self._seed("MDD", basic_over={rules.HUMAN:True})
        self.set_substances(uid,[{"Substance Type":kind,"Substance Name":kind,"Language":"en"}
                                 for kind in [rules.BLOOD,*sorted(rules.RESTRICTED)]])
        rules.confirm_snapshot(self.repo, "exclude", self.repo.get_udi(uid), "test")
        doc = self.xml(uid)
        self.assertEqual([s.findtext("{*}type") for s in doc.findall(".//{*}substance")],["HUMAN_PRODUCT_SUBSTANCE"])
        self.assertEqual(len(self.repo.get_udi(uid)["substance_rows"]),4)

    def test_first_and_later_collections_and_patch(self):
        packages = [{"Package UDI-DI Code":code,"Package Issuing Entity":"GS1","Quantity per Package":"5",
                     "Contains DI Code":child} for code,child in (("P1",""),("P2","P1"))]
        for version in ("0","2"):
            _, uid = self._seed("MDR", version="3",package_rows=packages,udi_over={
                "Market Current Version":version, "Package Current Version":version,
                "Registered Package Quantities":"P1=5" if version=="2" else "",
                "Product Designer SRN":"DE-MF-000000002"})
            with self.repo.connect() as conn:
                conn.execute("UPDATE udi_records SET state='registered' WHERE id=?",(uid,))
            for svc,tag in (("MARKET_INFO.PUT","marketInfos"),("PACKAGE_UDI.PUT","packages")):
                doc = self.xml(uid,svc)
                self.assertEqual(doc.findtext(".//{*}"+tag+"/{*}version"),str(int(version)+1))
                self.assertEqual(self.repo.get_udi(uid)["state"], "registered")
                if tag == "packages":
                    self.assertEqual([x.text for x in doc.findall(".//{*}child/{*}DICode")],
                                     ["P1",self.repo.get_udi(uid)["udi_code"]])
                else:
                    self.assertEqual(doc.findtext(".//{*}deviceCriterion"), "STANDARD")
            doc = self.xml(uid,"UDI_DI.PATCH")
            for tag in ("marketInfos","packages","productDesignerActor"):
                self.assertIsNone(doc.find(".//{*}"+tag))
        _, uid = self._seed("MDR", package_rows=packages,udi_over={
            "Package Current Version":"3","Registered Package Quantities":"P1=10"})
        self.blocked(uid,"00239","PACKAGE_UDI.PUT")

    def test_market_correction_and_patch_status(self):
        for country in ("IT","DE"):
            _, uid = self._seed("MDR",version="2",udi_over={"Correct First Market":True,"Registered Market Countries":country})
            if country == "IT":
                self.assertEqual(self.xml(uid,"UDI_DI.PATCH").findtext(".//{*}marketInfo/{*}country"),"IT")
            else:
                self.blocked(uid,"103","UDI_DI.PATCH")
        _, uid = self._seed("MDR",version="1",udi_over={"Device Status":"Not intended for the EU market"})
        self.xml(uid)
        self.blocked(uid,"073","UDI_DI.PATCH")
        _, uid = self._seed("MDR",udi_over={"Product Designer SRN":"DE-MF-000000001"})
        self.blocked(uid,"724")

    def test_registered_basic_cannot_drift_in_udi_submission(self):
        bid, uid = self._seed("MDR", version="2")
        record = self.repo.get_basic(bid)
        data = dict(record["payload"], **{rules.HUMAN: "TRUE"})
        self.repo.update_basic(bid, data, [], record["cert_rows"], "2", "registered", "")
        self.set_substances(uid, [{"Substance Type":rules.BLOOD, "Language":"en", "Substance Name":"B"}])
        for svc in ("UDI_DI.POST", "UDI_DI.PATCH"):
            self.blocked(uid, "Registered Basic mismatch", svc)

    def test_manual_baseline_is_not_export_or_mutable_draft(self):
        bid, uid = self._seed("MDR",version="2")
        with self.repo.connect() as db:
            db.execute("DELETE FROM reviews")
        self.xml(uid)
        for scope, ident, svc in (("basic",bid,"Basic_UDI.PATCH"), ("udi",uid,"UDI_DI.PATCH")):
            self.blocked(ident,"Verify",svc)
            record = (self.repo.get_basic if scope=="basic" else self.repo.get_udi)(ident)
            rules.confirm_snapshot(self.repo, scope, record, "synthetic RA / registration 2")
            self.xml(ident,svc)
        basic = self.repo.get_basic(bid)
        basic["payload"]["Risk Class"] = "Class III"
        self.repo.update_basic(bid,basic["payload"],[],[],"2","registered","")
        self.blocked(bid,"033","Basic_UDI.PATCH")
        with self.assertRaises(ValueError):
            rules.confirm_snapshot(self.repo,"basic",self.repo.get_basic(bid),"attempt")

    def test_155_guard_and_html(self):
        for basic in ({},{"Risk Class":"Class III"},{"Presence of Human Tissues":"TRUE"},
                      {rules.MEDICINE:"TRUE"},{"Administer Medicine":"TRUE"}):
            bid, _ = self._seed("MDR",basic_over={**basic,rules.HUMAN:""})
        candidates = list(rules.pending_declarations(self.repo))
        self.assertEqual(sum(high for _,_,high,_ in candidates),4)
        self.assertNotIn('name="cmr_json"',views.basic_detail(self.repo.get_basic(bid)))
        with self.assertRaises(ValueError):
            rules.confirm_absence(self.repo,[r[-1] for r in candidates],"test")
        self.assertEqual(len(list(rules.pending_declarations(self.repo))),5)
        rules.confirm_absence(self.repo,[r[-1] for r in candidates if not r[2]],"test")
        self.assertEqual(len(list(rules.pending_declarations(self.repo))),4)

    def test_failure_does_not_publish_partial_output(self):
        _, uid = self._seed("MDR")
        with patch.object(self.repo,"mark_records_xml_generated",side_effect=OSError("synthetic fault")):
            with self.assertRaises(OSError):
                self.exporter.export("DEVICE.POST",[uid])
        self.assertEqual(self.repo.recent_exports(),[])
        self.assertEqual(list((self.tmp/"exports").iterdir()),[])

    def test_failure_after_first_file_rolls_back_entire_job(self):
        _, first = self._seed("MDR")
        _, second = self._seed("IVDR", basic_over={"Manufacturer SRN":"NL-MF-000000002"})
        original = Path.replace
        moved = []

        def interrupt(source, dest):
            if moved:
                raise OSError("interrupted replace")
            moved.append(dest)
            return original(source, dest)

        with patch.object(Path, "replace", interrupt):
            with self.assertRaises(OSError):
                self.exporter.export("DEVICE.POST", [first, second])
        self.assertEqual(len(moved), 1)
        self.assertEqual(list((self.tmp / "exports").iterdir()), [])
        self.assertEqual(self.repo.recent_exports(), [])
        self.assertEqual(self.repo.get_udi(first)["state"], "draft")

    def test_numbered_substances_across_udi_services(self):
        for version in ("1", "2"):
            _, uid = self._seed("MDR", version=version)
            self.set_substances(uid, [{"Substance Type":kind, "CAS Code":"50-00-0", "EC Code":"200-001-8",
                                       "Language":"ANY", "Substance Name":kind}
                                      for kind in ("CMR 1A", "Endocrine Disrupting")])
            for service in ("DEVICE.POST", "UDI_DI.POST", "UDI_DI.PATCH"):
                doc = self.xml(uid, service)
                for tag in ("CASCode", "ECCode"):
                    self.assertEqual(len(doc.findall(".//{*}substance//{*}" + tag)), 2)
                self.assertFalse(doc.findall(".//{*}substance//{*}language"))

    def test_legacy_clinical_notice_and_market_criterion(self):
        for profile in ("MDD", "AIMDD", "IVDD"):
            _, uid = self._seed(profile, clinical_size_rows=[{"Clinical Size Type":"1"}])
            self.assertIn("Not supported by this tool", str(self.exporter.validate("DEVICE.POST", [uid])["warnings"]))
            self.assertEqual(self.xml(uid, "MARKET_INFO.PUT").findtext(".//{*}deviceCriterion"), "LEGACY")

    def test_organisation_mode_version_and_state(self):
        values = {"Product Designer Organisation Name":"Org", "Product Designer Email":"qa@example.org",
                  "Original Manufacturer Current Version":"3", "Product Designer Country":"DE",
                  "Product Designer City":"Berlin", "Product Designer Post Code":"12345"}
        for mode in ("SRN", "", "ORGANISATION"):
            _, uid = self._seed("MDR", udi_over=dict(values, **{"Original Manufacturer Registration":mode}))
            with self.repo.connect() as db:
                db.execute("UPDATE udi_records SET state='registered' WHERE id=?", (uid,))
            if mode == "ORGANISATION":
                doc = self.xml(uid, "PRODUCT_DESIGNER.PUT")
                self.assertEqual(doc.findtext(".//{*}productDesignerActor/{*}version"), "4")
                self.assertEqual(doc.findtext(".//{*}public"), "true")
            else:
                self.blocked(uid, "824", "PRODUCT_DESIGNER.PUT")
            self.assertEqual(self.repo.get_udi(uid)["state"], "registered")

    def test_missing_basic_is_validation_error(self):
        _, uid = self._seed("MDR")
        with self.repo.connect() as conn:
            conn.execute("DELETE FROM basic_records")
        self.blocked(uid,"Missing Basic")


class ImportSafety(XSDValidationBase):
    def setUp(self):
        super().setUp()
        self.importer = WorkbookImporter(self.repo)
        self.path = self.tmp / "groups.xlsx"
        self.patch_export = patch("local_beta.importer.EXPORT_DIR",self.tmp/"exports")
        self.patch_export.start()
        self.addCleanup(self.patch_export.stop)

    def book(self, rows, related=None):
        wb = Workbook()
        wb.create_sheet("How to Use").cell(1,1,"EUDAMED Template v2.18")
        ws = wb.active
        ws.title = "MDR"
        columns = columns_for_entry_sheet("MDR")
        ws.append([c["header"] for c in columns])
        for n, changes in enumerate(rows, 4):
            defaults = {"Basic UDI-DI Code":"B1", "Issuing Entity":"GS1", "Manufacturer SRN":"DE-MF-000000001",
                        "Applicable Legislation":"MDR","Device Type":"Regular Device","Risk Class":"Class IIa",
                        "Device Model":"Model A", "EMDN Code":"W0101", rules.HUMAN:False, rules.MEDICINE:False,
                        "UDI-DI Code":f"U{n}", "UDI-DI Issuing Entity":"GS1","Reference Number":f"R{n}",
                        "record_id":f"L{n}","Device Status":"No longer placed on the EU market",
                        "Nomenclature Code":"W0101","Device Labelled as Sterile":False,
                        "Containing Latex":False,"Reprocessed Single Use Device":False,
                        "Trade Name Applicable":False,"Single Use Device":True,"Needs Sterilisation Before Use":False}
            defaults.update(changes)
            for i,c in enumerate(columns,1):
                ws.cell(n, i, defaults.get(c["field"]))
        for target, detail in (related or {}).items():
            sheet = wb.create_sheet(target)
            cols = RELATED_SHEETS[target]["columns"]
            sheet.append([c["header"] for c in cols])
            for n, row in enumerate(detail,4):
                for i,c in enumerate(cols,1):
                    sheet.cell(n,i,row.get(c["field"]))
        wb.save(self.path)
        wb.close()

    def load(self, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.importer.import_workbook(self.path,**kwargs)

    def test_conflicting_rows_and_cross_batch_preserve_prior(self):
        self.book([{},{}])
        self.assertFalse(self.load()["validation"]["errors"])
        before = self.repo.get_basic_by_code("B1")
        for first, second in [(True,False),(False,True)]:
            self.book([{"Implantable":first},{"Implantable":second},{"Basic UDI-DI Code":"B2"}])
            result = self.load()
            self.assertEqual(result["skipped"],["B1"])
            self.assertEqual(self.repo.get_basic_by_code("B1"),before)
            self.assertEqual(len(self.repo.children("B2")),1)
            uid = self.repo.get_udi_by_code("U5")["id"]
            self.assertIn("conflict",str(self.exporter.validate("DEVICE.POST",[uid])["errors"]))
        self.book([{},{}])
        self.load()
        self.assertIn("conflict", str(self.exporter.validate("DEVICE.POST", [uid])["errors"]))
        b = rules.review_context(self.repo, self.repo.get_basic_by_code("B1"), "basic")
        rules.resolve_import_conflict(self.repo, b["id"], b["conflict_revision"], "RA verified implant status", "B1")
        self.assertFalse(self.exporter.validate("DEVICE.POST",[uid])["errors"])

    def test_review_before_writes_and_revision_check(self):
        self.book([{},{"Device Model":"Model B"}])
        pending = self.load()["review_required"]
        self.assertEqual(self.repo.get_stats()["import_count"],0)
        self.assertIn('name="choice_0"',views.import_review_page("groups",pending,"test"))
        self.load(reviewed_changes=pending,choices={"0":"Model B"})
        self.assertEqual(self.repo.get_basic_by_code("B1")["payload"]["Device Model"],"Model B")
        self.book([{"Device Model":"Model B","Risk Class":"Class IIb"}])
        pending = self.load()["review_required"]
        with self.repo.connect() as conn:
            conn.execute("UPDATE udi_records SET notes='changed'")
        self.assertIn("review_required",self.load(reviewed_changes=pending))
        self.assertEqual(self.repo.get_basic_by_code("B1")["payload"]["Risk Class"],"Class IIa")

    def test_legacy_and_regulation_collision_preserves_existing_record(self):
        self._seed("MDD", udi_over={"UDI-DI Code":"U4"})
        before = self.repo.get_udi_by_code("U4")
        self.book([{}])
        self.assertIn("Local key collision", str(self.load()["validation"]["errors"]))
        self.assertEqual(self.repo.get_udi_by_code("U4"), before)

    def test_cross_references_and_invalid_partial_array(self):
        rows = [{},{"Basic UDI-DI Code":"B2"},{"Basic UDI-DI Code":"B3"}]
        packages = [{"UDI-DI Code":"U5","Package UDI-DI Code":code,"Package Issuing Entity":"GS1",
                     "Quantity per Package":"5"} for code in ("P1","P2")]
        self.book(rows,{"Package Info":packages})
        self.load()
        old = self.repo.get_udi_by_code("U5")
        self.assertEqual(len(old["package_rows"]),2)
        packages[1].update({"Local Record ID":"L5","UDI-DI Code":"U4"})
        self.book(rows,{"Package Info":packages})
        result = self.load()
        self.assertEqual(result["skipped"],["B1","B2"])
        self.assertEqual(self.repo.get_udi_by_code("U5"),old)
        self.assertEqual(result["summary"]["udi_count"],1)
        self.book([{"Basic UDI-DI Code":"B2"}])
        self.assertTrue(self.load()["validation"]["errors"])
        self.assertEqual(self.repo.get_udi_by_code("U4")["basic_code"],"B1")

    def test_one_basic_distinct_substances_and_old_reference(self):
        entries = [{rules.MEDICINE:True}]*2
        details = [{"Local Record ID":f"L{n}","Substance Type":rules.DRUG,"Substance Name":name,
                    "Language":"en"} for n,name in ((4,"One"),(5,"Two"))]
        self.book(entries,{"CMR Substances":details})
        self.assertFalse(self.load()["validation"]["errors"])
        for uid, name in (("U4","One"),("U5","Two")):
            item = self.repo.get_udi_by_code(uid)
            doc = ET.fromstring(self._xmls("DEVICE.POST",[item["id"]])[0])
            _schema().assertValid(doc)
            self.assertEqual(doc.findtext(".//{*}substance//{*}textValue"), name)
        details[0].update({"Local Record ID":"", "Basic UDI-DI Code":"B1"})
        self.book(entries[:1],{"CMR Substances":details[:1]})
        self.assertEqual(self.load()["skipped"],["B1"])
        self.assertEqual(self.repo.get_udi_by_code("U4")["substance_rows"][0]["Substance Name"],"One")

    def test_database_fault_rolls_back_import(self):
        self.book([{},{"Basic UDI-DI Code":"B2"}])
        with patch.object(self.repo,"upsert_udi", side_effect=RuntimeError("fault")):
            with self.assertRaises(RuntimeError):
                self.load()
        self.assertEqual(self.repo.get_stats()["basic_count"],0)
        self.assertEqual(self.repo.get_stats()["import_count"],0)
        self.assertEqual(self.load()["summary"]["udi_count"],2)

    def test_blank_partial_reimport_never_unlocks_and_revision_expires(self):
        self.book([{}, {}])
        self.load()
        self.book([{"Risk Class":"Class IIb"}, {}])
        self.load()
        self.book([{"Risk Class":""}])
        self.assertNotIn("review_required", self.load())
        record = rules.review_context(self.repo, self.repo.get_basic_by_code("B1"), "basic")
        html = views.basic_detail(record)
        self.assertIn("groups.xlsx", html)
        self.assertIn("Risk Class", html)
        self.assertIn('action="/review/conflict/', html)
        uid = self.repo.get_udi_by_code("U5")["id"]
        self.assertIn("conflict", str(self.exporter.export("DEVICE.POST", [uid])["errors"]))
        for source, code in [("", "B1"), ("RA", "BAD")]:
            with self.assertRaises(ValueError):
                rules.resolve_import_conflict(self.repo, record["id"], record["conflict_revision"], source, code)
        self.book([{"Implantable":True}, {"Implantable":False}])
        self.load()
        with self.assertRaises(ValueError):
            rules.resolve_import_conflict(self.repo, record["id"], record["conflict_revision"], "RA", "B1")
        self.assertEqual(len(self.repo.unresolved_conflicts("B1")), 2)

    def test_follow_up_post_also_checks_registered_basic(self):
        self.book([{}, {}])
        self.load()
        basic = self.repo.get_basic_by_code("B1")
        self.repo.update_basic(basic["id"], basic["payload"], [], [], "1", "registered", "")
        ids = [u["id"] for u in self.repo.children("B1")]
        for run in (self.exporter.validate, self.exporter.export):
            result = run("DEVICE.POST", ids, include_udi_post=True)
            self.assertIn("Verify registered Basic", str(result["errors"]))
            self.assertNotIn("file_path", result)

    def test_invalid_content_in_each_detail_sheet_preserves_existing_family(self):
        related = {
            "Trade Names": [{"Trade Name":"Alpha", "Language":"en"}, {"Trade Name":"Beta", "Language":"de"}],
            "Package Info": [{"Package UDI-DI Code":p, "Package Issuing Entity":"GS1", "Quantity per Package":"2"}
                             for p in ("P1", "P2")],
            "Market Info": [{"Country Code":"IT", "Originally Placed on Market":True}],
            "Critical Warnings": [{"Warning Type":"CW999", "Comment":"One", "Language":"en"}],
            "Storage Conditions": [{"Storage Condition Type":"SHC099","Language":"en","Description":"One"}],
            "CMR Substances": [{"Substance Type":"CMR 1A", "Language":"fr","Substance Name":"sub"}],
            "Clinical Sizes": [{"Clinical Size Type":"CST1","Precision":"Text","Text Value":"small"}],
            "Annex XVI Purposes": [{"Non-Medical Device Type":"CONTACT_LENSES"}],
            "Device Certificates": [{"Certificate Type":"MDD_III","Notified Body ID":"1234"}],
        }
        for rows in related.values():
            for row in rows:
                row["Local Record ID"] = "L4"
        self.book([{}], related)
        good = self.load()
        self.assertFalse(good["validation"]["errors"])
        old = self.repo.get_udi_by_code("U4")
        old_basic = self.repo.get_basic_by_code("B1")
        for name, values in [
            ("Package Info", {"Package UDI-DI Code":"", "Quantity per Package":"INVALID"}),
            ("Trade Names", {"Trade Name":"", "Language":"fr"}),
            ("Market Info", {"Country Code":"DE", "Start Date":"2026-02-31", "Originally Placed on Market":False}),
            ("Critical Warnings", {"Language":"EN"}), ("Storage Conditions", {"Language":"en"}),
            ("CMR Substances", {"Substance Name":""}), ("Clinical Sizes", {"Precision":"invalid"}),
            ("Annex XVI Purposes", {"Non-Medical Device Type":"invalid"}),
            ("Device Certificates", {"Expiry Date":"2026-02-31"}),
            ("Device Certificates", {"Notified Body ID":"BAD"})]:
            with self.subTest(sheet=name):
                valid = related[name][0]
                self.book([{"Reference Number":"NOT-SAVED"}, {"Basic UDI-DI Code":"B2"}],
                          {name:[valid, dict(valid, **values)]})
                result = self.load()
                self.assertEqual(result["skipped"], ["B1"])
                self.assertEqual(result["summary"]["udi_count"], 1)
                self.assertEqual(self.repo.get_udi_by_code("U4"), old)
                self.assertEqual(self.repo.get_basic_by_code("B1"), old_basic)

    def test_reimport_without_trade_sheet_keeps_translations(self):
        self.book([{}], {"Trade Names":[{"Local Record ID":"L4","Trade Name":name,"Language":lang}
                                        for name,lang in (("Alpha","en"),("Beta","de"))]})
        self.load()
        self.book([{}])
        self.load()
        self.assertEqual([row["Trade Name"] for row in self.repo.get_udi_by_code("U4")["trade_name_rows"]],
                         ["Alpha", "Beta"])

    def test_upgrade_backup_and_reopen(self):
        import sqlite3
        with self.repo.connect() as db:
            db.execute("ALTER TABLE udi_records DROP COLUMN substances_json")
        dbpath = self.repo.db_path
        for _ in range(2):
            Repository(dbpath)
        backups = list(self.tmp.glob("*.bak"))
        self.assertEqual(len(backups),1)
        with contextlib.closing(sqlite3.connect(backups[0])) as backup:
            self.assertFalse(any(r[1]=="substances_json" for r in backup.execute("PRAGMA table_info(udi_records)")))
