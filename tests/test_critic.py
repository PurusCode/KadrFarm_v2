import pytest

from kadrfarm.director.scene_director import make_scene_plan, SceneDirectorError
from kadrfarm.llm.schemas import Storyboard, StoryboardScene


class _FakeSettings:
    director_critic_provider = "primary"
    kadr_strict_critic = 0


class FakeLLMClient:
    """Один creative_json для обоих — SD и Critic.
    Различаем по system prompt: Critic содержит 'Director Critic' или 'alignment_score'.
    """

    def __init__(self, sd_responses, critic_responses=None, settings=None):
        self.sd_responses = list(sd_responses)
        self.critic_responses = list(critic_responses or [])
        self.sd_calls = 0
        self.critic_calls = 0
        self.s = settings or _FakeSettings()

    def creative_json(self, messages, **kwargs):
        sys_prompt = messages[0]["content"] if messages else ""
        if "Director Critic" in sys_prompt or "alignment_score" in sys_prompt:
            self.critic_calls += 1
            if not self.critic_responses:
                raise RuntimeError("no more critic responses")
            return self.critic_responses.pop(0)
        self.sd_calls += 1
        if not self.sd_responses:
            raise RuntimeError("no more sd responses")
        return self.sd_responses.pop(0)


def _make_storyboard(scene_count=1, archetype="FULLSCREEN"):
    scenes = [
        StoryboardScene(
            scene_id=f"s_{i+1:03d}",
            title=f"Scene {i+1}",
            goal="goal",
            target_duration_ms=6000,
            narration="Тестовый текст диктора.",
            key_points=["a", "b"],
            visual_hint="что нарисовать",
            archetype=archetype,
        )
        for i in range(scene_count)
    ]
    return Storyboard(title="Test", scenes=scenes)


def _make_plan_dict(scene_id="s_001"):
    """Минимальный валидный план с dev-event (scale)."""
    return {
        "scene_id": scene_id,
        "title": "Test",
        "shots": [{
            "shot_id": "shot_001",
            "duration_ms": 6000,
            "composition": {
                "objects": [
                    {"kind": "text", "role": "headline", "object_id": "headline",
                     "content": {"text": "Test"}, "x": 100, "y": 60, "width": 1720,
                     "font_size": 72, "color": "#eef4ff"},
                    {"kind": "shape", "shape_type": "circle", "object_id": "obj1",
                     "x": 900, "y": 400, "width": 120, "height": 120,
                     "color": "#4aa8ff"},
                    {"kind": "text", "role": "caption", "object_id": "caption",
                     "content": {"text": "Тестовый текст диктора."},
                     "x": 120, "y": 840, "width": 1680, "font_size": 48,
                     "color": "#eef4ff"},
                ]
            },
            "narration_text": "Тестовый текст диктора.",
            "speech_anchors": [{
                "anchor_id": "a1",
                "text_excerpt": "Тестовый текст диктора.",
                "start_ms": 0,
                "end_ms": 4000,
            }],
            "events": [
                {"event_id": "e1", "action": "show", "target_object_id": "headline",
                 "start_ms": 0, "duration_ms": 500, "params": {}},
                {"event_id": "e2", "action": "show", "target_object_id": "obj1",
                 "start_ms": 300, "duration_ms": 500, "params": {}},
                {"event_id": "e3", "action": "show", "target_object_id": "caption",
                 "start_ms": 500, "duration_ms": 500, "params": {}},
                {"event_id": "e4", "action": "scale", "target_object_id": "obj1",
                 "start_ms": 3000, "duration_ms": 1000,
                 "params": {"from": 1.0, "to": 1.2}},
            ],
        }],
    }


# --- tests ---


def test_critic_default_disabled():
    """max_critic_retries=0 → critic не вызывается."""
    sb = _make_storyboard()
    llm = FakeLLMClient(sd_responses=[_make_plan_dict()])
    plan = make_scene_plan(llm, sb, 0, [])
    assert plan.scene_id == "s_001"
    assert llm.sd_calls == 1
    assert llm.critic_calls == 0


def test_critic_passes_high_score():
    """should_retry=False + score >= 0.7 → plan принят, retry не нужен."""
    sb = _make_storyboard()
    llm = FakeLLMClient(
        sd_responses=[_make_plan_dict()],
        critic_responses=[{
            "alignment_score": 0.85,
            "should_retry": False,
            "issues": [],
            "suggestions": [],
        }],
    )
    plan = make_scene_plan(llm, sb, 0, [], max_critic_retries=1)
    assert plan.scene_id == "s_001"
    assert llm.sd_calls == 1
    assert llm.critic_calls == 1


def test_critic_low_score_triggers_retry_and_recheck():
    """should_retry=True → retry SD → re-critique после retry."""
    sb = _make_storyboard()
    llm = FakeLLMClient(
        sd_responses=[_make_plan_dict(), _make_plan_dict()],
        critic_responses=[
            {"alignment_score": 0.5, "should_retry": True,
             "issues": [{"severity": "critical", "text": "narration mismatch"}],
             "suggestions": ["add clock objects"]},
            # recheck после retry — улучшилось
            {"alignment_score": 0.80, "should_retry": False,
             "issues": [], "suggestions": []},
        ],
    )
    plan = make_scene_plan(llm, sb, 0, [], max_critic_retries=1)
    assert plan.scene_id == "s_001"
    assert llm.sd_calls == 2       # retry выполнен
    assert llm.critic_calls == 2   # initial + recheck


