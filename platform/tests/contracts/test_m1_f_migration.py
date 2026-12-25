from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

from modules.projects.models import ResearchConstraint
from modules.retrieval.models import SearchFacetDecisionVersion, SearchPlan


class FacetMigrationTests(TransactionTestCase):
    def test_legacy_confirmed_scope_and_draft_survive_upgrade(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        before = [("projects", "0005_project_external_processing_allowed_feedbackobject_and_more"),
                  ("retrieval", "0001_initial"), ("knowledge", "0002_graphterm")]
        try:
            executor.migrate(before)
            apps = executor.loader.project_state(before).apps
            owner = apps.get_model("auth", "User").objects.create(username="legacy-facet-owner")
            project = apps.get_model("projects", "Project").objects.create(
                owner_id=owner.pk, name="铁死亡介导癌症放疗抵抗")
            details = {"answers": {"object": "食管鳞癌"}, "semantic_review": "原范围核查"}
            scope = apps.get_model("projects", "ResearchConstraint").objects.create(
                project_id=project.pk, status="confirmed", confirmed_at=timezone.now(),
                direction="肿瘤放射生物学", core_keywords=["铁死亡"], details=details)
            concept = apps.get_model("knowledge", "ConceptVersion").objects.create(
                project_id=project.pk, scope_id=scope.pk, version=1, fingerprint="old",
                content={"terms": ["铁死亡"]})
            snapshot = {"scope": {"id": str(scope.pk), "content": details}}
            plan = apps.get_model("retrieval", "SearchPlan").objects.create(
                project_id=project.pk, scope_id=scope.pk, scope_version=1, scope_fingerprint="old",
                concept_id=concept.pk, concept_version=1, concept_fingerprint="old", template_id="legacy",
                template_version=1, template_hash="old", input_snapshot=snapshot, content_fingerprint="old",
                idempotency_key="legacy", request_hash="legacy", created_by_id=owner.pk)
        finally:
            MigrationExecutor(connection).migrate(latest)
        restored = ResearchConstraint.objects.get(pk=scope.pk)
        self.assertEqual(restored.status, "confirmed")
        self.assertEqual(restored.details, details)
        self.assertIsNone(restored.facet_decision_ref)
        self.assertEqual(SearchPlan.objects.get(pk=plan.pk).input_snapshot, snapshot)
        self.assertFalse(SearchFacetDecisionVersion.objects.filter(project_id=project.pk).exists())
