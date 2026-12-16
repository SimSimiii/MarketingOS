"""The user-triggered relevance dossier HTTP lifecycle."""

import json
import time
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

import app.api.routes.market as market_routes
from app.knowledge.ledger import EvidenceContext
from app.knowledge.store import ArtifactScope, ArtifactStore
from app.market.audience_discovery import product_fingerprint
from app.market.audience_research import AudienceProblem, AudienceResearch
from app.market.claims import ClaimAxis
from app.market.demand import AudienceSegment, DemandMap, audience_fingerprint
from app.market.positioning import AxisReading, PositioningMap, Territory
from app.market.qualification import (
    AudienceDefinition,
    CompanyQualification,
    qualification_identity,
)
from app.market.radar import MarketSnapshot
from app.market.store import MarketStore
from app.models.market import ProspectRow
from app.services import market_service
from tests.api.conftest import await_terminal_status
from tests.api.test_knowledge_base import compile_for_brand


def make_brand(client: TestClient) -> dict:
    response = client.post("/api/brands", json={"name": "Relevance API"})
    assert response.status_code == 201, response.text
    return response.json()


def test_missing_catalogue_explains_derivation_after_compilation(client, engine):
    brand = make_brand(client)
    compile_for_brand(engine, brand["id"])
    response = client.get(f"/api/market/{brand['id']}/capability-profile")
    assert response.status_code == 404
    assert "derive" in response.json()["detail"]
    assert "audience mapping" in response.json()["detail"]


def prepare_inputs(engine, brand_id: str) -> None:
    compile_for_brand(engine, brand_id)
    with Session(engine) as session:
        store = MarketStore(session)
        store.save_research(
            UUID(brand_id),
            AudienceResearch(
                audience_name="Repair shops",
                candidate_kind="adjacent",
                problems=[
                    AudienceProblem(
                        id="P1",
                        statement="Warranty questions consume the first hour of every day.",
                        cost="one hour every day",
                    )
                ],
            ),
            None,
        )
        store.save_scan(
            UUID(brand_id),
            MarketSnapshot(
                positioning=PositioningMap(
                    readings=[
                        AxisReading(
                            axis=ClaimAxis.SPEED, territory=Territory.OPEN
                        )
                    ],
                    rivals_profiled=2,
                )
            ),
        )


def await_market_job(client: TestClient, brand_id: str) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        body = client.get(f"/api/market/{brand_id}/job").json()
        if body and body["state"] != "running":
            return body
        time.sleep(0.02)
    raise AssertionError("market job did not finish")


def answer() -> str:
    return json.dumps(
        {
            "orientation": "Release-note automation for teams losing time to manual updates.",
            "defining_need_fit": {
                "status": "addressed", "evidence_ids": ["E1"],
                "why": "The verified outcome covers the complete release-note workflow.",
            },
            "ranked_relevance": [
                {
                    "evidence_id": "E1",
                    "band": "LEAD",
                    "why": "The measured outcome directly addresses the researched time cost.",
                    "problem_ids": ["P1"],
                }
            ],
            "problem_fits": [
                {
                    "problem_id": "P1",
                    "verdict": "SOLVED",
                    "evidence_ids": ["E1"],
                }
            ],
        }
    )


def test_closed_dossier_model_override_does_not_pin_an_unused_web_research_role(client, engine, provider, monkeypatch):
    monkeypatch.setattr(market_routes, "engine", engine)
    market_service._jobs.clear()
    brand = make_brand(client)
    prepare_inputs(engine, brand["id"])
    provider.set_default("relevance_analyst", answer())
    response = client.post(f"/api/market/{brand['id']}/audience/relevance", json={
        "segment": "Repair shops", "model": "gpt-5.6-sol",
    })
    assert response.status_code == 202, response.text
    assert await_market_job(client, brand["id"])["state"] == "done"
    request = provider.requests_for("relevance_analyst")[0]
    assert request.model == "gpt-5.6-sol" and request.tools == []
    assert provider.calls_by_role["material_researcher"] == 0


