"""Submission checks shared by preflight, generation, and local review screens."""
import re
from collections import defaultdict
from datetime import date
from EUDAMED_TOOL_v2.validator import HUMAN, MEDICINE, HISTORIC_MEDICINE, boolean, basic_issues
from .reconciliation import signature, edit_revision
from .template_schema import MAIN_COLUMNS, ENUM_SOURCES

BLOOD = "Human Blood or Plasma Substance"
DRUG = "Medicinal Product Substance"
RESTRICTED = {"CMR 1A", "CMR 1B", "Endocrine Disrupting"}
LEGACY = {"MDEU", "IVDEU"}
FLAGS = [(HUMAN, BLOOD, "155 / BR-DTX-UDI-085"), (MEDICINE, DRUG, "158 / BR-DTX-UDI-084")]
BOOL_FIELDS = {c["field"] for c in MAIN_COLUMNS if c.get("validation") == "boolean"}
BASIC_FIXED = ("Basic UDI-DI Code", "Issuing Entity", "Applicable Legislation", "Manufacturer SRN",
               "Registration Entity Type", "Device Type", "Risk Class", "Special Device Type",
               *sorted(c["field"] for c in MAIN_COLUMNS if c["entity"] == "basic" and
                       c["field"] in BOOL_FIELDS and c["field"] != HISTORIC_MEDICINE))
UDI_FIXED = ("UDI-DI Code", "UDI-DI Issuing Entity", "Parent Basic UDI-DI", "Reference Number",
             "Quantity of Device", "Containing Latex", "Single Use Device", "Max Number of Reuses",
             "Device Labelled as Sterile", "Needs Sterilisation Before Use", "Reprocessed Single Use Device")
CONDITIONAL = (("Unit of Use DI Code", "Unit of Use Issuing Entity"),
               ("Secondary UDI-DI Code", "Secondary Issuing Entity"), ("DM DI Code", "DM Issuing Entity"))


def truth(value):
    try:
        return boolean(value) is True
    except ValueError:
        return False


def valid_certificate_expiry(value):
    """The optional XML date must be both canonical and a real calendar day."""
    if value is None or value == "":
        return True
    try:
        return date.fromisoformat(str(value)).isoformat() == str(value)
    except ValueError:
        return False


def market_country(value):
    code = str(value or "").strip().upper()
    return {"GR": "EL", "GREECE": "EL", "希腊": "EL"}.get(code, code)


def other_comment_errors(rows, key, other, text_field, *, multiple_udis=False):
    """BR-DTX-UDID-091 applies within each UDI and each OTHER property."""
    seen = set()
    for row in rows:
        if str(row.get(key) or "").split(" - ", 1)[0].strip() != other:
            continue
        language = str(row.get("Language") or "").strip().lower()
        identity = (row.get("UDI-DI Code") if multiple_udis else None, language)
        if not str(row.get(text_field) or "").strip() or language not in ENUM_SOURCES["language"]:
            yield row, f"{other} 需要说明和具体语言 / Text and language required"
        elif identity in seen:
            yield row, f"BR-DTX-UDID-091 {other} 同一语言只允许一条 / Duplicate language {language}"
        seen.add(identity)


def boolean_errors(data):
    for key in BOOL_FIELDS.intersection(data):
        try:
            boolean(data[key])
        except ValueError as exc:
            yield f"{key} {exc}"


def basic_errors(data, profile):
    yield from boolean_errors(data)
    for _, issue in basic_issues(data):
        yield issue
    if profile not in {"MDR", "MDEU"}:
        if any(data.get(k) not in ("", None) for k in (HUMAN, MEDICINE, HISTORIC_MEDICINE)):
            yield "155/158 不适用 / Not applicable"
        return
    for field, _, rule in FLAGS:
        if data.get(field) in ("", None):
            yield f"{rule} 请在 Basic 确认 / Confirm {field}"
    historic = data.get(HISTORIC_MEDICINE)
    if historic not in ("", None) and truth(historic) != truth(data.get(MEDICINE)):
        yield "158 旧列 Presence of Medicinal Substance 冲突 / Reconcile both medicinal fields"


def group_substances(rows):
    groups = defaultdict(list)
    for index, row in enumerate(rows):
        key = str(row.get("Substance Group") or "").strip()
        groups[key or index].append(row)
    return list(groups.values())


