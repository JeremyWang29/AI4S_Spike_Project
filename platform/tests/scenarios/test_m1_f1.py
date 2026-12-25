from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase

from modules.knowledge.services import import_graph_terms
from modules.retrieval.models import SearchFacetProposalSet


class FacetTemplateScenarios(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user("facet-owner")
        self.reviewer = users.create_user("facet-reviewer")
        self.publisher = users.create_user("facet-publisher")
        self.reviewer.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="retrieval",
            codename__in=("add_searchstrategytemplateversion", "review_facet_template", "publish_facet_template")))
        self.publisher.user_permissions.add(Permission.objects.get(
            content_type__app_label="retrieval", codename="publish_facet_template"))

    def post_as(self, actor, path, data, **headers):
        self.client.force_login(actor)
        return self.client.post(path, data, content_type="application/json", **headers)

    def create_project(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.post_as(self.owner, "/api/v1/projects", {
                "name": "铁死亡介导癌症放疗抵抗", "direction": "肿瘤放射生物学",
                "core_keywords": ["铁死亡", "放疗抵抗"], "expected_revision": 0,
            }, HTTP_IDEMPOTENCY_KEY="facet-project")
        self.assertEqual(response.status_code, 201, response.content)
        return SearchFacetProposalSet.objects.get().project_id

    def template(self, version, domain="life-science"):
        response = self.post_as(self.reviewer, "/api/v1/admin/facet-templates", {
            "domain_code": domain, "version": version, "label": "生命科学",
            "triggers": ["铁死亡"], "facets": [
                {"key": "intervention", "label": "暴露或干预", "relation": "intervention",
                 "question": "关注哪类干预？"},
            ],
        })
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()["id"]

    def transition(self, user, template, state):
        return self.post_as(user, f"/api/v1/admin/facet-templates/{template}/transitions",
                            {"state": state, "reason": "测试审核依据"})

    def publish(self, template):
        self.assertEqual(self.transition(self.reviewer, template, "reviewed").status_code, 200)
        self.assertEqual(self.transition(self.reviewer, template, "published").status_code, 409)
        self.assertEqual(self.transition(self.publisher, template, "published").status_code, 200)

    def test_creation_generates_once_and_only_published_versions_are_suggested(self):
        template = self.template(1)
        project_id = self.create_project()
        path = f"/api/v1/projects/{project_id}/search-facet-proposals/latest"
        first = SearchFacetProposalSet.objects.get()
        self.assertEqual(first.content["status"], "manual_definition")
        self.assertEqual(self.create_project(), project_id)
        self.publish(template)
        self.client.force_login(self.owner)
        result = self.client.get(path).json()
        self.assertEqual(result["domains"][0]["template_version"], 1)
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(self.client.get(path).json()["id"], result["id"])
        self.publish(self.template(2))
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(path).json()["domains"][0]["template_version"], 2)
        first.refresh_from_db()
        self.assertEqual(first.content["status"], "manual_definition")

    def test_graph_provenance_and_project_privacy(self):
        project_id = self.create_project()
        row = {"concept_id": "c1", "source_position": "fixture:1", "term": "关联词",
               "parent_keyword": "铁死亡", "relation": "related"}
        import_graph_terms(project_id, "v1", "fixture", [row])
        path = f"/api/v1/projects/{project_id}/search-facet-proposals/latest"
        self.assertEqual(self.client.get(path).json()["graph_candidates"][0]["source_position"], "fixture:1")
        import_graph_terms(project_id, "v2", "fixture", [])
        self.assertEqual(self.client.get(path).json()["graph_candidates"], [])
        self.client.force_login(self.reviewer)
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_real_topic_through_project_facet_scope_terms_and_plan_endpoints(self):
        from copy import deepcopy
        from unittest.mock import patch

        self.publish(self.template(1))
        project_id = self.create_project()
        root = f"/api/v1/projects/{project_id}"
        proposal = self.client.get(f"{root}/search-facet-proposals/latest").json()
        decision = self.post_as(self.owner, f"{root}/search-facet-decisions", {
            "expected_revision": proposal["project_revision"], "expected_decision_version": 0,
            "input_fingerprint": proposal["input_fingerprint"], "domain_codes": ["life-science"],
            "items": [{"source_key": "life-science:intervention", "label": "放疗", "use": "expansion"},
                      {"label": "食管鳞癌", "use": "core", "is_core_object": True}],
        }, HTTP_IDEMPOTENCY_KEY="walkthrough-facets")
        self.assertEqual(decision.status_code, 201, decision.content)
        scope_path = f"{root}/scope"
        scope = self.client.get(scope_path).json()
        ref = scope["facet_context"]["ref"]
        self.assertEqual(ref["id"], decision.json()["id"])
        details = deepcopy(scope["scope"]["details"])
        fields = dict(object="食管鳞癌", mechanism="铁死亡（待核查）", method="放疗",
                      outcome="放疗抵抗", context="食管鳞癌放疗研究")
        for key, value in fields.items():
            details["research_fields"][key] = {"status": "answered", "text": value, "selected": []}
        details["semantic_review"] = "核查研究范围及原始术语"
        for term in details["candidates"]:
            term["decision"] = "accepted"
        saved = self.post_as(self.owner, scope_path, {
            "expected_revision": scope["project_revision"], "action": "save", "details": details,
        }, HTTP_IDEMPOTENCY_KEY="walkthrough-save")
        self.assertEqual(saved.status_code, 200, saved.content)
        with patch("modules.projects.suggestions.http_generate") as model:
            terms = self.post_as(self.owner, f"{scope_path}/suggestions", {
                "expected_revision": saved.json()["project_revision"],
            })
            self.assertEqual(terms.status_code, 200, terms.content)
            model.assert_not_called()
        confirmed = self.post_as(self.owner, scope_path, {
            "expected_revision": saved.json()["project_revision"], "action": "confirm",
            "details": saved.json()["scope"]["details"], "facet_decision_ref": ref,
        }, HTTP_IDEMPOTENCY_KEY="walkthrough-confirm")
        self.assertEqual(confirmed.status_code, 200, confirmed.content)
        self.assertEqual(confirmed.json()["scope"]["facet_decision_ref"], ref)
        plan_path = f"{root}/search-plans"
        inputs = self.client.get(plan_path).json()["inputs"]
        plan = self.post_as(self.owner, plan_path, {"expected_revision": 0, **inputs},
                            HTTP_IDEMPOTENCY_KEY="walkthrough-plan")
        self.assertEqual(plan.status_code, 201, plan.content)
        self.assertEqual(plan.json()["input_snapshot"]["scope"]["content"]["facet_decision_ref"], ref)

    def test_bulk_only_confirms_selected_optional_facets(self):
        self.publish(self.template(1))
        self.publish(self.template(1, "general"))
        project_id = self.create_project()
        root = f"/api/v1/projects/{project_id}"
        proposal = self.client.get(f"{root}/search-facet-proposals/latest").json()
        path = f"{root}/search-facet-decisions"
        key = "life-science:intervention"
        body = {"expected_revision": proposal["project_revision"], "expected_decision_version": 0,
                "input_fingerprint": proposal["input_fingerprint"], "domain_codes": ["life-science", "general"],
                "bulk_ids": [key], "items": [{"source_key": key, "label": "暴露或干预", "use": "expansion"}]}
        blocked = {**body, "items": [{**body["items"][0], "use": "core", "is_core_object": True}]}
        self.assertEqual(self.post_as(self.owner, path, blocked, HTTP_IDEMPOTENCY_KEY="blocked").status_code, 422)
        result = self.post_as(self.owner, path, body, HTTP_IDEMPOTENCY_KEY="chosen")
        self.assertEqual(result.status_code, 201, result.content)
        self.assertEqual([item["source_key"] for item in result.json()["items"]], [key])
        self.assertEqual(self.post_as(self.owner, path, body, HTTP_IDEMPOTENCY_KEY="chosen")["Idempotent-Replay"], "true")
        self.assertIsNone(self.client.get(f"{root}/search-plans").json()["inputs"])

    def test_combined_decision_preserves_edits_replays_and_rejects_stale_save(self):
        for domain in ("life-science", "general"):
            self.publish(self.template(1, domain))
        project_id = self.create_project()
        root = f"/api/v1/projects/{project_id}"
        proposal = self.client.get(f"{root}/search-facet-proposals/latest").json()
        path = f"{root}/search-facet-decisions"
        body = {
            "expected_revision": proposal["project_revision"], "expected_decision_version": 0,
            "input_fingerprint": proposal["input_fingerprint"], "domain_codes": ["life-science", "general"],
            "items": [
                {"source_key": "life-science:intervention", "label": "放疗", "use": "expansion"},
                {"source_key": "general:intervention", "label": "其他干预", "use": "not_in_scope"},
                {"label": "食管鳞癌", "use": "core", "is_core_object": True},
            ],
        }
        def submit(key, data=body):
            return self.post_as(self.owner, path, data, HTTP_IDEMPOTENCY_KEY=key)

        self.assertEqual(submit("missing-core", {**body, "items": body["items"][:2]}).status_code, 422)
        first = submit("first")
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(submit("first")["Idempotent-Replay"], "true")
        self.assertEqual(submit("stale-version").status_code, 409)
        self.assertEqual(submit("stale-proposal", {**body, "expected_decision_version": 1,
                                                "input_fingerprint": "expired"}).status_code, 409)
        self.assertEqual(self.post_as(self.reviewer, path, body, HTTP_IDEMPOTENCY_KEY="foreign").status_code, 404)
        self.client.force_login(self.owner)
        decision = self.client.get(f"{path}/current").json()["decision"]
        self.assertEqual([entry["label"] for entry in decision["items"]], ["放疗", "其他干预", "食管鳞癌"])
        self.assertEqual(len(decision["domains"]), 2)
        self.assertEqual(decision["items"][-1]["source"], {"source": "user"})