def test_manual_dossier_uses_confirmed_scope_even_without_research_observations(
    client, engine, provider, monkeypatch,
):
    monkeypatch.setattr(market_routes, "engine", engine)
    brand = make_brand(client)
    brand_id = UUID(brand["id"])
    prepare_inputs(engine, str(brand_id))
    description = {
        "name": "Repair shops",
        "organization": "Repair shops with a local storefront",
        "workflow": "Posting repair updates by hand",
        "need": "Send repair updates sooner",
        "trigger": "A repair is completed",
    }
    assert client.post(f"/api/market/{brand_id}/audience/segments", json=description).status_code == 201
    with Session(engine) as session:
        store = MarketStore(session)
        selected = store.latest_map(brand_id).named(description["name"])
        store.save_research(brand_id, AudienceResearch(
            audience_name=selected.name, audience_fingerprint=audience_fingerprint(selected),
            candidate_kind="core",
        ), store.latest_map_row(brand_id))
    proposal = json.loads(answer())
    proposal["problem_fits"] = []
    proposal["defining_need_fit"] = {
        "status": "partial", "evidence_ids": ["E1"],
        "supported_core_workflow": description["need"],
        "unverified_requirements": ["Guarantee updates within one minute."],
        "caveat": "The evidence makes no timing guarantee.",
    }
    provider.set_default("relevance_analyst", json.dumps(proposal))
    response = client.post(f"/api/market/{brand_id}/audience/relevance", json={"segment": description["name"]})
    assert response.status_code == 202, response.text
    assert await_market_job(client, str(brand_id))["state"] == "done"
    prompt = provider.requests_for("relevance_analyst")[0].system_prompt
    assert all(value in prompt for key, value in description.items() if key != "name")
    saved = client.get(f"/api/market/{brand_id}/audience/relevance/latest", params={"segment": description["name"]}).json()
    fit = saved["dossier"]["defining_need_fit"]
    assert fit["status"] == "addressed"
    assert fit["unverified_requirements"] == []
    assert "Guarantee updates within one minute." in fit["decision_gaps"]


@pytest.mark.parametrize("old_receipt", [False, True])
def test_recovery_attempt_receipt_survives_only_unchanged_inputs(client, engine, provider, monkeypatch, old_receipt):
    monkeypatch.setattr(market_routes, "engine", engine)
    market_service._jobs.clear()
    brand = make_brand(client)
    brand_id = UUID(brand["id"])
    prepare_inputs(engine, brand["id"])
    provider.set_default("relevance_analyst", answer())
    endpoint = f"/api/market/{brand_id}/audience/relevance"
    assert client.post(endpoint, json={"segment": "Repair shops"}).status_code == 202
    assert await_market_job(client, str(brand_id))["state"] == "done"
    with Session(engine) as db:
        store = MarketStore(db)
        dossier = store.latest_dossier(brand_id, "Repair shops")[1]
        store.save_dossier(brand_id, dossier.model_copy(update={
            "verified_product_questions": ["Official configuration already checked."],
            "interpretation_version": 25 if old_receipt else dossier.interpretation_version,
        }))
    assert client.post(endpoint + "/rebuild", json={"segment": "Repair shops"}).status_code == 202
    assert await_market_job(client, str(brand_id))["state"] == "done"
    with Session(engine) as db:
        store = MarketStore(db)
        assert bool(store.latest_dossier(brand_id, "Repair shops")[1].verified_product_questions) is not old_receipt
        research = store.latest_research(brand_id, "Repair shops")[1]
        store.save_research(brand_id, research, None)
    assert client.post(endpoint + "/rebuild", json={"segment": "Repair shops"}).status_code == 202
    assert await_market_job(client, str(brand_id))["state"] == "done"
    with Session(engine) as db:
        assert not MarketStore(db).latest_dossier(brand_id, "Repair shops")[1].verified_product_questions
    assert provider.calls_by_role["material_researcher"] == 0