def substance_content_errors(rows, normal):
    identifiers = set()
    for group in group_substances(rows or []):
        first = group[0]
        kind = normal(first.get("Substance Type"))
        cas, ec = (str(first.get(k) or "").strip() for k in ("CAS Code", "EC Code"))
        if not kind or any(normal(r.get("Substance Type")) != kind or
                          (str(r.get("CAS Code") or "").strip(), str(r.get("EC Code") or "").strip()) != (cas,ec)
                          for r in group):
            yield first, "Substance Type / Group 无效或混用 / Invalid or mixed substance group"
            continue
        if ((cas and not re.fullmatch(r"[0-9]{1,7}-[0-9]{2}-[0-9]", cas))
                or (ec and not re.fullmatch(r"[0-9]{3}-[0-9]{3}-[0-9]", ec))
                or ((cas or ec) and kind not in RESTRICTED)):
            yield first, "CAS (50-00-0) ≤ 12 / EC (200-001-8) = 9，仅 CMR 或内分泌类 / CMR or endocrine only"
        # A separate row or group must not bypass the one-name rule for the same identifier.
        codes = {(kind, label, value) for label, value in (("CAS", cas), ("EC", ec)) if value}
        if codes.intersection(identifiers):
            yield first, "BR-DTX-UDID-094 同一类别的编号重复 / Review repeated CAS or EC within substance type"
        identifiers.update(codes)
        if (cas or ec) and len(group) != 1:
            yield first, "BR-DTX-UDID-094 有编号仅一个名称 / One name with CAS or EC"
        languages = set()
        for r in group:
            if not str(r.get("Substance Name") or "").strip():
                yield r, "缺少物质名称 / Substance Name required"
            lang = str(r.get("Language") or "").strip().lower()
            if not (cas or ec) and (lang not in ENUM_SOURCES["language"] or lang == "any" or lang in languages):
                yield r, "BR-DTX-UDID-090/094 需要唯一具体语言 / Unique specific language required (no ANY)"
            languages.add(lang)


def substance_errors(item, profile, normal, warnings):
    data, rows = item["basic_payload"], item.get("substance_rows")
    if rows is None and item["basic"].get("cmr_rows"):
        yield "旧物质明细尚未分配 / Assign historical Basic substances in UDI detail"
    if profile not in {"MDR", "MDEU"}:
        if rows:
            yield "CMR Substances 不适用 / Not applicable"
        return
    for _, message in substance_content_errors(rows, normal):
        yield message
    seen = set()
    for r in rows or []:
        seen.add(normal(r.get("Substance Type")))
        if (r.get("CAS Code") or r.get("EC Code")) and r.get("Language"):
            warnings.append(f"{item['udi_code']} BR-DTX-UDID-094 有编号，省略语言 / Language omitted")
        for k, expected in (("UDI-DI Code", item["udi_code"]), ("Basic UDI-DI Code", item["basic_code"]),
                            ("UDI-DI Issuing Entity", item["payload"].get("UDI-DI Issuing Entity"))):
            if r.get(k) and r[k] != expected:
                yield f"{k} 物质归属冲突 / Substance link mismatch"
    for field, kind, rule in FLAGS:
        if truth(data.get(field)) != (kind in seen):
            yield f"{rule} 声明与本 UDI 明细不一致 / Declaration mismatch: {kind}"


def snapshot(item, scope):
    data = item["payload"]
    if scope == "exclude":
        return {"rule": "089/2.36.3", "parent": item["basic_code"],
                "law": item["basic_payload"].get("Applicable Legislation"), "data": data,
                "details": [item.get(k) for k in ("substance_rows", "package_rows", "annex_xvi_rows")]}
    fields = BASIC_FIXED if scope == "basic" else UDI_FIXED
    result = {k: (truth(data.get(k)) if k in BOOL_FIELDS else str(data.get(k) if data.get(k) is not None else "").strip()) for k in fields}
    if scope == "basic":
        for key in (HUMAN, MEDICINE):
            if data.get(key) in ("", None):
                result[key] = ""
    if scope == "udi":
        result["Basic"] = {k: item["basic_payload"].get(k) for k in
                           ("Issuing Entity", "Applicable Legislation", "Manufacturer SRN", "Registration Entity Type")}
        for key in ("clinical_size_rows", "annex_xvi_rows"):
            result[key] = item.get(key) or []
        for code, issuer in CONDITIONAL:
            value = (data.get(code), data.get(issuer))
            if code == "DM DI Code" and truth(data.get("Direct Marking")) and truth(data.get("DM DI Same as UDI-DI")):
                value = (data.get("UDI-DI Code"), data.get("UDI-DI Issuing Entity"))
            if value[0]:
                result[code] = list(value)
    return {"version": str(item["version"]), "fields": result}


