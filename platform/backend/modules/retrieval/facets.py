from django.db import transaction
from django.db.models import OuterRef, Subquery

from config.errors import BusinessError
from modules.core import fingerprint
from modules.identity.services import audit
from modules.knowledge.services import graph_terms_for
from modules.projects.validation import invalid, text
from .models import FacetTemplateTransition, SearchFacetProposalSet, SearchStrategyTemplateVersion


def create_template(actor, data):
    if not actor.has_perm("retrieval.add_searchstrategytemplateversion"):
        raise BusinessError("FORBIDDEN", "无模板创建权限", status=403)
    domain = text(data.get("domain_code"), "领域编码", 80)
    version = data.get("version")
    if not domain.isascii() or not domain.replace("-", "").replace("_", "").isalnum():
        invalid("领域编码须为字母、数字、连字符或下划线")
    if type(version) is not int or not 1 <= version <= 2147483647:
        invalid("模板版本须为正整数")
    label = text(data.get("label"), "领域名称", 120)
    triggers = data.get("triggers")
    facets = data.get("facets")
    if not isinstance(triggers, list) or not 1 <= len(triggers) <= 50:
        invalid("模板需提供 1–50 个匹配词")
    if not isinstance(facets, list) or not 1 <= len(facets) <= 30:
        invalid("模板需提供 1–30 个分面")
    normalized = []
    for item in facets:
        if not isinstance(item, dict):
            invalid("分面必须是对象")
        normalized.append({key: text(item.get(key), key, limit) for key, limit in (
            ("key", 80), ("label", 120), ("relation", 80), ("question", 500))})
    if len({item["key"] for item in normalized}) != len(normalized):
        invalid("模板分面键不能重复")
    definition = {"label": label, "triggers": [text(term, "匹配词", 120) for term in triggers],
                  "facets": normalized}
    with transaction.atomic():
        template, created = SearchStrategyTemplateVersion.objects.get_or_create(
            domain_code=domain, version=version, defaults={"definition": definition, "created_by": actor})
        if not created:
            raise BusinessError("FACET_TEMPLATE_VERSION_EXISTS", "请使用新的模板版本", status=409)
        audit(actor, "facet_template.create", template.pk)
    return template


@transaction.atomic
def transition_template(actor, template_id, state, reason):
    rules = {"reviewed": ("draft", "review_facet_template"),
             "published": ("reviewed", "publish_facet_template"),
             "retired": ("published", "publish_facet_template")}
    if state not in rules:
        invalid("模板状态变更无效")
    previous_state, permission = rules[state]
    if not actor.has_perm(f"retrieval.{permission}"):
        raise BusinessError("FORBIDDEN", "无模板操作权限", status=403)
    template = SearchStrategyTemplateVersion.objects.select_for_update().filter(pk=template_id).first()
    if not template:
        raise BusinessError("FACET_TEMPLATE_NOT_FOUND", "模板不存在", status=404)
    previous = template.transitions.last()
    if (previous.state if previous else "draft") != previous_state:
        raise BusinessError("FACET_TEMPLATE_STATE_CONFLICT", "模板当前状态不允许此操作", status=409)
    if state == "published" and previous.actor_id == actor.pk:
        raise BusinessError("FACET_TEMPLATE_SEPARATION_REQUIRED", "审核人与发布人须不同", status=409)
    result = FacetTemplateTransition.objects.create(
        template=template, state=state, actor=actor, reason=text(reason, "审核或发布依据", 500))
    audit(actor, f"facet_template.{state}", template.pk)
    return result


def proposal_basis(project, scope, content):
    inputs = {"name": project.name, "direction": scope.direction, "keywords": scope.core_keywords}
    return fingerprint({"inputs": inputs, "proposal": content})


def proposal_for(project, scope):
    """Build from saved inputs and currently accessible graph rows only."""
    keywords = scope.core_keywords
    searchable = " ".join([project.name, scope.direction, *keywords]).casefold()
    state = FacetTemplateTransition.objects.filter(template_id=OuterRef("pk")).order_by("-pk")
    templates = SearchStrategyTemplateVersion.objects.annotate(
        current_state=Subquery(state.values("state")[:1])).filter(
        current_state="published").order_by("domain_code", "-version")
    domains = {}
    seen_domains = set()
    for template in templates:
        definition = template.definition
        if template.domain_code in seen_domains:
            continue
        seen_domains.add(template.domain_code)
        matched = sorted({term for term in definition["triggers"] if term.casefold() in searchable})
        if matched:
            domains[template.domain_code] = {
                "domain_code": template.domain_code, "label": definition["label"],
                "template_id": template.pk, "template_version": template.version,
                "matched_terms": matched,
                "facets": [{**facet, "source": "template", "anchor_candidates": keywords,
                            "boundary": "检索维度建议，待用户确认"} for facet in definition["facets"]],
            }
    ranked = sorted(domains.values(), key=lambda item: (-len(item["matched_terms"]), item["domain_code"]))
    edges = [{**{key: row[key] for key in ("id", "term", "parent_keyword", "relation", "graph_version",
                                          "source_position", "license")},
              "source": "graph", "boundary": "一跳术语关联，待人工核查"}
             for row in graph_terms_for(project.pk, keywords) if row["relation"] == "related"]
    content = {"status": "suggested" if ranked else "manual_definition",
               "domains": ranked[:3], "graph_candidates": edges, "core_object_candidates": keywords,
               "model_calls": 0}
    basis = proposal_basis(project, scope, content)
    proposal, _ = SearchFacetProposalSet.objects.get_or_create(
        project_id=project.pk, input_fingerprint=fingerprint({"basis": basis, "revision": project.revision}),
        defaults={"project_revision": project.revision, "content": content})
    return {"id": proposal.pk, "project_revision": proposal.project_revision,
            "input_fingerprint": proposal.input_fingerprint, "basis_fingerprint": basis, **proposal.content}


def generate_after_creation(event):
    from modules.projects.models import Project

    project = Project.objects.get(pk=event.stream_id)
    scope = project.constraints.filter(pk=event.payload["constraint_id"]).first()
    if project.revision == event.stream_seq and scope is not None:
        proposal_for(project, scope)