@pytest.mark.parametrize("replacement", ["same", "changed", "omitted"])
def test_dossier_rebinds_only_current_product_proof_and_reuses_buyer_research(
    client, engine, provider, monkeypatch, replacement,
):
    monkeypatch.setattr(market_routes, "engine", engine)
    market_service._jobs.clear()
    brand_id = UUID(make_brand(client)["id"])
    audience = "Repair shops"
    prepare_inputs(engine, str(brand_id))
    scope = ArtifactScope(brand_id=brand_id)
    source_cache = [{"url": "https://example.test/repair", "content": "Saved market evidence."}]
    with Session(engine) as db:
        service = market_service.MarketService(db)
        artifact_store = ArtifactStore(db)
        artifacts = artifact_store.load(scope).artifacts
        integration = artifacts.evidence.entries[1]
        integration.source = "https://notewright.example/"
        integration.context = EvidenceContext(
            subject="Notewright", source_kind="official_documentation", claim_scope="capability",
        )
        artifact_store.save(scope, artifacts, "same pages")
        _, profile = service.ensure_capability_profile(brand_id)
        original_id = profile.capabilities[0].id
        segment = AudienceSegment(
            name=audience, organization="Repair business", workflow="Publish release notes",
            need="Read changes from GitHub and GitLab",
            definition=AudienceDefinition(required_product_capabilities=[original_id]),
        )
        other = segment.model_copy(update={
            "name": "A different buyer", "organization": "An unrelated team", "workflow": "Audit a repository",
        })
        old_map = service.store.save_map(brand_id, DemandMap(
            segments=[segment, other], product_fingerprint=product_fingerprint(profile),
            source_cache=source_cache,
        ))
        research = AudienceResearch(
            audience_name=audience, audience_fingerprint=audience_fingerprint(segment),
            candidate_kind="adjacent", definition=segment.definition,
            problems=[AudienceProblem(id="P1", statement="Preparing release notes takes an hour.")],
        )
        old_research_id = service.store.save_research(brand_id, research, old_map).id
        if replacement == "changed":
            integration.verbatim = "Connect GitHub and GitLab using the Notewright API."
        elif replacement == "omitted":
            artifacts.evidence.entries.remove(integration)
        artifact_store.save(scope, artifacts, "same pages")
        _, current = service.ensure_capability_profile(brand_id)
        current_ids = [item.id for item in current.capabilities]
        assert (original_id in current_ids) is (replacement == "same")

    provider.set_default("relevance_analyst", answer())
    provider.set_default("audience_cartographer", json.dumps({"candidates": [{
        "candidate_id": 0, "required_product_capabilities": current_ids,
        "reason": "Check Git repository support in the new catalogue.",
    }]}))
    endpoint = f"/api/market/{brand_id}/audience/relevance"
    assert client.post(endpoint, json={"segment": audience}).status_code == 202
    assert await_market_job(client, str(brand_id))["state"] == "done"
    assert client.post(endpoint, json={"segment": audience}).json()["state"] == "done"
    assert provider.calls_by_role["audience_cartographer"] == (replacement != "same")
    assert provider.calls_by_role["audience_researcher"] == 0
    assert provider.calls_by_role["relevance_analyst"] == 1
    assert all(call.tools == [] for call in provider.requests_for("audience_cartographer"))
    with Session(engine) as db:
        service = market_service.MarketService(db)
        receipt = service.relevance_status(brand_id, audience)
        current_map = service.store.compiled_map(brand_id)
        updated = current_map.named(audience)
        saved, reused = service.store.latest_research(brand_id, audience)
        assert receipt.status == "current"
        assert receipt.dossier.knowledge_id == current.knowledge_id
        assert receipt.dossier.audience_research_id == saved.id
        assert updated.name == audience
        assert (updated.organization, updated.workflow, updated.need) == (segment.organization, segment.workflow, segment.need)
        assert current_map.source_cache == source_cache
        assert current_map.named(other.name).definition == other.definition
        assert reused.problems[0].statement == research.problems[0].statement
        assert reused.researched_at == research.researched_at
        assert reused.definition.required_product_capabilities == (current_ids or [original_id])
        assert (saved.id != old_research_id) is (replacement == "changed")
        assert (receipt.dossier.recommendation.readiness == "DISCOVERY_ONLY") is (replacement == "omitted")
    if replacement == "omitted":
        assert client.post(endpoint + "/rebuild", json={"segment": audience}).status_code == 202
        assert await_market_job(client, str(brand_id))["state"] == "done"
        assert provider.calls_by_role["audience_cartographer"] == 1


