import pytest
from daemon.services.live_view_qa_render import render_interactive_page


def test_rendering_contains_required_elements():
    qs = [
        {"id": "q1", "text": "Pick one", "type": "single", "required": True,
         "options": ["a", "b"], "recommended": "a"},
        {"id": "q2", "text": "Pick many", "type": "multi", "required": False,
         "options": ["x", "y"], "recommended": None},
        {"id": "q3", "text": "Free text", "type": "text", "required": True,
         "options": None, "recommended": None},
    ]
    html = render_interactive_page(view_id="vid123", title="T", questions=qs, write_token="tok")
    # radio per single option
    assert html.count('type="radio"') >= 2
    # checkbox per multi option
    assert html.count('type="checkbox"') >= 2
    # text input
    assert 'type="text"' in html
    # recommended marked pre-selected + label + data attr
    assert "checked" in html
    assert "(recommended)" in html
    assert 'data-recommended="true"' in html
    # save-state element
    assert "save-state" in html
    # buttons
    assert "Commit answers" in html
    assert "Notify the creator" in html


def test_recommended_not_in_options_rejected():
    qs = [{"id": "q1", "text": "Pick", "type": "single", "required": True,
           "options": ["a", "b"], "recommended": "z"}]
    with pytest.raises(ValueError):
        render_interactive_page(view_id="v", title="t", questions=qs, write_token="tok")
