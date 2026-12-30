import re
from typing import Annotated, Literal, Optional
from pydantic import BaseModel, Field, model_validator
from ..numeric_evidence import contains_quantitative_claim

_CONNECTOR_TYPES = {"arrow", "line", "connector"}
def _has_numeric(text: str) -> bool:
    return contains_quantitative_claim(text)


class SpeechAnchor(BaseModel):
    anchor_id: str
    text_excerpt: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    source_scene_id: Optional[str] = None

    @model_validator(mode="after")
    def _check_range(self):
        if self.end_ms <= self.start_ms:
            raise ValueError("speech anchor end_ms must be > start_ms")
        duration_s = (self.end_ms - self.start_ms) / 1000.0
        expected = max(len(self.text_excerpt), 1) / 15.0
        if duration_s < expected * 0.2 or duration_s > expected * 5.0:
            raise ValueError("speech anchor range length must match text_excerpt")
        return self


class StyleBible(BaseModel):
    """Video-wide design system. Legacy comic profiles remain readable."""
    style_profile: Literal[
        "sketch_infographic", "editorial_tech_comic", "clean_explainer"
    ] = "sketch_infographic"
    palette: dict[str, str] = Field(default_factory=lambda: {
        "ink": "#20242a",
        "paper": "#f6f2e9",
        "blue": "#3677a8",
        "yellow": "#e9b949",
        "red": "#c6534a",
    })
    character_id: str = "guide"
    character_appearance: str = "guide_default"
    recurring_motif: str = ""


class TextContent(BaseModel):
    text: str
    source_refs: list[str] = Field(default_factory=list)
    text_source_ref: Optional[str] = None

    @model_validator(mode="after")
    def _numeric_needs_source(self):
        if _has_numeric(self.text) and not self.source_refs and not self.text_source_ref:
            raise ValueError("numeric text requires a trusted text_source_ref or source_refs entry")
        return self


class ShapeObject(BaseModel):
    object_id: str
    kind: Literal["shape"] = "shape"
    shape_type: Literal["rect", "circle", "arrow", "line", "connector", "ui"]
    start_object_id: Optional[str] = None
    end_object_id: Optional[str] = None
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    color: Optional[str] = None
    opacity: float = 1.0
    label: Optional[str] = None
    stroke_width: float = 3.0
    dash: bool = False

    # --- UI primitives (shape_type == "ui") ---
    ui_kind: Optional[Literal[
        "phone", "laptop", "watch",
        "card", "list_row", "toggle", "chat_bubble", "search_bar",
        "badge", "progress", "icon", "icon_grid",
        "chart_bars", "chart_line", "stat_card", "gauge",
        "atom", "wave", "molecule", "dna",
        "timeline", "clock", "calendar", "map_pin", "coin",
        "flow_node", "infographic_ring",
        "browser_window", "video_editor", "desktop_screen",
        "sound_bubble", "panel_frame", "character",
        "speech_balloon", "sfx_burst", "narration_box",
        "speed_lines", "halftone_bg",
    ]] = None
    subtitle: Optional[str] = None
    icon: Optional[str] = None
    state: Optional[Literal["on", "off"]] = None
    emotion: Optional[Literal[
        "neutral", "happy", "surprised", "worried", "scared",
        "angry", "thinking",
    ]] = None
    pose: Optional[Literal[
        "stand", "pointing", "hands_up", "crossed", "working",
    ]] = None
    direction: Optional[Literal["horizontal", "vertical", "diagonal"]] = None
    value: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    # Required to render quantitative values/series. Must match a source_ref
    # declared on the current StoryboardScene (or "transcript").
    value_source_ref: Optional[str] = None
    values: Optional[list[float]] = None
    items: Optional[list[str]] = None

    @model_validator(mode="after")
    def _connector_needs_both_ends(self):
        if self.shape_type in _CONNECTOR_TYPES:
            if not self.start_object_id or not self.end_object_id:
                raise ValueError("connector must provide both start_object_id and end_object_id")
        if self.shape_type == "ui" and not self.ui_kind:
            raise ValueError("shape_type='ui' requires ui_kind")
        if self.values is not None:
            if any(not isinstance(v, (int, float)) or not 0.0 <= float(v) <= 1.0 for v in self.values):
                raise ValueError("quantitative UI values must be numeric in the 0..1 range")
        return self


class TextObject(BaseModel):
    object_id: str
    kind: Literal["text"] = "text"
    content: TextContent
    role: Literal["headline", "caption", "label", "badge", "title", "kinetic"] = "caption"
    x: float = 0.0
    y: float = 0.0
    width: float = 400.0
    height: float = 100.0
    font_size: int = 48
    color: Optional[str] = None