def test_status_and_generation_report_all_missing_prerequisites(client: TestClient):
    brand = make_brand(client)

    status = client.get(
        f"/api/market/{brand['id']}/audience/relevance/status",
        params={"segment": "Repair shops"},
    )
    generate = client.post(
        f"/api/market/{brand['id']}/audience/relevance",
        json={"segment": "Repair shops"},
    )

    assert status.status_code == 200
    assert status.json()["status"] == "missing"
    assert {item["code"] for item in status.json()["missing_prerequisites"]} == {
        "knowledge",
        "audience_research",
        "market_scan",
    }
    assert generate.status_code == 409
    detail = generate.json()["detail"]
    assert "Product Knowledge" in detail
    assert "Deep Audience Research" in detail
    assert "Market Scan" in detail


def test_discovery_only_campaign_preflight_makes_zero_writer_calls(client, provider):
    brand = make_brand(client)
    campaign = client.post(
        "/api/campaigns",
        json={
            "name": "Unqualified discovery",
            "request": "Write exactly 1 email.",
            "product_description": "A text agent layer",
            "brand_id": brand["id"],
            "audience_segment": "An audience without a dossier",
        },
    )
    assert campaign.status_code == 201, campaign.text

    advice = client.get(
        f"/api/campaigns/{campaign.json()['id']}/generation-advice"
    )

    assert advice.status_code == 200
    assert advice.json()["readiness"] == "DISCOVERY_ONLY"
    assert advice.json()["override_required"] is True
    assert provider.calls_by_role["email_writer"] == 0


def test_preflight_explains_current_workflow_gaps_without_requalifying(
    client, engine, provider, monkeypatch
):
    monkeypatch.setattr(market_routes, "engine", engine)
    market_service._jobs.clear()
    brand = make_brand(client)
    prepare_inputs(engine, brand["id"])
    research = AudienceResearch(
        audience_name="Repair shops",
        candidate_kind="adjacent",
        definition=AudienceDefinition(
            required_product_capabilities=["fact_deadbeefdeadbeef"]
        ),
        problems=[AudienceProblem(id="P1", statement="Answer warranty questions.")],
    )
    with Session(engine) as session:
        MarketStore(session).save_research(UUID(brand["id"]), research, None)
    gap = "Answering warranty questions from live order records is not established."
    proposal = json.loads(answer())
    proposal["defining_need_fit"] = {
        "status": "partial", "evidence_ids": ["E1"],
        "unverified_requirements": [gap],
        "why": "Release-note drafting does not establish access to warranty records.",
    }
    provider.set_default("relevance_analyst", json.dumps(proposal))
    generated = client.post(
        f"/api/market/{brand['id']}/audience/relevance",
        json={"segment": "Repair shops"},
    )
    assert generated.status_code == 202, generated.text
    assert await_market_job(client, brand["id"])["state"] == "done"
    campaign = client.post("/api/campaigns", json={
        "name": "Missing workflow support", "request": "Write one acquisition email.",
        "brand_id": brand["id"], "audience_segment": "Repair shops",
    }).json()
    url = f"/api/campaigns/{campaign['id']}/generation-advice"
    advice = client.get(url).json()
    assert advice["readiness"] == "DISCOVERY_ONLY"
    assert advice["override_required"] is True
    assert advice["reasons"] == [gap]
    assert "Add product sources" in advice["user_message"]
    assert any("fact_deadbeefdeadbeef" in reason
               for reason in advice["recommendation"]["reasons"])
    assert provider.calls_by_role["email_writer"] == 0
    assert provider.calls_by_role["relevance_analyst"] == 1

    # Old workflow findings must not conceal a newer freshness problem.
    with Session(engine) as session:
        MarketStore(session).save_research(UUID(brand["id"]), research, None)
    stale = client.get(url).json()
    assert stale["dossier_status"] == "stale"
    assert stale["override_required"] is True
    assert "changed" in stale["user_message"]
    assert any("stale" in reason for reason in stale["reasons"])
    assert provider.calls_by_role["relevance_analyst"] == 1


