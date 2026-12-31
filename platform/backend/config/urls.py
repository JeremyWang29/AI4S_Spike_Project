from django.urls import path
from modules.projects import views
from modules.identity import views as identity
from modules.retrieval import views as retrieval
from modules.projects import suggestions, feedback
from modules.knowledge import reviews
from modules.knowledge.editor import graph

urlpatterns = [
    path("api/v1/projects/<uuid:project_id>/graph-proposals", reviews.proposals),
    path("api/v1/graph-reviews", reviews.queue),
    path("api/v1/graph-reviews/<uuid:proposal_id>", reviews.decide),
    path("api/v1/projects/<uuid:project_id>/graph-terms", graph),
    path("api/v1/projects/<uuid:project_id>/search-facet-proposals/latest", retrieval.latest_facet_proposal),
    path("api/v1/projects/<uuid:project_id>/search-facet-decisions", retrieval.facet_decisions),
    path("api/v1/projects/<uuid:project_id>/search-facet-decisions/current", retrieval.current_facet_decision),
    path("api/v1/admin/facet-templates", retrieval.facet_templates),
    path("api/v1/admin/facet-templates/<int:template_id>/transitions", retrieval.facet_template_transition),
    path("api/v1/projects/<uuid:project_id>/scope/suggestions", suggestions.recommend),
    path("api/v1/projects/<uuid:project_id>/scope/external-processing", suggestions.external_processing),
    path("api/v1/projects/<uuid:project_id>/feedback", feedback.endpoint),
    path("api/v1/projects/<uuid:project_id>/search-plans", retrieval.collection),
    path("api/v1/search-plans/<uuid:plan_id>", retrieval.detail),
    path("api/v1/search-plans/<uuid:plan_id>/revisions", retrieval.revise),
    path("api/v1/search-plans/<uuid:plan_id>/task-answers", retrieval.task_answer),
    path("api/v1/health", views.health),
    path("api/v1/session/login", identity.session_login),
    path("api/v1/session/logout", identity.session_logout),
    path("api/v1/accounts/issue", identity.issue),
    path("api/v1/accounts/redeem", identity.redeem),
    path("api/v1/session/revoke", identity.revoke),
    path("api/v1/projects/<uuid:project_id>/scope", views.scope),
    path("api/v1/projects/<uuid:project_id>/members", views.members),
    path("api/v1/projects/<uuid:project_id>/projection/rebuild", views.recover_projection),
    path("api/v1/projects/<uuid:project_id>/tasks/<uuid:task_id>/retry", views.recover_task),
    path("api/v1/projects/<uuid:project_id>/files/<uuid:material_id>", views.material_file),
    path("api/v1/projects", views.projects_collection),
    path("api/v1/projects/<uuid:project_id>/status", views.project_status),
    path("api/v1/projects/<uuid:project_id>/gold/evaluate", views.evaluate_gold),
    path("api/v1/projects/<uuid:project_id>/retrieval/compile", views.compile_retrieval),
    path("api/v1/projects/<uuid:project_id>/retrieval/manual-runs", views.record_manual_run),
    path("api/v1/projects/<uuid:project_id>/materials/import-summary", views.import_summary),
    path("api/v1/projects/<uuid:project_id>/evidence", views.add_evidence),
    path("api/v1/projects/<uuid:project_id>/navigation", views.navigation),
    path("api/v1/projects/<uuid:project_id>/candidates", views.create_candidate),
    path("api/v1/projects/<uuid:project_id>/decisions", views.create_decision),
    path("api/v1/projects/<uuid:project_id>/contributions/validate", views.validate_contribution),
    path("api/v1/projects/<uuid:project_id>/models/status", views.model_status),
    path("api/v1/projects/<uuid:project_id>/tasks/<uuid:task_id>", views.task_status),
]