def baseline_errors(repo, item, scope, confirming=False):
    code = item[scope + "_code"]
    old = repo.review(scope, code)
    new = snapshot(item, scope)
    if old:
        for key, value in old["fields"].items():
            if value != new["fields"].get(key):
                yield f"{key} 已登记值不可更新 / Cannot change registered field (031/033)"
        if old["version"].isdigit() and new["version"].isdigit() and int(new["version"]) < int(old["version"]):
            yield "登记版本倒退 / Version rollback"
    if not confirming and (not old or old["version"] != new["version"]):
        yield "请在详情页核对当前登记版本和不可变字段 / Verify registered values and version in detail view"


def legacy_fields(item, normal):
    data = item["payload"]
    keys = [k for k in ("DM DI Code", "Unit of Use DI Code") if data.get(k)]
    keys.extend(k for k in ("Direct Marking", "DM DI Same as UDI-DI") if truth(data.get(k)))
    if item.get("package_rows"):
        keys.append("Package Info")
    if item.get("annex_xvi_rows"):
        keys.append("Annex XVI")
    if any(normal(r.get("Substance Type")) in RESTRICTED for r in item.get("substance_rows") or []):
        keys.append("CMR / Endocrine")
    return keys


def collection_errors(item, service):
    data = item["payload"]
    key = {"MARKET_INFO.PUT": "Market", "PACKAGE_UDI.PUT": "Package",
           "PRODUCT_DESIGNER.PUT": "Original Manufacturer"}[service] + " Current Version"
    value = str(data.get(key, "")).strip()
    if not re.fullmatch(r"0|[1-9][0-9]{0,8}", value):
        yield f"{key} 请填写当前集合版本 / Current collection version required (0 = first creation)"
    if service == "PRODUCT_DESIGNER.PUT":
        if data.get("Original Manufacturer Registration") != "ORGANISATION" or value == "0" or data.get("Product Designer SRN"):
            yield "BR-UDID-824 仅可更新最初手工登记的组织 / Only initially registered manual ORGANISATION"
    if service == "PACKAGE_UDI.PUT":
        registered = str(data.get("Registered Package Quantities") or "").split()
        if value != "0" and not registered:
            yield "请核对已有包装及数量 / Enter Registered Package Quantities (P1=5 P2=10)"
        if value == "0" and registered:
            yield "已有包装不能按首次新增 / Existing package collection"
        actual = {str(r.get("Package UDI-DI Code")): str(r.get("Quantity per Package")) for r in item["package_rows"]}
        for pair in registered:
            code, sep, qty = pair.rpartition("=")
            if not sep or actual.get(code) != qty:
                yield f"RULE-00239 不得删除或改变已有包装数量 / Check registered package {pair}"


def review_context(repo, item, scope):
    """Attach only the information needed by the saved-record review forms."""
    code = item[scope + "_code"]
    item["reviewed_baseline"] = repo.review(scope, code)
    item["correction_needed"] = any(baseline_errors(repo, item, scope, confirming=True))
    if scope == "basic":
        item["conflicts"] = repo.unresolved_conflicts(code)
        children = repo.children(code)
        item["children"] = [c["udi_code"] for c in children]
        item["conflict_revision"] = signature([item["conflicts"], edit_revision(item), children])
    return item


def review_revision(item, scope):
    return signature([snapshot(item, scope), item.get("reviewed_baseline")])


def resolve_import_conflict(repo, record_id, revision, source, confirmed_code):
    from EUDAMED_TOOL_v2.validator import registration_profile
    with repo.transaction():
        item = repo.get_basic(record_id)
        if not item:
            raise ValueError("Missing Basic")
        review_context(repo, item, "basic")
        code = item["basic_code"]
        if not item["conflicts"] or revision != item["conflict_revision"] or confirmed_code != code:
            raise ValueError("请刷新并核对 Basic 编码及冲突 / Refresh and verify Basic and conflict")
        issues = list(basic_errors(item["payload"], registration_profile(item["payload"])))
        if issues:
            raise ValueError(" / ".join(issues))
        repo.record_review("conflict_resolution", code, {
            "conflict_ids": [r["id"] for r in item["conflicts"]],
            "values": item["payload"], "children": item["children"], "revision": revision}, source)
        repo.record_review("conflict", code, False, source)


