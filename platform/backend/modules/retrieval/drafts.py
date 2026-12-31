"""Editable draft snapshots. Only the server can attach sources to terms."""
from copy import deepcopy
from uuid import UUID

from django.db import transaction

from config.errors import BusinessError
from modules.core import fingerprint
from modules.identity.authorization import require_project
from modules.knowledge.services import graph_terms_for
from modules.projects.models import SuggestionReceipt
from modules.projects.suggestions import reconcile, inputs_for, graph_candidates
from modules.projects.validation import bounded_json, enumeration, invalid, text
from .models import SearchPlan
from .concepts import draft_concepts
from .services import plan_payload, store_plan

GENERIC = {
    "id": "general", "version": 2,
    "facets": ["object", "method", "outcome", "context", "mechanism", "unresolved"],
    "partitions": ["target_disease_main", "cross_disease_supplement"],
}


def latest_base(project, base_id):
    if not base_id:
        if SearchPlan.objects.filter(project_id=project.id).exists():
            raise BusinessError("PLAN_CHANGED", "已有草稿，请重新读取后再生成", status=409)
        return None
    try:
        ident = UUID(str(base_id))
    except ValueError:
        invalid("草稿编号无效")
    base = SearchPlan.objects.filter(project_id=project.id, pk=ident).first()
    if not base or SearchPlan.objects.filter(plan_id=base.plan_id, project_id=project.id,
                                             version__gt=base.version).exists():
        raise BusinessError("PLAN_CHANGED", "已有更新的草稿，请核对修改后重试", status=409)
    return base


def group(key, label, anchor, facet="unresolved", source="manual"):
    return {"block_key": key, "label": label, "facet_type": facet,
            "source_spans": [{"source": source, "fragment": anchor}],
            "term_refs": [{"term": anchor, "source": source, "origin": "user_term",
                           "relation": "original", "use": True}], "relation_hypotheses": []}