def test_capability_profile_is_versioned_editable_and_evidence_bounded(
    client: TestClient, engine
):
    brand = make_brand(client)
    prepare_inputs(engine, brand["id"])

    derived = client.post(
        f"/api/market/{brand['id']}/capability-profile/derive", json={}
    )
    assert derived.status_code == 200, derived.text
    first = derived.json()
    assert first["schema_version"] == 2
    assert first["version"] == 1

    capabilities = first["capabilities"]
    capabilities.append(
        {
            "id": "voice_telephony",
            "label": "Voice and telephony runtime",
            "description": "Answers and places calls through a telephony runtime.",
            "state": "verified",
            "evidence": [],
            "aliases": ["phone call handling"],
            "customer_copy_visibility": "internal",
            "note": "Explicit product boundary maintained by the user.",
        }
    )
    saved = client.post(
        f"/api/market/{brand['id']}/capability-profile",
        json={
            "capabilities": capabilities,
            "constraints": first["constraints"],
            "claims": [
                *first["claims"],
                {
                    "text": "Voice works everywhere.",
                    "visibility": "customer",
                    "evidence_ids": ["fabricated"],
                },
            ],
        },
    )

    assert saved.status_code == 200, saved.text
    second = saved.json()
    assert second["version"] == 2
    saved_voice = next(
        item for item in second["capabilities"] if item["id"] == "voice_telephony"
    )
    assert saved_voice["state"] == "unknown"
    assert saved_voice["description"].startswith("Answers and places calls")
    assert saved_voice["aliases"] == ["phone call handling"]
    assert "Voice works everywhere." not in [item["text"] for item in second["claims"]]
    latest = client.get(
        f"/api/market/{brand['id']}/capability-profile"
    ).json()
    assert latest["id"] == second["id"]


def test_dossier_keeps_an_audience_capability_after_knowledge_rephrases_the_same_proof(
    client, engine, provider, monkeypatch,
):
    monkeypatch.setattr(market_routes, "engine", engine)
    market_service._jobs.clear()
    brand_id = UUID(make_brand(client)["id"])
    prepare_inputs(engine, str(brand_id))
    scope = ArtifactScope(brand_id=brand_id)
    with Session(engine) as db:
        artifacts = ArtifactStore(db).load(scope).artifacts
        integration = artifacts.evidence.entries[1]
        integration.source = "https://notewright.example/"
        integration.context = EvidenceContext(
            subject="Notewright", source_kind="vendor_statement", claim_scope="capability",
            limitations="The passage does not list other integrations.",
        )
        ArtifactStore(db).save(scope, artifacts, "original")
        _, profile = market_service.MarketService(db).ensure_capability_profile(brand_id)
        original_capability = profile.capabilities[0]
        # Older profile editing round-tripped generated entries as maintained.
        MarketStore(db).save_capability_profile(brand_id, profile.model_copy(update={"capabilities": [
            original_capability.model_copy(update={"origin": "maintained", "note": "Reviewed by the owner."}),
        ]}))
        research = AudienceResearch(
            audience_name="Repair shops", candidate_kind="adjacent",
            definition=AudienceDefinition(required_product_capabilities=[original_capability.id]),
            problems=[AudienceProblem(id="P1", statement="Prepare release notes faster.")],
        )
        research_row = MarketStore(db).save_research(brand_id, research, None)
        research_id = research_row.id
        integration.id = "E7"
        integration.claim = "Notewright's API works with GitHub and GitLab."
        integration.context.source_kind = "official_documentation"
        integration.context.limitations = ""
        ArtifactStore(db).save(scope, artifacts, "recompiled")

    provider.set_default("relevance_analyst", answer())
    endpoint = f"/api/market/{brand_id}/audience/relevance"
    response = client.post(endpoint, json={"segment": "Repair shops"})
    assert response.status_code == 202, response.text
    assert await_market_job(client, str(brand_id))["state"] == "done"
    with Session(engine) as db:
        store = MarketStore(db)
        _, profile = store.latest_capability_profile(brand_id)
        capability = profile.capability(original_capability.id)
        assert capability.state == "verified"
        assert capability.label == original_capability.label
        assert capability.note == "Reviewed by the owner."
        assert "does not list other integrations" in capability.description
        assert [ref.evidence_id for ref in capability.evidence] == ["E7"]
        assert store.latest_research(brand_id, "Repair shops")[0].id == research_id
        _, dossier = store.latest_dossier(brand_id, "Repair shops")
        assert dossier.recommendation.readiness in {"GO", "GO_NARROW"}

    profile_url = f"/api/market/{brand_id}/capability-profile"
    saved = client.get(profile_url).json()
    edited = client.post(profile_url, json={
        "capabilities": saved["capabilities"],
        "claims": saved["claims"],
        "constraints": [{"id": "test-boundary", "statement": "Verify account access with the buyer."}],
    })
    assert edited.status_code == 200, edited.text
    refreshed = client.get(profile_url).json()
    assert next(item for item in refreshed["capabilities"] if item["id"] == original_capability.id)["state"] == "verified"


