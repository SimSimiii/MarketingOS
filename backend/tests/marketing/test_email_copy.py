"""The structural contract of an email: what the writer must hand over, and
what the user ends up with on their clipboard."""

import pytest

from app.marketing.email_copy import (
    _MAX_PARAGRAPH_WORDS,
    _MIN_PARAGRAPHS,
    Email,
    EmailCopyError,
    parse_email,
    reflow,
    render_email,
    structural_issues,
)

WELL_FORMED = """ROLE: hook
SUBJECT: Your release notes, written for you
PREVIEW: from the commits you already pushed
GREETING: Hi there,
CTA: Start free
SIGNOFF: - The team
PS: The free tier stays free after the trial.
BODY:
You wrote the same release note three times last month.

Each one started as a changelog nobody read, and ended as a paragraph you rewrote twice before
you were willing to ship it to anyone.

This turns the commits you already pushed into that paragraph, in about nine seconds. You edit
it, or you send it exactly as it came out.

Most people ask first whether it sounds like them. It reads your last twenty notes before it
writes a word, so it does.
"""


def email_with(**overrides) -> Email:
    """A structurally clean email, so a test asserting on one rule is not
    quietly also asserting on five others."""
    fields = {
        "position": 1,
        "subject": "Your release notes, written for you",
        "preview_text": "from the commits you already pushed",
        "greeting": "Hi there,",
        "body": "One idea.\n\nA second idea here.\n\nAnd a third one to close.",
        "call_to_action": "Start free",
        "sign_off": "- The team",
    }
    fields.update(overrides)
    return Email(**fields)


def test_exact_trailing_envelope_copies_render_only_once():
    draft = WELL_FORMED.rstrip() + "\n\nStart free\n\n- The team"
    email = parse_email(draft, position=1)
    assert email.body == parse_email(WELL_FORMED, position=1).body
    rendered = render_email(email)
    assert rendered.count("Start free") == 1
    assert rendered.count("- The team") == 1


def test_language_metadata_is_not_recipient_copy_and_controls_html_safely():
    from app.marketing.render_html import render_html

    draft = WELL_FORMED.replace("ROLE: hook", "ROLE: hook\nLANGUAGE: fr")
    email = parse_email(draft, position=1)
    assert email.language == "fr"
    assert "LANGUAGE:" not in render_email(email)
    assert 'lang="fr"' in render_html(email)
    email.language = 'fr" onclick="unsafe'
    assert 'lang="und"' in render_html(email)


def test_closing_cleanup_does_not_remove_argument_or_variant_asks():
    draft = WELL_FORMED.rstrip() + "\n\nStart free to see what it writes."
    assert parse_email(draft, position=1).body.endswith("Start free to see what it writes.")
    interior = WELL_FORMED.replace("You wrote", "Start free\n\nYou wrote")
    assert parse_email(interior, position=1).body.startswith("Start free\n\n")


def test_duplicate_envelope_text_cannot_pad_a_too_short_body():
    draft = WELL_FORMED.split("BODY:")[0] + "BODY:\nTiny argument.\n\nStart free\n\n- The team"
    with pytest.raises(EmailCopyError):
        parse_email(draft, position=1)


def test_a_well_formed_draft_becomes_a_typed_email():
    email = parse_email(WELL_FORMED, position=2)

    assert email.position == 2
    assert email.subject == "Your release notes, written for you"
    assert email.greeting == "Hi there,"
    assert email.call_to_action == "Start free"
    assert email.sign_off == "- The team"
    assert email.body.startswith("You wrote the same release note")
    assert "PS:" not in email.body


def test_labels_survive_the_markdown_a_model_decorates_them_with():
    email = parse_email(WELL_FORMED.replace("SUBJECT:", "**SUBJECT:**"), position=1)
    assert email.subject == "Your release notes, written for you"


def test_everything_after_body_is_the_email():
    """A paragraph opening "Subject:" is copy, not a field - which is the whole
    reason BODY comes last."""
    draft = WELL_FORMED + "\nSubject: is a word people write in emails.\n"
    email = parse_email(draft, position=1)
    assert email.body.endswith("Subject: is a word people write in emails.")


def test_a_missing_label_names_itself_so_the_writer_can_fix_it():
    without_cta = "\n".join(
        line for line in WELL_FORMED.splitlines() if not line.startswith("CTA:")
    )
    with pytest.raises(EmailCopyError, match="CTA"):
        parse_email(without_cta, position=1)


def test_a_wall_of_prose_is_rejected():
    """The exact failure this pipeline shipped: one unbroken block of text that
    reads like a memo and gets archived like one."""
    wall = WELL_FORMED.split("BODY:")[0] + "BODY:\n" + " ".join(["word"] * 120)

    with pytest.raises(EmailCopyError) as caught:
        parse_email(wall, position=1)

    assert "block" in str(caught.value)


def test_an_email_that_argues_twice_is_rejected():
    """The writer is told to stop at 200 words, and a rule nothing checks is a
    suggestion. The gap between that instruction and the old 320-word ceiling
    is where every additive pass in the system landed: a 250-word email that
    reads as a compressed product page used to pass every check there is."""
    long_email = Email(
        position=1,
        subject="Short enough",
        preview_text="something else entirely",
        greeting="Hi there,",
        body="\n\n".join(" ".join(["word"] * 40) for _ in range(7)),
        call_to_action="Start free",
        sign_off="- The team",
    )
    assert any("280 words" in issue for issue in structural_issues(long_email))


