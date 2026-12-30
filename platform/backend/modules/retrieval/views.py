from django.http import JsonResponse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from .services import create_plan, read_plan, list_plans
from .facets import create_template, proposal_for, transition_template
from .facet_decisions import current_decision, save_decision
from .task_questions import answer_question
from modules.identity.authorization import require_project
from modules.projects.validation import bounded_json, invalid


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def collection(request, project_id):
    if request.method == "GET": return JsonResponse(list_plans(request.user, project_id))
    data, replay = create_plan(request.user, project_id, request.data, request.headers.get("Idempotency-Key", "").strip())
    response = JsonResponse(data, status=201)
    if replay: response["Idempotent-Replay"] = "true"
    return response


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def revise(request, plan_id):
    from .drafts import revise_plan
    result, replay = revise_plan(request.user, plan_id, request.data, request.headers.get("Idempotency-Key", ""))
    response = JsonResponse(result, status=201)
    if replay:
        response["Idempotent-Replay"] = "true"
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def detail(request, plan_id):
    return JsonResponse(read_plan(request.user, plan_id))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def task_answer(request, plan_id):
    return JsonResponse(answer_question(request.user, plan_id, request.data,
                                        request.headers.get("Idempotency-Key", "").strip()))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def latest_facet_proposal(request, project_id):
    project = require_project(request.user, project_id)
    scope = project.constraints.order_by("-version").first()
    if scope is None:
        return JsonResponse({"status": "manual_definition", "domains": [], "graph_candidates": [],
                             "core_object_candidates": [], "model_calls": 0})
    return JsonResponse(proposal_for(project, scope))


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def facet_decisions(request, project_id):
    if request.method == "GET":
        return JsonResponse({"decision": current_decision(request.user, project_id)})
    result, replay = save_decision(request.user, project_id, request.data,
                                   request.headers.get("Idempotency-Key", "").strip())
    response = JsonResponse(result, status=201)
    if replay:
        response["Idempotent-Replay"] = "true"
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def current_facet_decision(request, project_id):
    return JsonResponse({"decision": current_decision(request.user, project_id)})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def facet_templates(request):
    if not isinstance(request.data, dict):
        invalid("模板必须是对象")
    bounded_json(request.data)
    template = create_template(request.user, request.data)
    return JsonResponse({"id": template.pk, "state": "draft"}, status=201)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def facet_template_transition(request, template_id):
    if not isinstance(request.data, dict) or not isinstance(request.data.get("state"), str):
        invalid("模板状态变更无效")
    result = transition_template(request.user, template_id, request.data["state"], request.data.get("reason"))
    return JsonResponse({"id": template_id, "state": result.state})
