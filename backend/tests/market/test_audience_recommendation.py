"""A map always names where to look next, and says how much that rests on."""

from app.market.demand import AudienceSegment, DemandMap, MapAssessment, MapEvidence


def audience(name: str, quotes: int = 0, **assessment) -> AudienceSegment:
    return AudienceSegment(
        name=name, who=f"{name} doing the work by hand",
        assessment=MapAssessment(evidence=[
            MapEvidence(claim="Need", quote=f"I struggle with this, case {index}",
                        url="https://forum.example/thread", kind="need")
            for index in range(quotes)
        ], evidence_strength="limited" if quotes else "absent", **assessment),
    )


def test_hypotheses_are_ordered_by_the_evidence_already_gathered():
    demand = DemandMap(segments=[
        audience("Nobody looked"), audience("Two quotes", 2), audience("One quote", 1),
        audience("Ruled out", 3, priority="incompatible"),
    ])
    assert [item.name for item in demand.ranked] == ["Two quotes", "One quote", "Nobody looked", "Ruled out"]
    assert demand.recommended.name == "Two quotes"
    summary = demand.summary()
    assert "0 worth exploring first" in summary
    assert "Start with: Two quotes - it has the most buyer evidence so far (2 quotation(s), one site)" in summary


def test_without_any_buyer_evidence_the_next_step_is_research_not_a_campaign():
    demand = DemandMap(segments=[audience("First"), audience("Second")])
    assert demand.recommended.name == "First"
    assert "no audience has buyer evidence yet" in demand.summary()
    assert "research it before writing to it" in demand.summary()


def test_an_established_audience_outranks_every_hypothesis_and_nothing_compatible_means_no_pick():
    demand = DemandMap(segments=[audience("Hypothesis", 4), audience("Established", 2, priority="explore_first")])
    assert demand.recommended.name == "Established"
    assert "buyers describe this need on more than one site" in demand.summary()
    only_excluded = DemandMap(segments=[audience("Ruled out", priority="incompatible")])
    assert only_excluded.recommended is None
    assert "Start with" not in only_excluded.summary()
