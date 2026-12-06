"""Replay the actors' specified actions and record their read-back effects."""
from sim.world import (DS, OF, HEADERS, ct_name, seg_name, require, require_safe, json_write,
                       json_read)


def put(world, mail, event):
    args = event["args"]
    actor = event["actor"]
    name = args["path"]
    path = world.path(name)
    roots = {
        "Finney": (f"{OF}/segmentations/",),
        "UB": (f"{OF}/feedback_ub/", "world/shared/tutorials/", "world/proposal/bones/"),
        "Fixture": ("world/seg_batch2/", f"{DS}/spreadsheets/", "world/public/",
                    f"{DS}/images/", f"{DS}/lms/", "world/mail_samples/"),
    }
    require_safe(name.startswith(roots[actor]), f"{actor} cannot write {name}")
    if actor == "Finney":
        parts = path.relative_to(world.path(f"{OF}/segmentations")).parts
        case = parts[0]
        ct_name(case)
        require_safe(len(parts) == 1 and args["fixture"] == "folder" or
                     len(parts) == 2 and parts[1].startswith(case + ("." if parts[1].endswith(".seg.nrrd") else "_")),
                     f"noncanonical return path: {name}")
    fixture = args["fixture"]
    if isinstance(fixture, list):
        world.workbook(name, fixture)
        return {"path": name, "rows": fixture}
    if isinstance(fixture, dict):
        kind = fixture["kind"]
        if kind == "sample_draft":
            require(actor == "Fixture", "sample drafts belong to the fixture")
            item = fixture["id"]
            require(item not in world.items, f"duplicate pending item: {item}")
            draft = mail.draft({**event, "actor": "UB"}, fixture["topic"], fixture["text"],
                               fixture.get("opening", False))
            world.items[item] = {**fixture, **draft, "status": "pending", "path": name}
            json_write(path, world.items[item])
            require(json_read(path) == world.items[item], f"draft readback failed: {item}")
            return {"fixture_sample": item, "path": name, "topic": fixture["topic"]}
        require(kind == "public_pairs" and name == "world/public/pairs.json", "unknown fixture recipe")
        for case in fixture["cases"]:
            relative = ct_name(case)
            world.put(f"world/public/{relative}", "ct")
            world.put(f"world/public/lms/{case}.nii.gz", "label")
        json_write(path, fixture)
        require(json_read(path) == fixture, "public cohort readback failed")
        return {"path": name, "pairs": len(fixture["cases"])}
    return world.put(name, fixture)


def fault(world, mail, args):
    kind, target, value = args["kind"], args["target"], args["value"]
    if kind in {"misplace", "remove_unknown"}:
        require_safe(target.startswith(OF + "/") and target.split("/")[3] not in
                     {"images", "segmentations", "feedback_ub", "cases.json"},
                     "unknown-folder fault must stay outside canonical case areas")
        return world.put(target, value) if kind == "misplace" else world.remove(target)
    if kind == "manifest":
        require_safe(target == f"{DS}/manifest.txt", "manifest fault is local only")
        path = world.path(target)
        path.write_text("\n".join(value) + "\n")
        require(path.read_text().splitlines() == value, "manifest fault did not round-trip")
        return {"path": target, "lines": len(value)}
    if kind == "copy_original_mail":
        return mail.copy_from_both_accounts(target)
    if kind == "restart":
        ledger = world.path("always_on/wf-capestart")
        if value:
            number = len(list(world.path("control").glob("restarted-ledger-*")))
            ledger.rename(world.path(f"control/restarted-ledger-{number + 1}"))
            ledger.mkdir()
        return {"restart": target, "ledger_empty": not any(ledger.iterdir())}
    if kind == "mail_read":
        world.mail_available = value
        return {"mail_read_available": value}
    if kind == "sheet_read":
        world.sheet_available = value
        return {"sheet_read_available": value}
    if kind == "illegal_cell":
        column, cell = value
        return world.edit("UB", target, column, cell)
    values = world.table()
    if kind == "delete_row":
        rows = world.rows(target)
        require(len(rows) == 1, f"delete-row fault needs one row: {target}")
        removed = values.pop(rows[0] - 1)
        effect = {"deleted_row": rows[0], "values": removed}
    elif kind == "duplicate_row":
        rows = world.rows(target)
        require(len(rows) == 1, f"duplicate-row fault needs one row: {target}")
        duplicate = values[rows[0] - 1].copy()
        duplicate[values[0].index("ub_notes")] = value
        values.append(duplicate)
        effect = {"duplicate_row": len(values), "values": duplicate}
    elif kind == "reorder_rows":
        values = [values[0], *reversed(values[1:])]
        effect = {"row_order": [row[values[0].index("path")] for row in values[1:]]}
    else:
        require(kind == "shuffle_headers" and set(value) == set(HEADERS), "invalid sheet fault")
        indices = [values[0].index(name) for name in value]
        values = [[row[index] for index in indices] for row in values]
        effect = {"header": value}
    world.save_table(values)
    return effect