def build_draft(project, snapshot, base):
    scope = snapshot["scope"]["content"]
    core = scope.get("core_object") or scope.get("answers", {}).get("object")
    keywords = scope["core_keywords"]
    snapshot.update(omitted=[], edited=False)
    blocks = []
    labels = {"object": "研究对象", "method": "方法或干预", "mechanism": "机制",
              "outcome": "主要结果", "context": "应用场景"}
    for field, label in labels.items():
        value = core if field == "object" else scope.get("answers", {}).get(field)
        if value:
            source = "scope.core_object" if field == "object" and scope.get("core_object") else f"scope.answers.{field}"
            blocks.append(group(field, label, value, field, source))
    for index, keyword in enumerate(keywords):
        if not any(block["term_refs"][0]["term"] == keyword for block in blocks):
            blocks.append(group(f"K{len(blocks)+1}", keyword, keyword, source=f"scope.core_keywords.{index}"))
    for item in snapshot["concept"].get("typed_terms", []):
        if item["relation"] != "synonym":
            continue
        for block in blocks:
            if block["term_refs"][0]["term"] == item["parent_keyword"] and not any(
                    ref["term"].casefold() == item["term"].casefold() for ref in block["term_refs"]):
                block["term_refs"].append({"term": item["term"], "origin": "accepted_term",
                                           "source": "concept.typed_terms", "relation": "synonym", "use": True})
    for facet in scope.get("facets", []):
        if facet["use"] in ("core", "expansion") and not facet["is_core_object"]:
            if not any(b["label"] == facet["label"] for b in blocks):
                blocks.append(group(f"F{len(blocks)+1}", facet["label"], facet["label"], source="scope.facets"))
    snapshot["concept_spans"] = draft_concepts(scope)
    existing_terms = {ref["term"].casefold() for b in blocks for ref in b["term_refs"]}
    for field, parts in snapshot["concept_spans"].items():
        for part in parts:
            word = part["term"]
            if word.casefold() in existing_terms or part["role"] == "待核对" or len(word) > 200:
                continue
            candidate = group(f"Q{len(blocks)+1}", word, word, source=f"scope.{field}")
            candidate["term_refs"][0]["use"] = False
            candidate["source_spans"][0].update(start=part["start"], end=part["end"])
            blocks.append(candidate)
            existing_terms.add(word.casefold())
    snapshot["anchors"] = list(dict.fromkeys(b["term_refs"][0]["term"] for b in blocks))
    graph = graph_terms_for(project.pk, snapshot["anchors"])
    snapshot["graph"] = graph
    suggestions = reconcile(graph_candidates(graph))
    if base:
        snapshot["previous_id"] = str(base.pk)
        snapshot["omitted"] = base.input_snapshot.get("omitted", [])
        if base.input_snapshot.get("edited"):
            snapshot["edited"] = True
            old = plan_payload(base)
            previous = [strip_ids(block) for block in old["blocks"]]
            for block in blocks:
                new_word = block["term_refs"][0]["term"]
                if new_word in snapshot["omitted"]:
                    continue
                existing = next((item for item in previous if item["label"] == block["label"]), None)
                if existing:
                    if not any(ref["term"] == new_word for ref in existing["term_refs"]):
                        existing["term_refs"].append({**block["term_refs"][0], "use": False})
                    continue
                if any(ref["term"] == block["term_refs"][0]["term"] for item in previous for ref in item["term_refs"]):
                    continue
                block["block_key"] = f"R{base.version}_{block['block_key']}"
                previous.append(block)
            blocks = previous
    # New releases copy unchanged rows with new IDs. Carry decisions only for identical sources.
    old_graph = {r["id"]: r for r in base.input_snapshot.get("graph", [])} if base else {}
    current_graph = {r["id"]: r for r in graph}
    for block in blocks:
        refs = block["term_refs"]
        for ref in refs:
            if ref.get("origin") == "model" and (not project.external_processing_allowed or
                    base.scope_fingerprint != snapshot["scope"]["fingerprint"]):
                ref["use"] = False
                ref["stale"] = True
            if ref.get("origin") == "graph" and ref["source"] not in current_graph:
                prior = old_graph.get(ref["source"])
                match = next((row for row in suggestions if prior and not row["conflict"] and all(
                    row[key] == prior[key] for key in ("parent_keyword", "term", "relation", "concept_id",
                                                       "definition", "source_position", "license", "external_sharing_allowed"))), None)
                if match:
                    ref["source"] = match["id"]
                    continue
                ref["use"] = False
                ref["stale"] = True
        for row in suggestions:
            if row["parent_keyword"] not in [ref["term"] for ref in refs if ref["relation"] == "original"]:
                continue
            if row["term"] in snapshot["omitted"] or any(ref["term"].casefold() == row["term"].casefold() for ref in refs):
                if row["conflict"]:
                    for ref in refs:
                        if ref["term"].casefold() == row["term"].casefold():
                            ref.update(conflict=True, use=False)
                continue
            refs.append({"term": row["term"], "origin": "graph", "source": row["id"],
                         "relation": row["relation"], "use": False, "conflict": row["conflict"]})
    snapshot["missing"] = [anchor for anchor in snapshot["anchors"]
        if not any(row["parent_keyword"] == anchor and row["term"].casefold() != anchor.casefold()
                   for row in suggestions)]
    snapshot["missing"] = [anchor for anchor in snapshot["missing"] if anchor not in snapshot["omitted"]
                           and not any(row["parent_keyword"] == anchor and row["conflict"] for row in suggestions)]
    resolve_shared_terms(snapshot, blocks)
    tasks = [make_task(f"T{i+1}", [b["block_key"]], "AND") for i, b in enumerate(blocks)
             if any(ref["use"] for ref in b["term_refs"])]
    if base and base.input_snapshot.get("edited"):
        active = {b["block_key"] for b in blocks if any(ref["use"] for ref in b["term_refs"])}
        tasks = [strip_ids(task) for task in old["tasks"] if set(task["required_blocks"]) <= active]
        if not tasks:
            tasks = [make_task("T1", [b["block_key"]], "AND") for b in blocks if b["block_key"] in active][:1]
    return GENERIC, assemble(blocks, tasks)


def resolve_shared_terms(snapshot, blocks):
    """A component already listed by a project keyword needs no second expansion."""
    keywords = set(snapshot["scope"]["content"]["core_keywords"])
    parts = {part["term"] for part in snapshot.get("concept_spans", {}).get("core_object", [])}
    components = {ref["term"] for block in blocks for ref in block["term_refs"]
                  if ref["source"] == "scope.core_object" and not ref["use"] and ref["relation"] == "original"} & parts
    shared = {}
    for block in blocks:
        refs = block["term_refs"]
        parent = refs[0]["term"]
        if parent not in keywords or not refs[0]["use"]:
            continue
        if not any(ref["origin"] == "graph" and ref["relation"] == "synonym" and
                   not ref.get("stale") and not ref.get("conflict") for ref in refs):
            continue
        for ref in refs:
            if (ref["origin"] == "graph" and ref["relation"] in ("related", "synonym") and
                    ref["term"] in components and not ref.get("conflict") and not ref.get("stale")):
                shared[ref["term"]] = parent
    previous = snapshot.get("shared_terms", {})
    snapshot["shared_terms"] = shared
    gaps = set(snapshot["missing"]) | (set(previous) & components)
    snapshot["missing"] = [term for term in snapshot["anchors"] if term in gaps and term not in shared]