def test_pre_extractor_company_result_is_returned_as_stale_unverified(
    client: TestClient, engine
) -> None:
    brand = make_brand(client)
    prepare_inputs(engine, brand["id"])
    assert client.post(
        f"/api/market/{brand['id']}/capability-profile/derive", json={}
    ).status_code == 200
    old_result = CompanyQualification(
        classification="ADJACENT",
        audience_structure_fit="unknown",
        product_capability_fit="unknown",
        evidence_completeness="partial",
        reachability="reachable",
        reason_codes=["insufficient_direct_evidence_for_qualification"],
    )
    with Session(engine) as session:
        session.add(
            ProspectRow(
                brand_id=UUID(brand["id"]),
                segment="Repair shops",
                name="Old extraction",
                verified=True,
                pages_read=2,
                qualification=old_result.model_dump(mode="json"),
            )
        )
        session.commit()

    prospect = client.get(f"/api/market/{brand['id']}/prospects").json()[0]

    assert prospect["qualification"]["classification"] == "UNVERIFIED"
    assert prospect["qualification"]["reason_codes"][0] == "company_qualification_stale"
    assert "company_requirement_extractor_changed" in prospect["qualification"]["reason_codes"]


def test_generate_reuse_rebuild_retrieve_and_audience_listing(
    client: TestClient, engine, provider, monkeypatch
):
    monkeypatch.setattr(market_routes, "engine", engine)
    market_service._jobs.clear()
    brand = make_brand(client)
    prepare_inputs(engine, brand["id"])
    provider.set_default("relevance_analyst", answer())

    generated = client.post(
        f"/api/market/{brand['id']}/audience/relevance",
        json={"segment": "Repair shops"},
    )
    assert generated.status_code == 202, generated.text
    assert await_market_job(client, brand["id"])["state"] == "done"

    latest = client.get(
        f"/api/market/{brand['id']}/audience/relevance/latest",
        params={"segment": "Repair shops"},
    )
    status = client.get(
        f"/api/market/{brand['id']}/audience/relevance/status",
        params={"segment": "Repair shops"},
    )
    audience = client.get(f"/api/market/{brand['id']}/audience")
    assert latest.status_code == 200
    assert latest.json()["status"] == "current"
    assert latest.json()["generation_version"] == 1
    assert latest.json()["dossier"]["ranked_relevance"][0]["evidence_id"] == "E1"
    assert status.json()["dossier_id"] == latest.json()["dossier_id"]
    assert audience.json()["relevance"][0]["status"] == "current"
    assert provider.calls_by_role["relevance_analyst"] == 1

    reused = client.post(
        f"/api/market/{brand['id']}/audience/relevance",
        json={"segment": "Repair shops"},
    )
    assert reused.status_code == 202
    assert reused.json()["state"] == "done"
    assert reused.json()["calls"] == 0
    assert provider.calls_by_role["relevance_analyst"] == 1

    rebuilt = client.post(
        f"/api/market/{brand['id']}/audience/relevance/rebuild",
        json={"segment": "Repair shops"},
    )
    assert rebuilt.status_code == 202
    assert await_market_job(client, brand["id"])["state"] == "done"
    assert provider.calls_by_role["relevance_analyst"] == 2

    latest = client.get(
        f"/api/market/{brand['id']}/audience/relevance/latest",
        params={"segment": "Repair shops"},
    ).json()
    assert latest["generation_version"] == 2
    with Session(engine) as session:
        history = MarketStore(session).dossier_history(
            UUID(brand["id"]), "Repair shops"
        )
    assert [row.generation_version for row in history] == [2, 1]