class PrimitiveObject(BaseModel):
    """Low-level drawing primitive. Universal language for arbitrary objects.

    Coordinates are absolute frame coords (1920×1080).
    bbox (x,y,w,h) used for coercion / overlap / contrast — required.
    """
    object_id: str
    kind: Literal["primitive"] = "primitive"
    primitive_type: Literal[
        "rect", "circle", "ellipse", "line", "polyline", "polygon", "path"
    ]
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    fill: Optional[str] = None
    stroke: Optional[str] = None
    stroke_width: float = 3.0
    rx: float = 0.0
    points: Optional[list[list[float]]] = None
    d: Optional[str] = None
    opacity: float = 1.0

    @model_validator(mode="after")
    def _check_primitive_fields(self):
        if self.primitive_type in ("line", "polyline", "polygon"):
            if not self.points or len(self.points) < 2:
                raise ValueError(
                    f"primitive_type={self.primitive_type!r} requires points (>=2 points)"
                )
        if self.primitive_type == "path" and not self.d:
            raise ValueError("primitive_type='path' requires d (SVG path)")
        return self
    
class Event(BaseModel):
    event_id: str
    action: Literal["move", "fade", "scale", "rotate", "show", "hide"]
    target_object_id: str
    start_ms: int = Field(default=0, ge=0)
    duration_ms: int = Field(default=400, ge=1)
    params: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def _move_params(self):
        if self.action != "move":
            return self
        allowed = {"from", "to"}
        extra = set(self.params.keys()) - allowed
        if extra:
            raise ValueError(
                f"move accepts only {{from, to}}; got extra: {sorted(extra)}"
            )
        for key in ("from", "to"):
            if key in self.params:
                val = self.params[key]
                if not (isinstance(val, (list, tuple)) and len(val) >= 2):
                    raise ValueError(
                        f"move.{key} must be [x, y] pair; got {val!r}"
                    )
        return self


class Composition(BaseModel):
    objects: list[
        Annotated[ShapeObject | TextObject | PrimitiveObject, Field(discriminator="kind")]
    ] = Field(default_factory=list)
    background: Optional[str] = None

    @model_validator(mode="after")
    def _ids_unique_and_links(self):
        ids = [o.object_id for o in self.objects]
        if len(ids) != len(set(ids)):
            raise ValueError("object_id must be unique within a composition")
        all_ids = set(ids)
        for o in self.objects:
            if isinstance(o, ShapeObject) and o.shape_type in _CONNECTOR_TYPES:
                if o.start_object_id not in all_ids or o.end_object_id not in all_ids:
                    raise ValueError(f"connector {o.object_id} references unknown object_id")
                if o.start_object_id == o.end_object_id:
                    raise ValueError(
                        f"connector {o.object_id} must connect two different objects "
                        f"(start_object_id == end_object_id == {o.start_object_id!r})"
                    )
        return self


class Shot(BaseModel):
    shot_id: str
    duration_ms: int = Field(ge=500)
    composition: Composition
    narration_text: Optional[str] = None
    narration_source_refs: list[str] = Field(default_factory=list)
    speech_anchors: list[SpeechAnchor] = Field(default_factory=list)
    events: list[Event] = Field(default_factory=list)


class ContinuityRef(BaseModel):
    previous_scene_id: Optional[str] = None
    keep_character_ids: list[str] = Field(default_factory=list)
    keep_palette: bool = True


class SceneCompositionPlan(BaseModel):
    scene_id: str
    title: str
    shots: list[Shot] = Field(min_length=1)
    continuity_ref: Optional[ContinuityRef] = None
    notes: Optional[str] = None
    peeps: list[dict] | None = None
    # True = include Mermaid raster layer; False = prefer a richer native UI flow.
    # None = automatic (legacy plans default to including the enabled layer).
    render_sketch: bool | None = None
    visual_mode: Optional[Literal[
        "hero", "flow", "comparison", "product_ui", "chart", "guide"
    ]] = None
    layout_contract: Optional[dict] = None
    style_bible: Optional[StyleBible] = None

    @model_validator(mode="after")
    def _shot_ids_unique(self):
        ids = [s.shot_id for s in self.shots]
        if len(ids) != len(set(ids)):
            raise ValueError("shot_id must be unique within a scene")
        return self


class StoryboardScene(BaseModel):
    scene_id: str
    title: str
    goal: str
    target_duration_ms: int = Field(default=10000, ge=1000)
    narration: Optional[str] = None
    key_points: list[str] = Field(default_factory=list)
    visual_hint: Optional[str] = None
    archetype: Literal["FULLSCREEN", "SPLIT", "FLOW", "RADIAL"] = "FULLSCREEN"
    visual_mode: Optional[Literal[
        "hero", "flow", "comparison", "product_ui", "chart", "guide"
    ]] = None
    # Only references from this allow-list may authorize numeric visual claims.
    # The special value "transcript" means the claim is explicitly supported
    # by the source transcript, not independently verified by the web.
    source_refs: list[str] = Field(default_factory=list)
    sketch: dict | None = None      # Mermaid-спека: {layout, nodes, edges}
    peeps: list[dict] | None = None # персонажи: [{id, seed, role, x, y}]
    undraw: str | None = None       # legacy field; production path rejects it

class Storyboard(BaseModel):
    title: str
    scenes: list[StoryboardScene] = Field(min_length=1)
    visual_motif: str = ""
    style_bible: StyleBible = Field(default_factory=StyleBible)