def strip_ids(row):
    return {k: v for k, v in row.items() if k not in ("plan_id", "version")}


def make_task(key, refs, op):
    children = [{"type": "block", "ref": ref, "within_block": "OR"} for ref in refs]
    tree = children[0] if len(children) == 1 else {"type": "bool", "op": op, "children": children}
    return {"task_key": key, "purpose": "核对检索词组", "required_blocks": refs,
            "logical_ast": tree, "optional_variant_refs": [], "filters": {}, "exclusions": [],
            "output_partition": "target_disease_main", "prerequisites": [], "expansion_conditions": []}


def assemble(blocks, tasks):
    unresolved = [{"code": "DECOMPOSITION_REVIEW_REQUIRED", "message": "请核对词组、检索组合和筛选条件。"}]
    for block in blocks:
        for ref in block["term_refs"]:
            if ref.get("conflict") or ref.get("stale"):
                unresolved.append({"code": "TERM_MEANING_UNRESOLVED", "message": "请核对来源或词义：" + ref["term"],
                                   "block_refs": [block["block_key"]]})
    return {"blocks": blocks, "tasks": tasks, "unresolved_items": unresolved,
            "batches": [{"batch_key": "initial", "task_refs": [task["task_key"] for task in tasks],
                         "prerequisites": [], "activation_conditions": [], "status": "planned"}]}


def model_terms(project, base, receipt_id):
    if not receipt_id:
        return []
    try:
        ident = UUID(text(receipt_id, "建议编号", 36))
    except ValueError:
        invalid("建议编号无效")
    receipt = SuggestionReceipt.objects.filter(project=project, status="ready", pk=ident, scope_id=base.scope_id).first()
    scope = project.constraints.order_by("-version").first()
    expected = inputs_for(project, scope)
    expected.update(draft_gaps=base.input_snapshot.get("missing"), template_hash=base.template_hash)
    if not project.external_processing_allowed or not receipt or receipt.inputs != expected or receipt.revision != project.revision:
        raise BusinessError("PLAN_CHANGED", "建议已过期，请重新生成", status=409)
    return [item for item in receipt.result.get("terms", []) if item["source"] == "model"]


