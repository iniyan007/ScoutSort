"""The page's HTML builders: nothing from the data or a model can add markup."""

from scoutsort import ui


def test_names_and_reasons_are_escaped(search):
    c = search().shortlist.ranked[0]
    c = c.model_copy(update={"reason": "<img src=x onerror=alert(1)> fits",
                             "player": c.player.model_copy(update={"name": "<b>Evil</b>"})})
    html = ui.player_body(c, "Wage €1,000 a week")
    assert "<img" not in html and "<b>Evil" not in html
    assert "&lt;img" in html and "&lt;b&gt;Evil" in html


def test_score_badge_marks_provisional_scores(search):
    state = search()
    assert "#1" in ui.score_badge(state.shortlist.ranked[0])
    if state.shortlist.limited_data:
        assert "Not ranked" in ui.score_badge(state.shortlist.limited_data[0])


def test_ordinal():
    assert [ui.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 99)] == [
        "1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "99th"]


def test_conversation_groups_answers_and_escapes():
    from scoutsort.config import SKIPPED
    from scoutsort.models import Answer
    html = ui.conversation("a <script>x</script> striker", [
        Answer(field="role", question="Which position?", answer="Striker"),
        Answer(field="max_age", question="Is there an age limit?", answer=SKIPPED),
        Answer(field="follow_up", question="Change to the search", answer="make it under 21"),
        Answer(field="max_age", question="You changed max age to:", answer="20 or younger"),
    ], ["I ignored “brazilian”."], "Your shortlist is ready.")
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert html.count('class="ss-msg user"') == 3  # request, one round of answers, the follow-up
    assert "Skipped" in html and SKIPPED not in html
    assert 'class="ss-event"' in html and "Your shortlist is ready." in html