def test_no_go_preflight_is_free_and_api_launch_remains_advisory(
    client: TestClient, engine, provider, monkeypatch
):
    monkeypatch.setattr(market_routes, "engine", engine)
    market_service._jobs.clear()
    brand = make_brand(client)
    prepare_inputs(engine, brand["id"])
    derived = client.post(
        f"/api/market/{brand['id']}/capability-profile/derive", json={}
    )
    assert derived.status_code == 200, derived.text
    profile = derived.json()
    # Synthetic, user-maintained product boundary. An absent capability would
    # mean unknown support and discovery-only, rather than an explicit no-go.
    saved = client.post(
        f"/api/market/{brand['id']}/capability-profile",
        json={
            "capabilities": [
                *profile["capabilities"],
                {
                    "id": "full_saas_backend",
                    "label": "Hosted SaaS backend",
                    "state": "unsupported",
                    "note": "Synthetic fixture: release-note drafting does not provide a hosted SaaS backend.",
                },
            ],
            "constraints": profile["constraints"],
            "claims": profile["claims"],
        },
    )
    assert saved.status_code == 200, saved.text
    assert next(item for item in saved.json()["capabilities"]
                if item["id"] == "full_saas_backend")["state"] == "unsupported"
    with Session(engine) as session:
        MarketStore(session).save_research(
            UUID(brand["id"]),
            AudienceResearch(
                audience_name="Repair shops",
                candidate_kind="adjacent",
                definition=AudienceDefinition(
                    required_product_capabilities=["full_saas_backend"]
                ),
                problems=[
                    AudienceProblem(
                        id="P1",
                        statement="Warranty questions consume the first hour of every day.",
                    )
                ],
            ),
            None,
        )
    provider.set_default("relevance_analyst", answer())

    generated = client.post(
        f"/api/market/{brand['id']}/audience/relevance",
        json={"segment": "Repair shops"},
    )
    assert generated.status_code == 202, generated.text
    assert await_market_job(client, brand["id"])["state"] == "done"

    campaign = client.post(
        "/api/campaigns",
        json={
            "name": "Unsafe fit",
            "request": "Write exactly 1 email about the warranty workflow.",
            "product_description": "A text agent layer",
            "brand_id": brand["id"],
            "audience_segment": "Repair shops",
        },
    )
    assert campaign.status_code == 201, campaign.text
    campaign_id = campaign.json()["id"]

    advice = client.get(
        f"/api/campaigns/{campaign_id}/generation-advice"
    ).json()
    assert advice["readiness"] == "NO_GO"
    assert advice["override_required"] is True

    assert provider.calls_by_role["email_writer"] == 0
    started = client.post(
        f"/api/campaigns/{campaign_id}/start",
        json={},
    )
    assert started.status_code == 202, started.text
    receipt = started.json()
    assert receipt["generated_despite_recommendation"] is True
    assert receipt["recommendation_snapshot"]["readiness"] == "NO_GO"
    assert receipt["recommendation_snapshot"]["override_explicit"] is False
    await_terminal_status(client, receipt["id"])