@transaction.atomic
def revise_plan(user, plan_id, data, key):
    base = SearchPlan.objects.filter(pk=plan_id).first()
    if not base:
        raise BusinessError("PLAN_NOT_FOUND", "方案不存在或无权访问", status=404)
    project = require_project(user, base.project_id, "write", lock=True)
    bounded_json(data)
    key = text(key, "提交编号", 160)
    digest = fingerprint({"base": str(plan_id), "edits": data})
    previous = SearchPlan.objects.filter(project_id=project.id, created_by=user, idempotency_key=key).first()
    if previous:
        if previous.request_hash != digest:
            raise BusinessError("IDEMPOTENCY_CONFLICT", "提交内容有变化", status=409)
        return previous.creation_response, True
    if not isinstance(data, dict) or set(data) - {"receipt_id", "source_id"} != {"base_version", "content_fingerprint", "blocks", "tasks", "reason"}:
        invalid("请提交草稿版本、词组、任务和修改原因")
    latest_base(project, plan_id)
    old = plan_payload(base)
    if (type(data["base_version"]) is not int or data["base_version"] != base.version or data["content_fingerprint"] != base.content_fingerprint
            or old["applicability"] != "current"):
        raise BusinessError("PLAN_CHANGED", "草稿或研究内容已变化，请重新核对", status=409)
    snapshot = deepcopy(base.input_snapshot)
    snapshot.pop("source_id", None)
    snapshot.update(previous_id=str(base.pk), edited=True, reason=text(data["reason"], "修改原因", 500))
    suggestions = model_terms(project, base, data.get("receipt_id"))
    if data.get("source_id"):
        try:
            source = SearchPlan.objects.filter(project_id=project.id, pk=UUID(text(data["source_id"], "历史草稿", 36))).first()
        except ValueError:
            invalid("历史草稿编号无效")
        if not source or source.created_at > base.created_at:
            invalid("请使用本项目的历史草稿")
        snapshot["source_id"] = str(source.id)
        old = plan_payload(source)
    if not isinstance(data["blocks"], list) or not data["blocks"] or not isinstance(data["tasks"], list) or not data["tasks"]:
        invalid("请至少保留一个词组和一项任务")
    blocks = []
    originals = {b["block_key"]: strip_ids(b) for b in old["blocks"]}
    for row in data["blocks"]:
        if not isinstance(row, dict) or set(row) != {"key", "label", "terms"}:
            invalid("词组格式有误")
        code = text(row["key"], "词组编号", 80)
        label = text(row["label"], "角度名称", 240)
        if not isinstance(row["terms"], list) or not row["terms"]:
            invalid("词组不能为空")
        block = originals.get(code) or group(code, label, label)
        if block["facet_type"] not in GENERIC["facets"]:
            block["facet_type"] = "unresolved"
        prior = {ref["term"]: ref for ref in block["term_refs"]}
        for item in suggestions:
            if item["parent_keyword"] in prior and item["term"] not in prior:
                prior[item["term"]] = {"term": item["term"], "origin": "model", "source": item["source_position"],
                                       "relation": item["relation"], "conflict": item["conflict"], "reason": item["reason"]}
        refs = []
        for term in row["terms"]:
            if not isinstance(term, dict) or set(term) != {"text", "use", "relation"} or type(term["use"]) is not bool:
                invalid("请核对检索词和使用状态")
            word = text(term["text"], "检索词", 200)
            relation = enumeration(term["relation"], ("original", "synonym", "broader", "narrower", "related"), "词义关系")
            ref = prior.get(word)
            if ref and ref.get("origin") == "graph" and not any(
                    row["id"] == ref["source"] for row in snapshot.get("graph", [])):
                ref = {**ref, "stale": True}
            if ref and ref.get("origin") == "model" and (not project.external_processing_allowed or
                    old["scope_fingerprint"] != base.scope_fingerprint):
                ref = {**ref, "stale": True}
            if not ref or ref["relation"] != relation:
                ref = {"term": word, "source": "manual", "origin": "user_term", "relation": relation}
            if ref.get("conflict") or ref.get("stale"):
                if term["use"]:
                    invalid("请先核实冲突或过期的词语")
            refs.append({**ref, "use": term["use"]})
        if len({r["term"].casefold() for r in refs}) != len(refs):
            invalid("同一组中有重复词，请合并")
        block.update(label=label, term_refs=refs)
        blocks.append(block)
    for block in blocks:
        chosen = [r for r in block["term_refs"] if r["use"]]
        if len({r["subclass"] for r in chosen if r.get("subclass")}) > 1:
            invalid("相反的研究结局请分开检索")
        if len(chosen) > 1 and any(r["relation"] in ("broader", "narrower", "related") for r in chosen):
            invalid("上位词、下位词和相关词请单独补查")
    active = {b["block_key"] for b in blocks if any(r["use"] for r in b["term_refs"])}
    tasks = []
    for task in data["tasks"]:
        if not isinstance(task, dict) or set(task) != {"key", "groups", "op"}:
            invalid("请核对任务组合")
        keys = task["groups"]
        if not isinstance(keys, list) or not keys or any(not isinstance(k, str) or k not in active for k in keys):
            invalid("每项任务都需要至少一个已选词组")
        if len(set(keys)) != len(keys):
            invalid("同一任务中词组重复")
        tasks.append(make_task(text(task["key"], "任务编号", 80), keys, enumeration(task["op"], ("AND", "OR"), "组合方式")))
    kept = {r["term"] for b in blocks for r in b["term_refs"]}
    deleted = {r["term"] for b in old["blocks"] for r in b["term_refs"]} - kept
    deleted.update(set(snapshot.get("anchors", [])) - kept)
    snapshot["missing"] = [word for word in snapshot.get("missing", []) if word in kept]
    snapshot["missing"] = [word for word in snapshot["missing"] if not any(
        item["parent_keyword"] == word and item["term"] in kept for item in suggestions)]
    snapshot["omitted"] = sorted((set(snapshot.get("omitted", [])) | deleted) - kept)
    resolve_shared_terms(snapshot, blocks)
    template = GENERIC
    return store_plan(user, project, key, digest, snapshot, template, assemble(blocks, tasks), base)