def correct_baseline(repo, scope, record_id, revision, source, reason, confirmed_code, acknowledged):
    """Correct only a misrecorded local review. Keep prior values in the append-only journal."""
    if scope not in {"basic", "udi"} or not acknowledged or not reason.strip() or not source.strip():
        raise ValueError("请二次确认并填写原因、核对人及依据 / Confirm correction and provide reason and evidence")
    with repo.transaction():
        item = (repo.get_basic if scope == "basic" else repo.get_udi)(record_id)
        if not item or (scope == "udi" and not item.get("basic_payload")):
            raise ValueError("Missing record or Basic")
        review_context(repo, item, scope)
        code = item[scope + "_code"]
        old = item["reviewed_baseline"]
        if not old or confirmed_code != code or revision != review_revision(item, scope):
            raise ValueError("基线或数据已变化，请核对编码后重试 / Check identifier and refresh baseline")
        if repo.review("conflict", item["basic_code"]):
            raise ValueError("请先处理导入冲突 / Resolve import conflict first")
        current = snapshot(item, scope)
        if not list(baseline_errors(repo, item, scope, confirming=True)):
            raise ValueError("无需纠错，请使用普通核实 / Use ordinary verification")
        _validate_review(item, scope)
        repo.record_review("correction_" + scope, code,
                           {"previous": old, "corrected": current, "reason": reason.strip()}, source)
        repo.record_review(scope, code, current, source)


def _validate_review(item, scope):
    from EUDAMED_TOOL_v2.validator import registration_profile
    if scope not in {"basic", "udi", "exclude"}:
        raise ValueError("Unknown scope")
    data = item["payload"] if scope == "basic" else item["basic_payload"]
    if not data:
        raise ValueError("Missing Basic")
    profile = registration_profile(data)
    if scope == "exclude":
        if profile not in LEGACY:
            raise ValueError("Legacy only")
    else:
        if not re.fullmatch(r"[1-9][0-9]*", str(item["version"])):
            raise ValueError("请先保存当前正整数版本 / Save current version first")
        issues = list(boolean_errors(item["payload"])) if scope == "udi" else []
        if scope == "basic":
            issues.extend(basic_errors(data, profile))
        if issues:
            raise ValueError(" / ".join(issues))


def confirm_snapshot(repo, scope, item, source):
    _validate_review(item, scope)
    code = item["basic_code" if scope == "basic" else "udi_code"]
    if scope != "exclude":
        if repo.review("conflict", item["basic_code"]):
            raise ValueError("请先处理导入冲突 / Resolve import conflict first")
        issues = list(baseline_errors(repo, item, scope, confirming=True))
        if issues:
            raise ValueError(" / ".join(issues))
    repo.record_review(scope, code, snapshot(item, scope), source)


def pending_declarations(repo):
    from EUDAMED_TOOL_v2.validator import registration_profile
    with repo.connect() as conn:
        ids = [row[0] for row in conn.execute("SELECT id FROM basic_records ORDER BY basic_code")]
    for bid in ids:
        record = repo.get_basic(bid)
        data = record["payload"]
        try:
            if registration_profile(data) not in {"MDR", "MDEU"}:
                continue
        except ValueError:
            continue
        if data.get(HUMAN) not in ("", None):
            continue
        children = repo.children(record["basic_code"])
        high = (data.get("Applicable Legislation") == "AIMDD" or data.get("Risk Class") in {"Class III", "AIMDD"} or any(truth(data.get(k)) for k in
                ("Presence of Human Tissues", "Administer Medicine", MEDICINE, HISTORIC_MEDICINE))
                or bool(record["cmr_rows"]) or any(c["substance_rows"] for c in children)
                or any(boolean_errors(data)) or repo.review("conflict", record["basic_code"]))
        yield record, children, bool(high), signature([record, children])


def confirm_absence(repo, selected, source):
    with repo.transaction():
        remaining = set(selected)
        if not remaining:
            raise ValueError("请选择记录 / Select records")
        for record, children, high, digest in pending_declarations(repo):
            if digest not in remaining or high:
                continue
            remaining.remove(digest)
            data = dict(record["payload"], **{HUMAN: "FALSE"})
            repo.record_review("155", record["basic_code"],
                               {"value": False, "children": [u["udi_code"] for u in children]}, source)
            repo.update_basic(record["id"], data, record["cmr_rows"], record["cert_rows"],
                              record["version"], record["state"], record["notes"])
        if remaining:
            raise ValueError("有变更或需单独核实，请刷新 / Refresh and review individually")