def test_a_paragraph_over_three_lines_is_rejected_by_name():
    email = Email(
        position=1,
        subject="Short enough",
        preview_text="something else entirely",
        greeting="Hi there,",
        body=" ".join(["word"] * 60) + "\n\nSecond block.\n\nThird block here.",
        call_to_action="Start free",
        sign_off="- The team",
    )
    assert any("block 1 is 60 words" in issue for issue in structural_issues(email))


def test_bullets_are_allowed_to_be_a_block_but_not_to_be_paragraphs():
    scannable = Email(
        position=1,
        subject="Short enough",
        preview_text="something else entirely",
        greeting="Hi there,",
        body=(
            "You wrote it three times last month, by hand, every single release without fail, "
            "and every one of them still needed a second pass before it went out.\n\n"
            "- Reads your commits\n- Writes the note\n- Sounds like you\n\n"
            "Nine seconds, then you edit it or you send it exactly as it stands today, which is "
            "what most people end up doing after the first week."
        ),
        call_to_action="Start free",
        sign_off="- The team",
    )
    assert structural_issues(scannable) == []


def test_a_preview_that_only_repeats_the_subject_is_rejected():
    email = Email(
        position=1,
        subject="Your release notes, written for you",
        preview_text="Your release notes, written for you.",
        greeting="Hi there,",
        body="One block here.\n\nSecond block here.\n\n" + " ".join(["word"] * 60),
        call_to_action="Start free",
        sign_off="- The team",
    )
    assert any("repeats the subject" in issue for issue in structural_issues(email))


def test_the_rendered_email_is_complete_enough_to_send_untouched():
    rendered = render_email(parse_email(WELL_FORMED, position=1))

    assert rendered.startswith("Subject: Your release notes, written for you")
    assert "Preview text: from the commits you already pushed" in rendered
    assert "\nHi there,\n" in rendered
    # The ask reaches the clipboard without a dangling arrow when no URL is supplied.
    assert "\nStart free\n" in rendered
    assert "\n- The team" in rendered
    assert rendered.rstrip().endswith("P.S. The free tier stays free after the trial.")


def test_a_postscript_is_not_labelled_twice():
    email = parse_email(WELL_FORMED.replace("PS: The free", "PS: P.S. The free"), position=1)
    assert render_email(email).count("P.S.") == 1

# --------------------------------------------------------------- the layout


WIDE_BLOCK = (
    "You shipped it on Tuesday and nobody has heard about it yet. "
    "The person who has to describe the work is the person who just spent the week "
    "doing it, and by now they would rather not. "
    "Point it at the branch you merged and read whatever comes back to you, then keep "
    "the half that is right and rewrite the half that is not before you send it on."
)


def test_a_block_too_wide_is_re_broken_instead_of_sent_back():
    """The repair this replaces cost a full deep-tier writer call to move a
    blank line - and the model rewrote the words while it was in there, so the
    draft had to be read cold all over again.

    The only recorded repair in the project's own history was exactly this:
    "block 3 is 56 words in one paragraph".
    """
    laid_out = reflow(WIDE_BLOCK)
    blocks = laid_out.split("\n\n")

    assert len(blocks) >= _MIN_PARAGRAPHS
    assert all(len(block.split()) <= _MAX_PARAGRAPH_WORDS for block in blocks)
    assert structural_issues(
        email_with(body=laid_out)
    ) == [], "and the draft now passes without anybody being asked again"


def test_the_layout_pass_changes_where_the_breaks_are_and_never_the_words():
    """The whole justification. The copy is what the writer wrote; where it
    breaks is typesetting, and typesetting has a correct answer."""
    assert reflow(WIDE_BLOCK).split() == WIDE_BLOCK.split()


def test_a_body_that_already_reads_well_is_left_exactly_alone():
    """Including its soft line breaks. A pass that reformatted every draft
    would be rewriting copy nobody objected to."""
    good = "One idea here.\nWrapped by the writer.\n\nA second idea.\n\nAnd a third."
    assert reflow(good) == good


def test_bullets_are_never_re_broken():
    """They have their own rule, and splitting them makes a list of lists."""
    bullets = "- the first thing\n- the second thing\n- the third thing"
    assert reflow(bullets) == bullets


def test_one_sentence_too_long_is_still_the_writers_problem():
    """Shortening it means changing words, and that is not a layout decision.
    The gate still fires - it just fires for something a repair can fix."""
    one_sentence = " ".join(["word"] * 70)
    assert reflow(one_sentence) == one_sentence
    assert any("one paragraph" in issue for issue in structural_issues(
        email_with(body=one_sentence)
    ))


@pytest.mark.parametrize("cta", ["See the Teams permission list →", "See the Teams permission list ->",
                                 "See the Teams permission list → →"])
def test_a_copied_render_arrow_is_dropped_from_the_cta(cta):
    # Seen live in a post-run edit: the writer is shown the rendered email,
    # copies its arrow into the CTA field, and the render adds a second one.
    from tests.marketing.conftest import email_draft

    email = parse_email(email_draft(cta=cta), 1)
    assert email.call_to_action == "See the Teams permission list"
    assert "→ →" not in render_email(email, cta_url="https://docs.example.com/teams")