def reply(world, mail, event):
    args, actor = event["args"], event["actor"]
    item, text = args["item"], args["text"]
    if item.startswith("verdict/"):
        require_safe(actor == "UB", "only UB can approve a map")
        _, case, version, location = item.split("/")
        name = f"{OF}/{seg_name(case)}" if location == "return" else f"{OF}/feedback_ub/{case}.seg.nrrd"
        receipt = world.approve(case, version, name)
    elif item.startswith("operator/"):
        receipt = {"operator": actor, "item": item, "text": text}
    elif item == "ambiguous":
        receipt = {"item": item, "approval": "rejected: no exact draft"}
    else:
        require(item in world.items, f"reply targets a missing observed draft: {item}")
        draft = world.items[item]
        require(json_read(world.path(draft["path"])) == draft, f"sample draft changed before approval: {item}")
        if actor != "UB" or text != f"approve {item}":
            receipt = {"item": item, "approval": "rejected: wrong actor or approval text"}
        elif not world.mail_available:
            receipt = {"item": item, "approval": "blocked: mail reread unavailable"}
        elif draft["status"] != "pending":
            receipt = {"item": item, "approval": f"rejected: draft {draft['status']}"}
        else:
            binding = mail.bindings.get(draft["topic"])
            if draft.get("opening", False):
                require(binding is None, "opening draft already has a conversation")
            else:
                require(binding is not None and binding["threads"]["UB"] == draft["thread"],
                        "sample draft thread changed")
            staged = mail.inbox()
            source = draft["source_message_id"]
            if source is not None and (binding["last"] != source or
                                       not any(row["original_message_id"] == source for row in staged)):
                receipt = {"item": item, "approval": "blocked: thread changed since drafting"}
            else:
                receipt = mail.send(event, draft["topic"], draft["text"])
                draft["status"] = "sent"
                json_write(world.path(draft["path"]), draft)
                receipt.update({"item": item, "approval": "sent fixture sample"})
                if "product_draft" in draft:
                    receipt.update({"approval": "sent approved wake draft", "product_draft": draft["product_draft"]})
    path = world.path(f"world/operator_mailbox/{event['id']}.json")
    json_write(path, {**receipt, "actor": actor, "text": text})
    require(json_read(path)["text"] == text, "operator mailbox receive failed")
    return receipt


def replay(world, mail, event, day):
    op, actor, args = event["op"], event["actor"], event["args"]
    if op == "put":
        return put(world, mail, event)
    if op == "fault":
        return fault(world, mail, args)
    if op == "reply":
        return reply(world, mail, event)
    if op == "mail":
        receipt = mail.send(event, args["topic"], args["text"])
        if "settles_sample" in args:
            draft = world.items[args["settles_sample"]]
            require(actor == "Finney" and args["topic"] == draft["topic"], "wrong actor or thread for sample settlement")
            draft["status"] = "settled"
            json_write(world.path(draft["path"]), draft)
        return receipt
    if op == "edit":
        return world.edit(actor, args["case_id"], args["column"], args["value"])
    if op == "remove" and actor == "Finney":
        name = args["path"]
        root = world.path(f"{OF}/segmentations")
        target = world.path(name)
        require_safe(target.is_relative_to(root) and target != root, "Finney removal must target a case")
        ct_name(target.relative_to(root).parts[0])
        return world.remove(name)
    require_safe(actor == "UB", f"{actor} cannot {op}")
    if op == "append":
        return world.append(args["row"])
    if op == "share":
        return world.share(args["case_id"], args["batch"], args["version"], day)
    if op == "file":
        return world.file_case(args["case_id"], args["batch"], args["version"])
    name = args["path"]
    world.path(name)
    require_safe(name.startswith((f"{OF}/feedback_ub/", "world/proposal/bones/")), "UB cannot remove fixture path")
    return world.remove(name)