def test_go_narrow_rejects_a_selected_excluded_company_without_override(
    client: TestClient, engine, provider, monkeypatch
):
    monkeypatch.setattr(market_routes, "engine", engine)
    market_service._jobs.clear()
    brand = make_brand(client)
    prepare_inputs(engine, brand["id"])
    with Session(engine) as session:
        _, capability_profile = market_service.MarketService(
            session
        ).ensure_capability_profile(UUID(brand["id"]))
    identity = qualification_identity(capability_profile)

    qualified = CompanyQualification(
        classification="QUALIFIED",
        audience_structure_fit="strong",
        product_capability_fit="strong",
        evidence_completeness="complete",
        reachability="reachable",
        reason_codes=["all_required_signals_verified"],
        identity=identity,
        evidence=[
            {
                "code": "founder_led",
                "value": "true",
                "grounding": "direct",
                "quote": "Founder led and operated.",
                "source_identifier": "https://small.example/about",
            }
        ],
    )
    excluded = CompanyQualification(
        classification="EXCLUDED",
        audience_structure_fit="strong",
        product_capability_fit="mismatch",
        evidence_completeness="complete",
        reachability="reachable",
        reason_codes=["hard_disqualifier:platform_powered"],
        hard_disqualifiers_triggered=["platform_powered"],
        identity=identity,
        evidence=[
            {
                "code": "founder_led",
                "value": "true",
                "grounding": "direct",
                "quote": "Founder led and operated.",
                "source_identifier": "https://platform.example/about",
            },
            {
                "code": "platform_powered",
                "value": "true",
                "grounding": "direct",
                "quote": "Powered by another agent platform.",
                "source_identifier": "https://platform.example/product",
            },
        ],
    )
    with Session(engine) as session:
        MarketStore(session).save_research(
            UUID(brand["id"]),
            AudienceResearch(
                audience_name="Repair shops",
                candidate_kind="adjacent",
                    definition=AudienceDefinition(
                        required_structural_signals=[
                            {"code": "founder_led", "description": "A founder operates it."}
                        ],
                        hard_disqualifiers=[
                            {
                                "code": "platform_powered",
                                "description": "Depends on another platform.",
                                "outcome": "EXCLUDED",
                            }
                        ],
                    ),
                problems=[
                    AudienceProblem(id="P1", statement="Warranty questions consume time.")
                ],
            ),
            None,
        )
        rows = [
            ProspectRow(
                brand_id=UUID(brand["id"]),
                segment="Repair shops",
                name="Small Repair Co",
                verified=True,
                pages_read=2,
                qualification=qualified.model_dump(mode="json"),
            ),
            ProspectRow(
                brand_id=UUID(brand["id"]),
                segment="Repair shops",
                name="Repair Platform Inc",
                verified=True,
                pages_read=3,
                qualification=excluded.model_dump(mode="json"),
            ),
        ]
        session.add_all(rows)
        session.commit()
        excluded_id = rows[1].id

    provider.set_default("relevance_analyst", answer())
    generated = client.post(
        f"/api/market/{brand['id']}/audience/relevance",
        json={"segment": "Repair shops"},
    )
    assert generated.status_code == 202, generated.text
    assert await_market_job(client, brand["id"])["state"] == "done"

    campaign = client.post(
        "/api/campaigns",
        json={
            "name": "Narrow company test",
            "request": "Write exactly 1 email.",
            "product_description": "A text agent layer",
            "brand_id": brand["id"],
            "audience_segment": "Repair shops",
            "prospect_id": str(excluded_id),
        },
    )
    assert campaign.status_code == 201, campaign.text
    campaign_id = campaign.json()["id"]

    advice = client.get(
        f"/api/campaigns/{campaign_id}/generation-advice"
    ).json()
    assert advice["readiness"] == "GO_NARROW"
    assert advice["selected_company_qualification"]["classification"] == "EXCLUDED"
    assert advice["override_required"] is True

    assert advice["recommendation"]["qualified_companies"][0]["name"] == "Small Repair Co"
    assert advice["recommendation"]["excluded_companies"][0]["name"] == "Repair Platform Inc"
    assert provider.calls_by_role["email_writer"] == 0
