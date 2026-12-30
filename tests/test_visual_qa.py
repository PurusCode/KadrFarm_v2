from pathlib import Path
import pytest
from kadrfarm.director.visual_qa import _parse_vision_result, check_scene


def test_visual_qa_requires_explicit_boolean_pass():
    with pytest.raises(ValueError, match="explicit boolean"):
        _parse_vision_result('{"issues": []}')


def test_visual_qa_requires_issues_array():
    with pytest.raises(ValueError, match="issues array"):
        _parse_vision_result('{"pass": true}')


def test_visual_qa_does_not_allow_two_major_issues():
    result = _parse_vision_result('{"pass": true, "issues": ['
        '{"severity":"major","text":"overlap"},'
        '{"severity":"major","text":"cropped"}]}')
    assert result["status"] == "FAIL"


def test_visual_qa_only_accepts_explicit_pass_without_critical():
    result = _parse_vision_result('{"pass": true, "issues": []}')
    assert result["status"] == "PASS"


def test_visual_qa_missing_render_is_error(monkeypatch, tmp_path):
    class Settings:
        root = tmp_path
    monkeypatch.setattr("kadrfarm.director.visual_qa.get_settings", lambda: Settings())
    result = check_scene(tmp_path / "s_001", {})
    assert result["status"] == "ERROR"
