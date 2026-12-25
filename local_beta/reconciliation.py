"""Resolve workbook references before any business record is written."""
from collections import defaultdict
from hashlib import sha256
import json

from EUDAMED_TOOL_v2.validator import (RISK_CLASSES, ENTITY_FIELD, CONFLICT_FIELD, HUMAN,
                                       MEDICINE, HISTORIC_MEDICINE, registration_profile)

B, U = "Basic UDI-DI Code", "UDI-DI Code"
PARENT = "Parent Basic UDI-DI"
SOFT = {"Device Name/Model", "Device Model", "Authorised Representative SRN", "EMDN Code",
        "Additional Description", "PR Medical Purpose Language"}
IDENTITY = {"Manufacturer SRN", "Issuing Entity", "Applicable Legislation", "Device Type"}
COLLISION = "本地库暂不支持同码并存，请分库核对 / Local key collision, use separate libraries (BR-UDID-003/645)"


def signature(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def edit_revision(record):
    return signature({k: v for k, v in record.items()
                      if k.endswith("_rows") or k in {"payload", "basic_payload", "notes", "state", "version"}})


def reconcile(repo, parsed, meta, errors, warnings, validate_details):
    basics = {r[B]: r for r in parsed["Basic UDI-DI"]}
    links, children, by_final = defaultdict(set), defaultdict(set), defaultdict(set)
    blocked, changes, udis, stored = set(), [], {}, {}
    conflicts = meta["conflicts"] = defaultdict(list)
    origins = meta.get("classification_origins", {})
    # Both stored aliases and derived Legacy identifiers participate in collision checks.
    with repo.connect() as db:
        legacy = set()
        for code, raw in db.execute("SELECT basic_code,payload_json FROM basic_records"):
            data = json.loads(raw)
            by_final[code].add(code)
            if data.get("Legacy EUDAMED DI"):
                by_final[data["Legacy EUDAMED DI"]].add(code)
            if data.get("Applicable Legislation") in {"MDD","AIMDD","IVDD"}:
                legacy.add(code)
        for row in db.execute("SELECT basic_code,udi_code,payload_json FROM udi_records"):
            code, uid, raw = row
            children[code].add(uid)
            stored[uid] = (code, json.loads(raw))
            final = stored[uid][1].get("Legacy EUDAMED DI")
            if not final and code in legacy and stored[uid][1].get("UDI-DI Issuing Entity") != "EUDAMED":
                final = "B-" + uid
            if final:
                by_final[final].add(code)

    def issue(row, field, message, *codes, warn=False):
        entry = dict(sheet=row.get("_sheet_name", "Workbook"), row=row.get("_row_number", ""),
                     field=field, value=str(row.get(field, "")), message=message,
                     suggestion="请核对原表和产品库 / Check the source and library")
        if warn:
            warnings.append(dict(entry, warning_type="REVIEW"))
        else:
            errors.append(dict(entry, error_type="GROUP_CONFLICT"))
            for code in filter(None, codes):
                blocked.add(code)
                conflicts[code].append({k: entry[k] for k in ("sheet", "row", "field", "message")})

    rejected_udis = {u for _,u in meta.get("rejected", []) if u}
    for code, row in basics.items():
        by_final[code].add(code)
        for bad in meta.get("rejected", []):
            if bad[0] == code:
                issue(row, B, f"{code} 含无效主表行 / Invalid linked row", code)
    for row in parsed["UDI-DI"]:
        uid, code = row[U], row.get(PARENT)
        if not code or code not in basics:
            issue(row, PARENT, f"{uid} 缺少父级 / Missing Basic", code)
            continue
        if uid in rejected_udis:
            issue(row, U, f"{uid} 含无效主表行 / Invalid linked row", code)
        children[code].add(uid)
        if row.get("Legacy EUDAMED DI"):
            by_final[row["Legacy EUDAMED DI"]].add(code)
        if uid in stored:
            old, data = stored[uid]
            if old != code or data.get("UDI-DI Issuing Entity") != row.get("UDI-DI Issuing Entity"):
                issue(row, U, f"{uid} {old} → {code} {COLLISION}", old, code)
        if uid in udis:
            clean = lambda r: {k: v for k,v in r.items() if not k.startswith("_") and k != "Local Record ID"}
            if clean(udis[uid]) != clean(row) or udis[uid].get("_version") != row.get("_version"):
                issue(row, U, f"{uid} 重复或父级冲突 / Conflicting duplicate", code, udis[uid][PARENT])
            else:
                issue(row, U, f"{uid} 完全重复 / Duplicate rows {udis[uid]['_row_number']}, {row['_row_number']}", warn=True)
            continue
        udis[uid] = row
    for key, owners in by_final.items():
        if len(owners) > 1 and owners.intersection(basics):
            issue({}, B, f"{key} {COLLISION}", *owners)

    # Check every original reference, including rows rejected by the local-ID resolver.
    for target, row, mapped in meta["references"]:
        code, uid = str(row.get(B) or ""), str(row.get(U) or "")
        local = str(row.get("Local Record ID") or "")
        owners = set(by_final.get(code, set()))
        if mapped:
            owners.add(mapped["basic_storage_code"])
        if uid in udis:
            owners.add(udis[uid][PARENT])
        if uid in stored:
            owners.add(stored[uid][0])
        owners.discard("")
        for owner in owners:
            links[owner].update(owners)
        invalid = ((local and not mapped) or (code and code not in by_final) or
                   (uid and uid not in udis) or (mapped and uid and mapped["udi_code"] != uid))
        if invalid or len(owners) != 1 or not owners.issubset(basics):
            # Untraceable orphan rows make a partial array replacement unsafe.
            if not owners:
                # A row with no usable key can belong to any incoming target.
                affected = set(basics)
            elif not owners.intersection(basics):
                affected = set(basics)
            else:
                affected = owners.intersection(basics)
            issue(row, target, f"{target} {local} / {code} / {uid} 关联不明 / Ambiguous reference", *affected)
    # All following checks, child maps and exclusions use the *stored* Basic key.
    for target in ("Device Certificates", "CMR Substances"):
        for row in parsed[target]:
            aliases = by_final.get(row.get(B), set())
            if len(aliases) == 1:
                row[B] = next(iter(aliases))
            elif aliases:
                issue(row, B, "Basic 标识不唯一 / Ambiguous Basic alias", *aliases)
    for row in parsed["CMR Substances"]:
        uid = str(row.get(U) or "")
        code = row.get(B) or (udis.get(uid) or {}).get(PARENT)
        if not uid and len(children[code]) == 1:
            uid = next(iter(children[code]))
            if uid in stored and repo.get_udi_by_code(uid)["substance_rows"] is not None:
                issue(row, U, "旧 Basic 明细不能覆盖已归属物质 / Specify target UDI-DI", code)
        if uid not in udis or udis[uid][PARENT] != code or (
                row.get("UDI-DI Issuing Entity") and row["UDI-DI Issuing Entity"] != udis[uid].get("UDI-DI Issuing Entity")):
            issue(row, U, f"{code} 请指定唯一目标 / Specify one UDI-DI and issuer", code,
                  udis.get(uid, {}).get(PARENT))
        else:
            row[U], row[B] = uid, code

    existing_basics = set()
    for code, row in basics.items():
        old = repo.get_basic_by_code(code)
        if old:
            existing_basics.add(code)
        previous = old["payload"] if old else {}
        old_children = repo.children(code) if old else []
        def review(field, before, after, location, options=None):
            changes.append(dict(basic=code, field=field, previous=str(before), current=str(after),
                                location=location, options=options or [], children=sorted(children[code]),
                                revision=signature([old, old_children])))
        loc = f"{row['_sheet_name']}!{row['_row_number']}"
        for field, values in origins.get(code, {}).items():
            if len(values) < 2:
                continue
            info = ", ".join(f"{v} ({place})" for v,place in values.items())
            if field in SOFT and not (field == "EMDN Code" and any(
                    not udis[u].get("Nomenclature Code") for u in children[code] if u in udis)):
                review(field, previous.get(field, ""), row[field], info, list(values))
            else:
                reason = COLLISION if field == "Issuing Entity" else "分类冲突 / Conflict"
                issue(row, field, f"Basic {code} {reason} {field}: {info}", code)
        if repo.review("conflict", code) and previous.get(ENTITY_FIELD) and not row.get(ENTITY_FIELD):
            issue(row, ENTITY_FIELD, f"{code} 分类冲突未确认 / Explicit category required", code)
        for field, value in previous.items():
            if field in {"Local Record ID", CONFLICT_FIELD}:
                continue
            if row.get(field) in ("", None):
                row[field] = value
            elif value not in ("", None) and str(row[field]) != str(value):
                if field in IDENTITY:
                    reason = COLLISION if field == "Issuing Entity" else "身份冲突 / Identity conflict"
                    issue(row, field, f"{code} {field}: {value} → {row[field]} {reason}", code)
                elif len(origins.get(code, {}).get(field, {})) < 2:
                    review(field, value, row[field], loc)
        if previous.get(CONFLICT_FIELD):
            row[CONFLICT_FIELD] = previous[CONFLICT_FIELD]
        if old and old["version"] and meta["basic_versions"].get(code) not in (None, "", old["version"]):
            review("Basic Current Version", old["version"], meta["basic_versions"][code], loc)
        if previous.get(ENTITY_FIELD) and row.get(ENTITY_FIELD) != previous[ENTITY_FIELD]:
            try:
                registration_profile(row)
            except ValueError as exc:
                issue(row, ENTITY_FIELD, f"分类冲突 {exc}", code)
        law = row.get("Applicable Legislation")
        if law in RISK_CLASSES and row.get("Risk Class") and row["Risk Class"] not in RISK_CLASSES[law]:
            issue(row, "Risk Class", f"{code} {law} / Risk Class {row['Risk Class']} 不匹配 / mismatch", code)
        if law in {"MDD", "AIMDD", "IVDD"} and len(children[code]) > 1:
            issue(row, B, f"{code} Legacy 只允许一个 UDI / BR-DTX-UDID-095", code)
        if law in {"MDR", "MDD", "AIMDD"} and row.get(ENTITY_FIELD) != "PR/SPP":
            if row.get(HUMAN) in ("", None) or row.get(MEDICINE) in ("", None) or (
                    row.get(HISTORIC_MEDICINE) not in ("", None) and row.get(HISTORIC_MEDICINE) != row.get(MEDICINE)):
                issue(row, HUMAN, f"{code} 155 / 158 待核实 / Confirm declarations before export", warn=True)
        for field in ("Nomenclature Code", "Device Labelled as Sterile", "Needs Sterilisation Before Use"):
            if len({str(udis[u][field]) for u in children[code] if u in udis and udis[u].get(field) not in ("",None)}) > 1:
                issue(row, field, f"{code} {field} 子项差异已保留 / Review differences between UDIs", warn=True)

    for uid, row in udis.items():
        if uid in stored:
            for k,v in stored[uid][1].items():
                if k not in row or (row[k] in ("",None) and v not in ("",None)):
                    row[k] = v
    # Protect the complete stored family before offering any review or replacing arrays.
    # An incomplete new draft can still be saved with its validation messages.
    if existing_basics:
        for detail, error in validate_details(parsed):
            code = detail.get(B) or udis.get(detail.get(U), {}).get(PARENT)
            if code in existing_basics:
                issue(detail, error["field"], error["message"], code)
    todo = list(blocked)
    while todo:
        for neighbour in links[todo.pop()] - blocked:
            issue({}, B, "关联组存在未解决冲突 / Related group has unresolved conflicts", neighbour)
            todo.append(neighbour)
    if errors:
        meta["normalization_blocked"] = True
        if any(row.get("Legacy EUDAMED DI Input") and row[PARENT] not in blocked for row in udis.values()):
            issue({}, B, "部分失败时请拆分需要生成 B-/D- 的工作簿 / Split generated Legacy IDs before importing", *basics)
    meta["skipped"] = sorted(blocked.intersection(basics))
    meta["legacy_results"] = [r for r in meta["legacy_results"] if r["identifier_code"] in udis
                              and udis[r["identifier_code"]][PARENT] not in blocked]
    parsed["Basic UDI-DI"] = [r for k,r in basics.items() if k not in blocked]
    parsed["UDI-DI"] = [r for r in udis.values() if r[PARENT] not in blocked]
    kept = {r[U] for r in parsed["UDI-DI"]}
    for target in parsed.keys() - {"Basic UDI-DI","UDI-DI"}:
        parsed[target] = [r for r in parsed[target] if (r.get(B) in basics and r[B] not in blocked
                          if target == "Device Certificates" else r.get(U) in kept)]
    return [c for c in changes if c["basic"] not in blocked]