def test_critic_minor_issue_no_retry():
    """minor issue + score 0.80 + should_retry=false → accept, без retry."""
    sb = _make_storyboard()
    llm = FakeLLMClient(
        sd_responses=[_make_plan_dict()],
        critic_responses=[{
            "alignment_score": 0.80,
            "should_retry": False,
            "issues": [{"severity": "minor", "text": "cosmetic thing"}],
            "suggestions": [],
        }],
    )
    plan = make_scene_plan(llm, sb, 0, [], max_critic_retries=1)
    assert llm.sd_calls == 1
    assert llm.critic_calls == 1


def test_critic_high_score_but_should_retry_true():
    """LLM вернул should_retry=True даже при высоком score → retry (уважаем явный сигнал)."""
    sb = _make_storyboard()
    llm = FakeLLMClient(
        sd_responses=[_make_plan_dict(), _make_plan_dict()],
        critic_responses=[
            {"alignment_score": 0.75, "should_retry": True,
             "issues": [{"severity": "major", "text": "specific issue"}],
             "suggestions": ["fix it"]},
            {"alignment_score": 0.85, "should_retry": False,
             "issues": [], "suggestions": []},
        ],
    )
    plan = make_scene_plan(llm, sb, 0, [], max_critic_retries=1)
    assert llm.sd_calls == 2
    assert llm.critic_calls == 2


def test_critic_exception_graceful():
    """Critic упал → plan принимается as-is (pipeline не ломается)."""
    sb = _make_storyboard()

    class FailCriticLLM(FakeLLMClient):
        def creative_json(self, messages, **kwargs):
            sys_prompt = messages[0]["content"] if messages else ""
            if "Director Critic" in sys_prompt or "alignment_score" in sys_prompt:
                self.critic_calls += 1
                raise RuntimeError("critic failed (connection timeout)")
            return super().creative_json(messages, **kwargs)

    llm = FailCriticLLM(sd_responses=[_make_plan_dict()])
    plan = make_scene_plan(llm, sb, 0, [], max_critic_retries=1)
    assert plan.scene_id == "s_001"
    assert llm.sd_calls == 1
    assert llm.critic_calls == 1


def test_critic_recheck_exception_graceful():
    """Initial critic OK, retry, потом recheck падает → plan принимается."""
    sb = _make_storyboard()

    class FailOnSecondCriticLLM(FakeLLMClient):
        def creative_json(self, messages, **kwargs):
            sys_prompt = messages[0]["content"] if messages else ""
            if "Director Critic" in sys_prompt or "alignment_score" in sys_prompt:
                self.critic_calls += 1
                if self.critic_calls == 1:
                    return {"alignment_score": 0.5, "should_retry": True,
                            "issues": [{"severity": "critical", "text": "bad"}],
                            "suggestions": ["fix"]}
                raise RuntimeError("recheck connection timeout")
            return super().creative_json(messages, **kwargs)

    llm = FailOnSecondCriticLLM(sd_responses=[_make_plan_dict(), _make_plan_dict()])
    plan = make_scene_plan(llm, sb, 0, [], max_critic_retries=1)
    assert plan.scene_id == "s_001"
    assert llm.sd_calls == 2
    assert llm.critic_calls == 2


def test_critic_strict_raises():
    """kadr_strict_critic=1 + recheck всё ещё плох → raise."""
    sb = _make_storyboard()
    settings = _FakeSettings()
    settings.kadr_strict_critic = 1
    llm = FakeLLMClient(
        sd_responses=[_make_plan_dict(), _make_plan_dict()],
        critic_responses=[
            {"alignment_score": 0.4, "should_retry": True,
             "issues": [{"severity": "critical", "text": "bad"}],
             "suggestions": ["fix"]},
            {"alignment_score": 0.5, "should_retry": True,
             "issues": [{"severity": "critical", "text": "still bad"}],
             "suggestions": ["fix harder"]},
        ],
        settings=settings,
    )
    with pytest.raises(SceneDirectorError):
        make_scene_plan(llm, sb, 0, [], max_critic_retries=1)


def test_critic_strict_passes_if_recheck_improved():
    """kadr_strict_critic=1 + retry улучшил → не raises, возвращает plan."""
    sb = _make_storyboard()
    settings = _FakeSettings()
    settings.kadr_strict_critic = 1
    llm = FakeLLMClient(
        sd_responses=[_make_plan_dict(), _make_plan_dict()],
        critic_responses=[
            {"alignment_score": 0.45, "should_retry": True,
             "issues": [{"severity": "critical", "text": "initial bad"}],
             "suggestions": ["fix"]},
            {"alignment_score": 0.80, "should_retry": False,
             "issues": [], "suggestions": []},
        ],
        settings=settings,
    )
    plan = make_scene_plan(llm, sb, 0, [], max_critic_retries=1)
    assert plan.scene_id == "s_001"
    assert llm.sd_calls == 2
    assert llm.critic_calls == 2