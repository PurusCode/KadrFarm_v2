import hashlib
import html as html_mod
import logging
import math
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path
from ..config import Settings
from ..llm.schemas import (
    SceneCompositionPlan, Shot, TextObject, ShapeObject, PrimitiveObject,
)

log = logging.getLogger(__name__)

FRAME_W = 1920
FRAME_H = 1080
FRAME_AREA = FRAME_W * FRAME_H
GSAP_URL = "https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"
GSAP_MIN_SIZE = 20_000

TOKENS = {
    "bg-0": "#050a1a",
    "bg-1": "#0a1628",
    "bg-2": "#1e3a5f",
    "text": "#eef4ff",
    "text-muted": "#8ba0ba",
    "blue": "#4aa8ff",
    "yellow": "#ffdd55",
    "red": "#ff5f56",
    "white": "#ffffff",
    "accent": "#7ad",
}

_CSS_TOKENS = "\n".join(f"  --{k}: {v};" for k, v in TOKENS.items())

_CSS_TEMPLATE = """
:root {
__TOKENS__
}
* { box-sizing: border-box; }
html, body {
  margin:0; padding:0; background:#000; color: var(--text);
  font-family: 'Segoe UI Variable','Segoe UI','Inter',system-ui,sans-serif;
  -webkit-font-smoothing: antialiased;
}
#root {
  position:relative; isolation:isolate; width:1920px; height:1080px; overflow:hidden;
  background: radial-gradient(ellipse 140% 100% at 20% 0%, var(--bg-2) 0%, var(--bg-1) 55%, var(--bg-0) 100%);
}
.grid-bg {
  position:absolute; inset:0; pointer-events:none;
  background-image:
    linear-gradient(rgba(100,180,255,.035) 1px, transparent 1px),
    linear-gradient(90deg, rgba(100,180,255,.035) 1px, transparent 1px);
  background-size: 80px 80px;
}
.vignette {
  position:absolute; inset:0; pointer-events:none;
  background: radial-gradient(ellipse at center, transparent 45%, rgba(0,0,0,.55) 100%);
}
.scene-fade {
  position:absolute; inset:0; background:#000; opacity:0; z-index:99; pointer-events:none;
}
.shot { position:absolute; inset:0; }
.bg-layer { position:absolute; inset:0; z-index:1; }
.connections { position:absolute; inset:0; z-index:4; pointer-events:none; overflow:visible; }
.fg-layer { position:absolute; inset:0; z-index:5; }
.kf-bg, .kf-shape { position:absolute; }

/* === Подписи у фигур === */
.kf-shape-label {
  position:absolute; top: calc(100% + 10px); left: 50%; transform: translateX(-50%);
  font-size: 20px; font-weight: 600; color: var(--text);
  background: rgba(8,16,34,.92);
  border: 1px solid rgba(100,180,255,.35);
  padding: 6px 16px; border-radius: 999px;
  white-space: nowrap; pointer-events: none; line-height: 1.1;
  box-shadow: 0 8px 24px rgba(0,0,0,.5);
}
.kf-shape-label.inside {
  inset: 0; top: 0; left: 0; transform: none;
  background: none; border: none; box-shadow: none;
  display: flex; align-items: center; justify-content: center;
  padding: 6px 10px;
  white-space: normal; word-break: normal; overflow-wrap: break-word;
  text-align: center;
  font-weight: 700;
  text-shadow: 0 2px 8px rgba(0,0,0,.9);
  overflow: hidden;
}
.kf-shape-label.inside.panel-top {
  align-items: flex-start;      /* вертикально — к верху */
  justify-content: center;      /* горизонтально — центр */
  padding: 18px 10px 8px 10px;
}
.kf-conn-group text {
  font-family: 'Segoe UI', sans-serif; font-weight: 600; font-size: 20px;
  paint-order: stroke; stroke: var(--bg-1); stroke-width: 9px; stroke-linejoin: round;
  text-anchor: middle; pointer-events: none;
}
.kf-conn { fill: none; stroke-linecap: round; }

/* === Текстовые блоки === */
.kf-text {
  position:absolute; font-weight: 700; line-height: 1.18; text-align: center;
  letter-spacing: -0.01em; text-shadow: 0 3px 18px rgba(0,0,0,.65);
}
.kf-text.headline, .kf-text.label-pill, .kf-text.badge-pill { white-space:nowrap; }
.kf-text.headline {
  font-weight: 800; letter-spacing: -0.02em;
  text-shadow: 0 6px 28px rgba(0,0,0,.75);
}
.kf-text.caption-card {
  background: rgba(8,16,34,.92);
  border: 1px solid rgba(100,180,255,.28);
  border-radius: 20px;
  padding: 22px 36px;
  box-shadow: 0 20px 60px rgba(0,0,0,.65), inset 0 1px 0 rgba(255,255,255,.06);
  display: flex; align-items: center; justify-content: center;
  line-height: 1.25;
  max-height: 220px;
  overflow: hidden;
  word-break: normal; overflow-wrap: break-word;
}
/* Short panel captions are labels, not full narration cards. */
.kf-text.secondary-caption {
  display:block; padding:0; margin:0; background:none; border:0; border-radius:0;
  box-shadow:none; text-shadow:none; line-height:1.18; font-weight:700;
  white-space:nowrap; overflow:visible;
}
.kf-caption-inner {
  display: block;
  text-align: center;
  width: 100%;
  line-height: 1.25;
}
.kf-word {
  opacity: 0;
  display: inline;
}
.kf-text.label-pill {
  font-size: 26px; font-weight: 600;
  background: rgba(8,16,34,.9);
  border: 1px solid rgba(100,180,255,.32);
  border-radius: 999px;
  padding: 8px 20px;
  display: flex; align-items: center; justify-content: center;
  text-shadow: none;
}
.kf-text.badge-pill {
  font-size: 28px; font-weight: 700;
  background: rgba(40,120,255,.28);
  border: 1px solid rgba(100,180,255,.6);
  border-radius: 999px;
  padding: 10px 24px;
  display: flex; align-items: center; justify-content: center;
  text-shadow: none;
}

/* ========== UI PRIMITIVES ========== */
.kf-ui { position: absolute !important; }
.kf-ui-phone {
  background: #0f1621; border-radius: 42px; border: 8px solid #2a3a52;
  box-shadow: 0 24px 72px rgba(0,0,0,.7), inset 0 0 0 1px rgba(255,255,255,.05);
  overflow:hidden;
}
.kf-ui-phone .phone-notch {
  position:absolute; top: 14px; left: 50%; transform: translateX(-50%);
  width: 34%; height: 16px; background: #0a1220;
  border-radius: 12px; border: 1px solid #2a3a52;
}
.kf-ui-phone .phone-screen {
  position:absolute; inset: 36px 14px 14px 14px; background: #050a15;
  border-radius: 28px; display:flex; align-items:center; justify-content:center;
  padding: 24px;
}
.kf-ui-phone .phone-title {
  font-size: 26px; font-weight: 800; color: #eef4ff; text-align:center;
  letter-spacing:-.01em; line-height:1.15;
  display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical;
  overflow: hidden; word-break: normal; overflow-wrap: break-word;
}
.kf-ui-laptop { position:absolute; }
.kf-ui-laptop .laptop-screen {
  position:absolute; inset: 0 0 18% 0; background: #0f1621;
  border: 6px solid #2a3a52; border-radius: 14px;
  box-shadow: 0 20px 60px rgba(0,0,0,.65);
  display:flex; align-items:center; justify-content:center;
}
.kf-ui-laptop .laptop-display {
  position:absolute; inset: 14px; background: #050a15; border-radius: 6px;
  display:flex; align-items:center; justify-content:center; padding:16px;
}
.kf-ui-laptop .laptop-title {
  font-size: 24px; font-weight: 800; color: #eef4ff; text-align:center;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  overflow: hidden;
}
.kf-ui-laptop .laptop-base {
  position:absolute; left: -6%; right: -6%; bottom: 0; height: 16%;
  background: #1a2432; border-radius: 4px 4px 14px 14px;
  box-shadow: 0 8px 20px rgba(0,0,0,.5);
}
.kf-ui-watch { position:absolute; }
.kf-ui-watch .watch-band { position:absolute; left: 25%; right: 25%; background: #2a3a52; }
.kf-ui-watch .watch-band.top { top: 0; height: 22%; border-radius: 10px 10px 0 0; }
.kf-ui-watch .watch-band.bot { bottom: 0; height: 22%; border-radius: 0 0 10px 10px; }
.kf-ui-watch .watch-case {
  position:absolute; left: 0; right: 0; top: 20%; height: 60%;
  background: #0f1621; border: 5px solid #2a3a52; border-radius: 28px;
  box-shadow: 0 16px 48px rgba(0,0,0,.7);
  display:flex; align-items:center; justify-content:center;
}
.kf-ui-watch .watch-title {
  font-size: 18px; font-weight: 800; color: #eef4ff; text-align:center;
}
.kf-ui-card {
  background: rgba(8,16,34,.86); border: 1px solid rgba(100,180,255,.32);
  border-radius: 18px; padding: 20px 24px;
  box-shadow: 0 14px 48px rgba(0,0,0,.55), inset 0 1px 0 rgba(255,255,255,.06);
  display:flex; flex-direction:column; justify-content:center;
  overflow:hidden;
}
.kf-ui-card .card-accent { position:absolute; top: 0; left: 0; right: 0; height: 5px; }
.kf-ui-card .card-title {
  font-size: 22px; font-weight: 800; color: #eef4ff; line-height: 1.15;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  overflow: hidden; overflow-wrap: anywhere; word-break: normal;
}
.kf-ui-card .card-subtitle {
  font-size: 17px; color: #8ba0ba; margin-top: 8px; line-height: 1.3;
  font-weight: 500;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden; overflow-wrap: anywhere; word-break: normal;
}
.kf-ui-list-row {
  display:flex; align-items:center; gap: 18px;
  background: rgba(8,16,34,.86); border: 1px solid rgba(100,180,255,.22);
  border-radius: 16px; padding: 14px 22px;
  box-shadow: 0 8px 24px rgba(0,0,0,.4);
  overflow: hidden;
}
.kf-ui-list-row .row-icon {
  width: 56px; height: 56px; border-radius: 14px; flex-shrink: 0;
  display:flex; align-items:center; justify-content:center;
  font-size: 30px; color: #050a15;
  box-shadow: 0 4px 12px rgba(0,0,0,.4);
}
.kf-ui-list-row .row-main { flex: 1; min-width: 0; }
.kf-ui-list-row .row-title {
  font-size: 22px; font-weight: 700; color: #eef4ff;
  overflow: hidden;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  word-break: normal; overflow-wrap: break-word;
  line-height: 1.15;
}
.kf-ui-list-row .row-sub {
  font-size: 16px; color: #8ba0ba; margin-top: 4px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.kf-ui-list-row .row-chevron { font-size: 40px; color: #8ba0ba; line-height: 1; }
.kf-ui-toggle { display:flex; flex-direction:column; align-items:center; }
.kf-ui-toggle .toggle-track {
  width: 100%; flex: 1; border-radius: 999px; position: relative;
  box-shadow: inset 0 3px 10px rgba(0,0,0,.4);
}
.kf-ui-toggle .toggle-knob {
  position:absolute; top: 50%; width: 42px; height: 42px;
  background: #fff; border-radius: 50%;
  transform: translateY(-50%);
  box-shadow: 0 3px 8px rgba(0,0,0,.35);
}
.kf-ui-toggle .toggle-label {
  margin-top: 12px; font-size: 20px; font-weight: 700; color: #eef4ff;
  text-align: center;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 100%;
}
.kf-ui-chat {
  display:flex; align-items:center; gap: 16px;
  background: rgba(8,16,34,.9); border: 1px solid rgba(100,180,255,.32);
  border-radius: 24px; padding: 14px 20px;
  box-shadow: 0 10px 32px rgba(0,0,0,.5);
  overflow: hidden;
}
.kf-ui-chat .chat-icon {
  width: 52px; height: 52px; border-radius: 14px; flex-shrink: 0;
  display:flex; align-items:center; justify-content:center;
  font-size: 28px; color: #050a15;
}
.kf-ui-chat .chat-text {
  font-size: 22px; font-weight: 700; color: #eef4ff;
  line-height: 1.25;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  overflow: hidden; word-break: normal; overflow-wrap: break-word;
}
.kf-ui-search {
  display:flex; align-items:center; gap: 14px;
  background: rgba(8,16,34,.86); border: 1px solid rgba(100,180,255,.32);
  border-radius: 999px; padding: 0 26px;
  box-shadow: 0 10px 32px rgba(0,0,0,.4);
  overflow: hidden;
}
.kf-ui-search .search-glyph { font-size: 28px; color: #8ba0ba; flex-shrink:0; }
.kf-ui-search .search-text {
  font-size: 22px; color: #8ba0ba; font-weight: 500;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.kf-ui-badge {
  display:flex; align-items:center; justify-content:center;
  border-radius: 999px; padding: 0 26px; color: #050a15;
  font-weight: 800; font-size: 26px;
  box-shadow: 0 10px 28px rgba(0,0,0,.45);
  letter-spacing: -.01em;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.kf-ui-progress { display:flex; flex-direction:column; justify-content:center; }
.kf-ui-progress .progress-track {
  width: 100%; height: 18px; background: rgba(255,255,255,.1);
  border-radius: 999px; overflow: hidden;
  box-shadow: inset 0 2px 6px rgba(0,0,0,.4);
}
.kf-ui-progress .progress-fill {
  height: 100%; border-radius: 999px;
  box-shadow: 0 0 16px rgba(74,168,255,.5);
}
.kf-ui-progress .progress-indeterminate {
  width: 28%;
  animation: kf-progress-indeterminate 1.25s ease-in-out infinite alternate;
  transform-origin: left center;
}
@keyframes kf-progress-indeterminate {
  from { transform: translateX(-45%); }
  to { transform: translateX(310%); }
}
@media (prefers-reduced-motion: reduce) {
  .kf-ui-progress .progress-indeterminate { animation: none; transform: translateX(110%); }
}
.kf-ui-progress .progress-label {
  margin-top: 12px; font-size: 22px; font-weight: 700; color: #eef4ff;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.kf-ui-icon {
  border-radius: 22%; display:flex; flex-direction:column;
  align-items:center; justify-content:center;
  box-shadow: 0 16px 44px rgba(0,0,0,.5), inset 0 2px 0 rgba(255,255,255,.15);
  overflow: hidden;
}
.kf-ui-icon .icon-glyph { line-height: 1; }
.kf-ui-icon .icon-label {
  font-size: 15px; font-weight: 700;
  margin-top: 6px; text-align: center;
  text-shadow: 0 1px 0 rgba(255,255,255,.2);
  overflow: hidden;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  word-break: normal; overflow-wrap: break-word; max-width: 100%; line-height: 1.15; padding: 0 4px;
}
.kf-ui-icon-grid { display:flex; flex-direction:column; }
.kf-ui-icon-grid .grid-cells { flex: 1; display: grid; gap: 14px; }
.kf-ui-icon-grid .grid-cell {
  display:flex; align-items:center; justify-content:center;
  border-radius: 22%; font-size: 40px;
  box-shadow: 0 8px 20px rgba(0,0,0,.4);
}
.kf-ui-icon-grid .grid-label {
  margin-top: 12px; text-align: center; font-size: 20px;
  font-weight: 700; color: #eef4ff;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.kf-ui-chart-bars { display:flex; flex-direction:column; }
.kf-ui-chart-bars .bars {
  flex: 1; display:flex; gap: 12px; align-items: flex-end;
  padding: 20px;
  background: rgba(8,16,34,.5); border-radius: 14px;
}
.kf-ui-chart-bars .bar {
  flex: 1; border-radius: 8px 8px 0 0; min-height: 4px;
  box-shadow: 0 0 16px rgba(74,168,255,.35);
}
.kf-ui-chart-bars .chart-label {
  margin-top: 12px; text-align: center; font-size: 20px;
  font-weight: 700; color: #eef4ff;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.kf-ui-stat {
  background: rgba(8,16,34,.86); border: 1px solid rgba(100,180,255,.32);
  border-radius: 20px; padding: 22px 26px;
  box-shadow: 0 14px 48px rgba(0,0,0,.55);
  display:flex; flex-direction:column; align-items:center; justify-content:center;
  overflow: hidden;
}
.kf-ui-stat .stat-value {
  font-weight: 800; line-height: 1.05;
  letter-spacing: -.02em;
  text-shadow: 0 4px 20px rgba(0,0,0,.5);
  overflow: hidden;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  word-break: normal; overflow-wrap: break-word; text-align: center; max-width: 100%;
}
.kf-ui-stat .stat-label {
  margin-top: 8px; font-size: 20px; font-weight: 600;
  color: #8ba0ba; text-align: center;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 100%;
}
.kf-ui-gauge {
  border-radius: 50%; position: relative;
  box-shadow: 0 14px 44px rgba(0,0,0,.6), inset 0 0 0 6px #0a1628;
}
.kf-ui-gauge .gauge-center {
  position:absolute; inset: 20%; background: #0a1628; border-radius: 50%;
  display:flex; flex-direction:column; align-items:center; justify-content:center;
}
.kf-ui-gauge .gauge-value {
  font-size: 42px; font-weight: 800; color: #eef4ff; line-height: 1;
}
.kf-ui-gauge .gauge-label {
  margin-top: 6px; font-size: 14px; font-weight: 600; color: #8ba0ba;
  text-align:center;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 90%;
}
.kf-ui-atom { position:relative; }
.kf-ui-atom .atom-orbit {
  position:absolute; left:50%; top:50%;
  border: 3px solid; border-radius: 50%;
  transform: translate(-50%, -50%) rotate(0deg);
}
.kf-ui-atom .atom-orbit.o1 { transform: translate(-50%, -50%) rotate(0deg); }
.kf-ui-atom .atom-orbit.o2 { transform: translate(-50%, -50%) rotate(60deg); }
.kf-ui-atom .atom-orbit.o3 { transform: translate(-50%, -50%) rotate(-60deg); }
.kf-ui-atom .atom-nucleus {
  position:absolute; left:50%; top:50%; transform: translate(-50%,-50%);
  border-radius: 50%; background: #ffdd55;
  box-shadow: 0 0 24px rgba(255,221,85,.7);
}
.kf-ui-atom .atom-elec {
  position:absolute; border-radius: 50%; background: #4aa8ff;
  box-shadow: 0 0 12px #4aa8ff;
}
.kf-ui-molecule .mol-atom {
  position:absolute; border-radius: 50%;
  box-shadow: 0 6px 20px rgba(0,0,0,.5);
}
.kf-ui-molecule .mol-bond {
  position:absolute; height: 6px; background: #8ba0ba; border-radius: 3px;
  transform-origin: 0 50%;
}
.kf-ui-timeline { display:flex; align-items:center; }
.kf-ui-timeline .tl-line {
  position:absolute; left: 0; right: 0; top: 50%; height: 4px;
  background: linear-gradient(90deg, #4aa8ff, #b388ff); border-radius: 2px;
  transform: translateY(-50%);
}
.kf-ui-timeline .tl-point {
  position:absolute; width: 28px; height: 28px; border-radius: 50%;
  background: #4aa8ff; box-shadow: 0 0 16px #4aa8ff;
  transform: translate(-50%, -50%); top: 50%;
}
.kf-ui-timeline .tl-label {
  position:absolute; transform: translateX(-50%);
  font-size: 18px; font-weight: 700; color: #eef4ff;
  white-space: nowrap; text-align: center;
  background: rgba(8,16,34,.9); padding: 5px 10px; border-radius: 10px;
  border: 1px solid rgba(100,180,255,.3);
}
.kf-ui-clock {
  border-radius: 50%; background: rgba(8,16,34,.86);
  border: 6px solid #2a3a52;
  box-shadow: 0 14px 44px rgba(0,0,0,.65), inset 0 0 0 4px #0a1628;
}
.kf-ui-clock .clock-hand {
  position:absolute; left:50%; bottom: 50%; transform-origin: 50% 100%;
  background: #eef4ff; border-radius: 4px;
}
.kf-ui-clock .clock-center {
  position:absolute; left:50%; top:50%; transform: translate(-50%,-50%);
  width: 14px; height: 14px; border-radius: 50%; background: #4aa8ff;
}
.kf-ui-clock .clock-label {
  position:absolute; left:0; right:0; bottom: -44px; text-align:center;
  font-size: 20px; font-weight: 700; color: #eef4ff;
}
.kf-ui-calendar {
  background: rgba(8,16,34,.86); border: 1px solid rgba(100,180,255,.32);
  border-radius: 16px; overflow:hidden;
  box-shadow: 0 14px 44px rgba(0,0,0,.55);
}
.kf-ui-calendar .cal-head {
  background: #4aa8ff; color: #050a15; font-weight: 800;
  font-size: 22px; padding: 12px 16px; text-align: center;
  letter-spacing: -.01em;
}
.kf-ui-calendar .cal-grid {
  padding: 14px 12px 18px 12px;
  display: grid; grid-template-columns: repeat(7, 1fr); gap: 6px;
}
.kf-ui-calendar .cal-day {
  aspect-ratio: 1; display:flex; align-items:center; justify-content:center;
  font-size: 14px; font-weight: 600; color: #8ba0ba;
  border-radius: 8px;
}
.kf-ui-calendar .cal-day.hl {
  background: #4aa8ff; color: #050a15; font-weight: 800;
  box-shadow: 0 0 14px rgba(74,168,255,.7);
}
.kf-ui-mappin { position:relative; }
.kf-ui-mappin .pin-body {
  position:absolute; left: 50%; top: 0; transform: translateX(-50%);
  width: 60%; height: 72%; border-radius: 50% 50% 50% 50% / 60% 60% 40% 40%;
  box-shadow: 0 8px 20px rgba(0,0,0,.5);
}
.kf-ui-mappin .pin-dot {
  position:absolute; left: 50%; top: 20%; transform: translateX(-50%);
  width: 34%; height: 34%; border-radius: 50%; background: #eef4ff;
}
.kf-ui-mappin .pin-label {
  position:absolute; left: 50%; top: 100%; transform: translateX(-50%);
  font-size: 20px; font-weight: 700; color: #eef4ff; white-space: nowrap;
  background: rgba(8,16,34,.9); padding: 6px 14px; border-radius: 10px;
  border: 1px solid rgba(100,180,255,.32);
}
.kf-ui-coin {
  border-radius: 50%; background: radial-gradient(circle at 35% 35%, #ffdd55, #d49a20 70%, #a36e0d 100%);
  display:flex; align-items:center; justify-content:center;
  box-shadow: 0 12px 36px rgba(0,0,0,.5), inset 0 -4px 8px rgba(0,0,0,.35),
              inset 0 4px 8px rgba(255,255,255,.35);
  border: 3px solid #8f5e0a;
}
.kf-ui-coin .coin-label {
  font-size: 40%; font-weight: 800; color: #5a3d05;
  text-shadow: 0 1px 0 rgba(255,255,255,.3);
}
.kf-ui-wave { position:relative; }

/* === Блок-схема (flow diagram) === */
.kf-ui-flow-node {
  background: rgba(8, 16, 34, .92);
  border: 2px solid #4aa8ff;
  border-radius: 10px;
  display: flex; flex-direction: column;
  align-items: center; justify-content: center;
  padding: 8px 14px;
  text-align: center;
  box-shadow: 0 8px 24px rgba(0,0,0,.4);
  overflow: hidden;
}
.kf-ui-flow-node .flow-node-title {
  font-size: 18px; font-weight: 700; color: #eef4ff; line-height: 1.15;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  overflow: hidden; word-break: normal; overflow-wrap: break-word;
  max-width: 100%;
}
.kf-ui-flow-node .flow-node-sub {
  font-size: 13px; color: #8ba0ba; margin-top: 4px;
  line-height: 1.2;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden; word-break: normal; overflow-wrap: break-word;
}

/* === Радиальная инфографика (center + satellites) === */
.kf-ui-infographic-ring { position: relative; }
.kf-ui-infographic-ring .ring-center {
  position: absolute; border-radius: 50%;
  background: rgba(8,16,34,.92); border: 3px solid #4aa8ff;
  display: flex; align-items: center; justify-content: center;
  padding: 12px; text-align: center;
  box-shadow: 0 16px 48px rgba(0,0,0,.65);
  overflow: hidden;
}
.kf-ui-infographic-ring .ring-center-label {
  font-size: 16px; font-weight: 800; color: #eef4ff; line-height: 1.15;
  overflow: hidden; word-break: normal; overflow-wrap: break-word;
  display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical;
}
.kf-ui-infographic-ring .ring-sat {
  position: absolute; border-radius: 50%;
  display: flex; flex-direction: column;
  align-items: center; justify-content: center;
  box-shadow: 0 12px 32px rgba(0,0,0,.5);
  padding: 4px;
  color: #050a15;
  overflow: hidden;
}
.kf-ui-infographic-ring .ring-sat-icon {
  line-height: 1; font-weight: 700;
}
.kf-ui-infographic-ring .ring-sat-label {
  font-size: 11px; font-weight: 700; color: #050a15;
  margin-top: 2px; text-align: center; line-height: 1.1;
  overflow: hidden; text-overflow: ellipsis; max-width: 100%;
}
/* === Browser window (browser_window) === */
.kf-ui-browser {
  background: #0f1621; border-radius: 14px;
  border: 1px solid rgba(100,180,255,.35);
  box-shadow: 0 20px 60px rgba(0,0,0,.65), inset 0 0 0 1px rgba(255,255,255,.04);
  display: flex; flex-direction: column; overflow: hidden;
}
.kf-ui-browser .bw-chrome {
  height: 44px; background: #1a2432; flex-shrink: 0;
  display: flex; align-items: center; padding: 0 14px; gap: 10px;
}
.kf-ui-browser .bw-dots { display: flex; gap: 7px; flex-shrink: 0; }
.kf-ui-browser .bw-dot { width: 12px; height: 12px; border-radius: 50%; background: #4a5670; }
.kf-ui-browser .bw-tab {
  flex: 1; min-width: 0; height: 30px;
  background: #0a1628; border-radius: 8px 8px 0 0;
  display: flex; align-items: center; padding: 0 14px;
  font-size: 14px; font-weight: 600; color: #eef4ff;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.kf-ui-browser .bw-addr {
  height: 40px; background: #0a1628; flex-shrink: 0;
  display: flex; align-items: center; padding: 0 16px; gap: 10px;
  border-bottom: 1px solid rgba(100,180,255,.14);
}
.kf-ui-browser .bw-lock { font-size: 14px; color: #8ba0ba; flex-shrink: 0; }
.kf-ui-browser .bw-url {
  flex: 1; min-width: 0;
  background: rgba(255,255,255,.04); border-radius: 6px;
  padding: 5px 12px; font-size: 14px; color: #8ba0ba;
  font-family: 'Consolas','Courier New',monospace;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.kf-ui-browser .bw-content {
  flex: 1; min-height: 0;
  background: #050a15; display: flex; align-items: center; justify-content: center;
  padding: 24px; overflow: hidden;
}
.kf-ui-browser .bw-page {
  display: flex; flex-direction: column; align-items: center;
  gap: 14px; text-align: center; max-width: 100%;
}
.kf-ui-browser .bw-page-icon { font-size: 64px; line-height: 1; }
.kf-ui-browser .bw-page-title {
  font-size: 28px; font-weight: 800; color: #eef4ff;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  max-width: 100%;
}
.kf-ui-browser .bw-page-url {
  font-size: 16px; color: #8ba0ba;
  font-family: 'Consolas','Courier New',monospace;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  max-width: 100%;
}

/* === Video editor (video_editor) === */
.kf-ui-vedit {
  background: #0f1621; border-radius: 14px;
  border: 1px solid rgba(100,180,255,.35);
  box-shadow: 0 20px 60px rgba(0,0,0,.65);
  display: flex; flex-direction: column; overflow: hidden;
}
.kf-ui-vedit .ve-topbar {
  height: 44px; background: #1a2432; flex-shrink: 0;
  display: flex; align-items: center; padding: 0 16px; gap: 10px;
}
.kf-ui-vedit .ve-tool {
  width: 28px; height: 28px; border-radius: 6px;
  background: rgba(100,180,255,.14);
  display: flex; align-items: center; justify-content: center;
  font-size: 14px; flex-shrink: 0; color: #eef4ff;
}
.kf-ui-vedit .ve-project {
  flex: 1; min-width: 0;
  font-size: 15px; font-weight: 700; color: #eef4ff;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.kf-ui-vedit .ve-preview-wrap {
  flex: 1; min-height: 0; padding: 16px;
  background: #0a1628;
  display: flex; align-items: center; justify-content: center;
}
.kf-ui-vedit .ve-preview {
  width: 100%; height: 100%;
  background: #000; border-radius: 8px; position: relative;
  display: flex; align-items: center; justify-content: center;
  box-shadow: 0 8px 32px rgba(0,0,0,.65), inset 0 0 0 2px rgba(100,180,255,.2);
  overflow: hidden;
}
.kf-ui-vedit .ve-preview-icon {
  font-size: 96px; line-height: 1; opacity: .85;
}
.kf-ui-vedit .ve-preview-badge {
  position: absolute; bottom: 12px; left: 50%;
  transform: translateX(-50%);
  background: rgba(5,10,26,.86); border: 1px solid rgba(100,180,255,.32);
  border-radius: 999px; padding: 4px 14px;
  font-size: 12px; font-weight: 700; color: #eef4ff;
  white-space: nowrap; max-width: 90%;
  overflow: hidden; text-overflow: ellipsis;
}
.kf-ui-vedit .ve-timeline {
  height: 66px; background: #0a1628; flex-shrink: 0;
  padding: 10px 16px; display: flex; align-items: stretch; gap: 8px;
  border-top: 1px solid rgba(100,180,255,.14);
}
.kf-ui-vedit .ve-clip {
  flex: 1; min-width: 60px;
  background: linear-gradient(180deg, #4aa8ff 0%, #3a8ce8 100%);
  border-radius: 6px; display: flex; align-items: center; justify-content: center;
  font-size: 12px; font-weight: 700; color: #050a15;
  padding: 0 8px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  box-shadow: 0 3px 10px rgba(74,168,255,.35);
}
.kf-ui-vedit .ve-clip.alt {
  background: linear-gradient(180deg, #b388ff 0%, #9066d8 100%);
  box-shadow: 0 3px 10px rgba(179,136,255,.35);
}

/* === Desktop screen (desktop_screen) === */
.kf-ui-desktop {
  border-radius: 14px; overflow: hidden; position: relative;
  background: radial-gradient(ellipse at 20% 0%, #1e3a5f 0%, #0a1628 55%, #050a1a 100%);
  border: 1px solid rgba(100,180,255,.35);
  box-shadow: 0 20px 60px rgba(0,0,0,.65);
  display: flex; flex-direction: column;
}
.kf-ui-desktop .dt-icons {
  flex: 1; min-height: 0; padding: 32px 32px 16px 32px;
  display: grid; grid-template-columns: repeat(5, 1fr);
  gap: 24px; align-content: start;
}
.kf-ui-desktop .dt-icon {
  display: flex; flex-direction: column; align-items: center; gap: 8px;
  text-align: center;
}
.kf-ui-desktop .dt-icon-glyph {
  width: 76px; height: 76px; border-radius: 18px;
  background: rgba(8,16,34,.72);
  border: 1px solid rgba(100,180,255,.35);
  display: flex; align-items: center; justify-content: center;
  font-size: 40px; line-height: 1;
  box-shadow: 0 8px 20px rgba(0,0,0,.45);
}
.kf-ui-desktop .dt-icon-label {
  font-size: 14px; font-weight: 600; color: #eef4ff;
  text-shadow: 0 2px 6px rgba(0,0,0,.7);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  max-width: 100%;
}
.kf-ui-desktop .dt-taskbar {
  height: 56px; background: rgba(10,22,40,.94);
  border-top: 1px solid rgba(100,180,255,.25);
  display: flex; align-items: center; gap: 16px;
  padding: 0 20px; flex-shrink: 0;
}
.kf-ui-desktop .dt-start {
  width: 36px; height: 36px; border-radius: 8px;
  background: rgba(74,168,255,.35);
  display: flex; align-items: center; justify-content: center;
  font-size: 18px; color: #eef4ff; flex-shrink: 0;
}
.kf-ui-desktop .dt-search {
  flex: 1; min-width: 0; height: 36px;
  background: rgba(8,16,34,.86);
  border: 1px solid rgba(100,180,255,.22);
  border-radius: 999px; padding: 0 16px;
  display: flex; align-items: center;
  font-size: 14px; color: #8ba0ba;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.kf-ui-desktop .dt-clock {
  font-size: 14px; font-weight: 700; color: #eef4ff;
  font-family: 'Consolas','Courier New',monospace; flex-shrink: 0;
}
/* === P1f Comic style === */
.kf-ui-sound {
  border: 5px solid #050a15;
  border-radius: 30% 70% 70% 30% / 30% 30% 70% 70%;
  display: flex; align-items: center; justify-content: center;
  transform: rotate(-4deg);
  box-shadow: 5px 5px 0 rgba(0,0,0,.65);
  overflow: hidden;
  padding: 8px 22px;
}
.kf-ui-sound .sound-text {
  font-weight: 900; color: #050a15;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  line-height: 1;
  text-align: center;
  white-space: nowrap;
  text-shadow: 2px 2px 0 rgba(0,0,0,.25);
}

.kf-ui-panel-frame {
  background: rgba(8,16,34,.92);
  border: 8px solid #050a15;
  border-radius: 6px;
  box-shadow: 6px 6px 0 rgba(0,0,0,.65);
  display: flex; flex-direction: column;
  align-items: center; justify-content: flex-start;
  padding: 14px 22px 18px 22px;
  overflow: hidden;
}
.kf-ui-panel-frame .panel-frame-label {
  font-size: 28px; font-weight: 900; color: #eef4ff;
  text-align: center; line-height: 1.15;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  overflow: hidden; word-break: normal; overflow-wrap: break-word;
  max-width: 100%;
  text-shadow: 0 2px 8px rgba(0,0,0,.6);
}
.kf-ui-panel-frame .panel-frame-subtitle {
  font-size: 18px; font-weight: 600; color: #8ba0ba;
  margin-top: 10px; text-align: center; line-height: 1.3;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden; max-width: 100%;
}

.kf-ui-character {
  display: flex; align-items: center; justify-content: center;
}
.kf-ui-character svg {
  width: 100%; height: 100%; overflow: visible;
}
.kf-ui-character .character-label {
  position: absolute;
  bottom: -26px; left: 50%; transform: translateX(-50%);
  font-size: 16px; font-weight: 700; color: #eef4ff;
  background: rgba(8,16,34,.92);
  padding: 4px 12px; border-radius: 999px;
  border: 1px solid rgba(100,180,255,.35);
  white-space: nowrap;
  max-width: 140%;
  overflow: hidden; text-overflow: ellipsis;
}

.kf-text.kinetic {
  font-weight: 900;
  text-transform: uppercase;
  letter-spacing: 0.02em;
  -webkit-text-stroke: 6px #050a15;
  paint-order: stroke fill;
  transform: rotate(-3deg);
  transform-origin: center center;
  text-shadow: none;
  line-height: 1.05;
  white-space: nowrap;
  max-width: 100%;
}
/* === P1f2 Comic Engine v2 === */
.kf-ui-speech-balloon {
  background: #f2eadb;
  border: 5px solid #050a15;
  border-radius: 32px;
  padding: 22px 32px;
  display: flex; align-items: center; justify-content: center;
  box-shadow: 5px 5px 0 rgba(0,0,0,.65);
  color: #050a15;
}
.kf-ui-speech-balloon::before {
  content: ""; position: absolute;
  bottom: -30px; left: 40px;
  width: 0; height: 0;
  border-style: solid;
  border-width: 30px 30px 0 0;
  border-color: #050a15 transparent transparent transparent;
}
.kf-ui-speech-balloon::after {
  content: ""; position: absolute;
  bottom: -22px; left: 44px;
  width: 0; height: 0;
  border-style: solid;
  border-width: 22px 22px 0 0;
  border-color: #f2eadb transparent transparent transparent;
}
.kf-ui-speech-balloon .sb-text {
  font-size: 26px; font-weight: 800;
  color: #050a15; text-align: center; line-height: 1.25;
  overflow: hidden; word-break: normal; overflow-wrap: break-word;
}

.kf-ui-sfx-burst {
  display: flex; align-items: center; justify-content: center;
}
.kf-ui-sfx-burst svg {
  position: absolute; inset: 0; width: 100%; height: 100%;
  overflow: visible;
}
.kf-ui-sfx-burst .sfx-text {
  position: relative; z-index: 1;
  font-weight: 900; color: #050a15;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  line-height: 1; text-align: center;
  transform: rotate(-6deg);
}

.kf-ui-narration-box {
  background: #f2eadb;
  border: 4px solid #050a15;
  border-radius: 4px;
  padding: 16px 24px;
  box-shadow: 4px 4px 0 rgba(0,0,0,.65);
  display: flex; flex-direction: column;
  justify-content: center; align-items: flex-start;
  gap: 6px; overflow: hidden;
}
.kf-ui-narration-box .nb-label {
  font-size: 22px; font-weight: 800; color: #050a15;
  line-height: 1.2; text-align: left;
  overflow: hidden; word-break: normal; overflow-wrap: break-word;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  max-width: 100%;
}
.kf-ui-narration-box .nb-subtitle {
  font-size: 16px; font-weight: 600; color: #4a4a52;
  line-height: 1.25; text-align: left;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  max-width: 100%;
}

.kf-ui-speed-lines { overflow: hidden; }
.kf-ui-speed-lines svg { width: 100%; height: 100%; display: block; }

.kf-ui-halftone-bg {
  background-color: transparent;
  opacity: 0.35;
}
/* === Low-level primitives === */
.kf-prim { position: absolute; }
.kf-prim-svg {
  position: absolute; left: 0; top: 0;
  width: 1920px; height: 1080px;
  overflow: visible; pointer-events: none;
}
"""

CSS = _CSS_TEMPLATE.replace("__TOKENS__", _CSS_TOKENS)

_SKETCH_THEME_CSS = r"""
#root.sketch-infographic { background:var(--paper); color:var(--ink); }
#root.sketch-infographic .grid-bg {
  opacity:.22;
  background-image: radial-gradient(rgba(32,36,42,.12) .8px, transparent .8px);
  background-size: 18px 18px;
}
#root.sketch-infographic .vignette { background:linear-gradient(180deg,rgba(255,255,255,0),rgba(32,36,42,.035)); }
#root.sketch-infographic .scene-fade { background:var(--paper); }
#root.sketch-infographic .kf-text { text-shadow:none!important; color:var(--ink); }
#root.sketch-infographic .kf-text.headline { font-family:Georgia,'Times New Roman',serif; font-weight:700; letter-spacing:-.02em; }
#root.sketch-infographic .kf-text.caption-card {
  background:rgba(255,255,255,.88); border:1.5px solid rgba(32,36,42,.32);
  border-radius:14px; color:var(--ink); box-shadow:4px 5px 0 rgba(32,36,42,.10);
}
#root.sketch-infographic .kf-text.secondary-caption {
  color:var(--ink); background:none; border:0; box-shadow:none; text-shadow:none;
}
#root.sketch-infographic .kf-text.label-pill,
#root.sketch-infographic .kf-text.badge-pill {
  color:var(--ink); background:rgba(255,255,255,.88); border:1px solid rgba(32,36,42,.3);
  box-shadow:2px 3px 0 rgba(32,36,42,.08); text-shadow:none;
}
#root.sketch-infographic .kf-shape-label { color:var(--ink); background:rgba(255,255,255,.9); border:1px solid rgba(32,36,42,.22); box-shadow:none; }
#root.sketch-infographic .kf-ui-phone { background:var(--paper); border-color:var(--ink); box-shadow:4px 5px 0 rgba(32,36,42,.12); }
#root.sketch-infographic .kf-ui-phone .phone-screen { background:#fff; }
#root.sketch-infographic .kf-ui-phone .phone-title { color:var(--ink); text-shadow:none; }
#root.sketch-infographic .kf-ui-progress .progress-track { background:rgba(32,36,42,.12); box-shadow:none; }
#root.sketch-infographic .kf-ui-progress .progress-fill { box-shadow:none; }
#root.sketch-infographic .kf-ui-progress .progress-label,
#root.sketch-infographic .kf-ui-icon-grid .grid-label,
#root.sketch-infographic .kf-ui-chart-bars .chart-label { color:var(--ink); }
#root.sketch-infographic .kf-ui-chart-bars .bars { background:rgba(255,255,255,.72); border:1px solid rgba(32,36,42,.18); }
#root.sketch-infographic .kf-ui-stat { background:rgba(255,255,255,.9); border:1.5px solid rgba(32,36,42,.3); box-shadow:4px 5px 0 rgba(32,36,42,.10); }
#root.sketch-infographic .kf-ui-stat .stat-value { text-shadow:none; }
#root.sketch-infographic .kf-ui-stat .stat-label { color:rgba(32,36,42,.7); }
#root.sketch-infographic .kf-ui-gauge { box-shadow:none; }
#root.sketch-infographic .kf-ui-gauge .gauge-center { background:var(--paper); }
#root.sketch-infographic .kf-ui-gauge .gauge-value { color:var(--ink); }
#root.sketch-infographic .kf-ui-gauge .gauge-label { color:rgba(32,36,42,.7); }
#root.sketch-infographic .kf-ui-icon { box-shadow:2px 3px 0 rgba(32,36,42,.12); }
#root.sketch-infographic .kf-ui-icon-grid .grid-cell { box-shadow:1px 2px 0 rgba(32,36,42,.10); }
/* Shared paper treatment for the core native UI primitives. */
#root.sketch-infographic .kf-ui-card,
#root.sketch-infographic .kf-ui-list-row,
#root.sketch-infographic .kf-ui-chat,
#root.sketch-infographic .kf-ui-search,
#root.sketch-infographic .kf-ui-browser,
#root.sketch-infographic .kf-ui-vedit,
#root.sketch-infographic .kf-ui-panel-frame,
#root.sketch-infographic .kf-ui-sound {
  background:#fffdf8; color:var(--ink); border:1.5px solid rgba(32,36,42,.34);
  box-shadow:3px 4px 0 rgba(32,36,42,.09);
}
#root.sketch-infographic .kf-ui-card .card-title,
#root.sketch-infographic .kf-ui-list-row .row-title,
#root.sketch-infographic .kf-ui-chat .chat-text,
#root.sketch-infographic .kf-ui-phone .phone-title,
#root.sketch-infographic .kf-ui-laptop .laptop-title,
#root.sketch-infographic .kf-ui-watch .watch-title,
#root.sketch-infographic .kf-ui-browser .bw-tab,
#root.sketch-infographic .kf-ui-browser .bw-page-title,
#root.sketch-infographic .kf-ui-panel-frame .panel-frame-label,
#root.sketch-infographic .kf-ui-toggle .toggle-label { color:var(--ink); text-shadow:none; }
#root.sketch-infographic .kf-ui-card .card-subtitle,
#root.sketch-infographic .kf-ui-list-row .row-sub,
#root.sketch-infographic .kf-ui-list-row .row-chevron,
#root.sketch-infographic .kf-ui-search .search-text,
#root.sketch-infographic .kf-ui-search .search-glyph,
#root.sketch-infographic .kf-ui-browser .bw-lock,
#root.sketch-infographic .kf-ui-browser .bw-page-url,
#root.sketch-infographic .kf-ui-panel-frame .panel-frame-subtitle { color:rgba(32,36,42,.68); }
#root.sketch-infographic .kf-ui-laptop .laptop-screen,
#root.sketch-infographic .kf-ui-laptop .laptop-display,
#root.sketch-infographic .kf-ui-watch .watch-case,
#root.sketch-infographic .kf-ui-browser .bw-content,
#root.sketch-infographic .kf-ui-browser .bw-addr,
#root.sketch-infographic .kf-ui-browser .bw-tab { background:#fffdf8; }
#root.sketch-infographic .kf-ui-laptop .laptop-base,
#root.sketch-infographic .kf-ui-watch .watch-band,
#root.sketch-infographic .kf-ui-browser .bw-chrome { background:#e9e3d8; }
#root.sketch-infographic .kf-ui-laptop .laptop-screen,
#root.sketch-infographic .kf-ui-watch .watch-case { border-color:var(--ink); box-shadow:3px 4px 0 rgba(32,36,42,.10); }
#root.sketch-infographic .kf-ui-panel-frame { border-color:var(--ink); border-width:2px; border-radius:12px; }
#root.sketch-infographic .kf-ui-character .character-label { color:var(--ink); background:#fffdf8; border-color:rgba(32,36,42,.25); }
#root.sketch-infographic .kf-ui-timeline .tl-label { color:var(--ink); background:#fffdf8; border-color:rgba(32,36,42,.25); }
#root.sketch-infographic .kf-ui-clock { background:#fffdf8; border-color:var(--ink); box-shadow:3px 4px 0 rgba(32,36,42,.10), inset 0 0 0 4px #e9e3d8; }
#root.sketch-infographic .kf-ui-clock .clock-hand { background:var(--ink); }
#root.sketch-infographic .kf-ui-clock .clock-label { color:var(--ink); }
#root.sketch-infographic .kf-ui-calendar { background:#fffdf8; border-color:rgba(32,36,42,.28); box-shadow:3px 4px 0 rgba(32,36,42,.08); }
#root.sketch-infographic .kf-ui-calendar .cal-head { background:#e9b949; color:var(--ink); }
#root.sketch-infographic .kf-ui-calendar .cal-day { color:rgba(32,36,42,.72); }
#root.sketch-infographic .kf-ui-calendar .cal-day.hl { background:#3677a8; color:#fff; box-shadow:none; }
#root.sketch-infographic .kf-ui-desktop { background:#eee8de; border-color:var(--ink); box-shadow:3px 4px 0 rgba(32,36,42,.10); }
#root.sketch-infographic .kf-ui-desktop .dt-icon-glyph,
#root.sketch-infographic .kf-ui-desktop .dt-search { background:#fffdf8; border-color:rgba(32,36,42,.22); color:var(--ink); box-shadow:none; }
#root.sketch-infographic .kf-ui-desktop .dt-icon-label,
#root.sketch-infographic .kf-ui-desktop .dt-clock { color:var(--ink); text-shadow:none; }
#root.sketch-infographic .kf-ui-desktop .dt-taskbar { background:#e4ddd2; border-color:rgba(32,36,42,.18); }
#root.sketch-infographic .kf-ui-vedit .ve-topbar,
#root.sketch-infographic .kf-ui-vedit .ve-preview-wrap,
#root.sketch-infographic .kf-ui-vedit .ve-timeline { background:#e9e3d8; color:var(--ink); border-color:rgba(32,36,42,.18); }
#root.sketch-infographic .kf-ui-vedit .ve-project { color:var(--ink); text-shadow:none; }
#root.sketch-infographic .kf-ui-vedit .ve-preview { background:#fffdf8; box-shadow:inset 0 0 0 1px rgba(32,36,42,.22); }
#root.sketch-infographic .kf-ui-speech-balloon,
#root.sketch-infographic .kf-ui-narration-box { background:#fffdf8; color:var(--ink); border-color:rgba(32,36,42,.32); box-shadow:3px 4px 0 rgba(32,36,42,.08); }
#root.sketch-infographic .kf-sketch-zone img { filter: drop-shadow(2px 3px 1px rgba(32,36,42,.10)); }
"""


def _esc(s):
    return html_mod.escape(str(s), quote=True)


def _is_light_color(hex_color: str) -> bool:
    """True if color is light (luminance > 0.55). Accounts for alpha over dark bg."""
    try:
        h = str(hex_color).strip().lower()
        if h.startswith("rgba") or h.startswith("rgb"):
            inside = h.split("(", 1)[1].split(")", 1)[0]
            parts = [p.strip() for p in inside.split(",")]
            if len(parts) < 3:
                return False
            r = float(parts[0])
            g = float(parts[1])
            b = float(parts[2])
            alpha = float(parts[3]) if len(parts) > 3 else 1.0
            bg = 13.0  # ~5% luminance — наша тёмная подложка
            eff_r = r * alpha + bg * (1 - alpha)
            eff_g = g * alpha + bg * (1 - alpha)
            eff_b = b * alpha + bg * (1 - alpha)
            lum = (0.299 * eff_r + 0.587 * eff_g + 0.114 * eff_b) / 255.0
            return lum > 0.55
        h = h.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) == 6:
            r = int(h[0:2], 16)
            g = int(h[2:4], 16)
            b = int(h[4:6], 16)
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
            return lum > 0.55
    except (ValueError, TypeError, IndexError):
        return False
    return False


def _parse_color_rgb(color: str):
    """Return (r,g,b) 0..255 or None."""
    try:
        c = str(color).strip().lower()
        if c.startswith("rgba") or c.startswith("rgb"):
            inside = c.split("(", 1)[1].split(")", 1)[0]
            parts = [p.strip() for p in inside.split(",")]
            if len(parts) >= 3:
                r = int(float(parts[0]))
                g = int(float(parts[1]))
                b = int(float(parts[2]))
                return r, g, b
            return None
        c = c.lstrip("#")
        if len(c) == 3:
            c = "".join(ch * 2 for ch in c)
        if len(c) == 6:
            return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except (ValueError, TypeError, IndexError):
        return None
    return None


def _is_dark_color(color: str) -> bool:
    rgb = _parse_color_rgb(color)
    if rgb is None:
        return False
    r, g, b = rgb
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return lum < 0.35


def _obj_center(obj):
    return (obj.x + obj.width / 2.0, obj.y + obj.height / 2.0)


def _is_bg_rect(obj):
    if not isinstance(obj, ShapeObject):
        return False
    if obj.shape_type == "rect" and obj.width * obj.height >= FRAME_AREA * 0.5:
        return True
    if obj.shape_type == "ui" and obj.ui_kind in (
        "panel_frame", "halftone_bg", "speed_lines"
    ):
        return True
    return False


def _is_connector(obj):
    return isinstance(obj, ShapeObject) and obj.shape_type in ("line", "arrow", "connector")


def _shape_div(obj, css_class="kf-shape", default_color=None):
    color = obj.color or default_color or TOKENS["accent"]
    radius = "50%" if obj.shape_type == "circle" else ("16px" if obj.width > 300 else "10px")
    style = (f"left:{obj.x:.0f}px;top:{obj.y:.0f}px;"
             f"width:{obj.width:.0f}px;height:{obj.height:.0f}px;"
             f"background:{color};border-radius:{radius};opacity:{obj.opacity};")
    if obj.shape_type == "rect" and obj.width > 300:
        style += "border:1px solid rgba(120,190,255,.25);box-shadow:0 12px 40px rgba(0,0,0,.35);"
    label_html = ""
    if obj.label and css_class != "kf-bg" and obj.width >= 60 and obj.height >= 40:
        # панель (большой rect >500×200): подпись СВЕРХУ — её не перекроют
        # вложенные stat_card / card / icon_grid, которые обычно по центру
        is_panel = obj.width > 500 and obj.height > 200
        extra_cls = " panel-top" if is_panel else ""
        max_fs = 22 if is_panel else 18
        fs = max(11, min(int(min(obj.width, obj.height) * 0.16), max_fs))
        label_color = "#050a15" if _is_light_color(color) else "#eef4ff"
        label_html = (
            f'<div class="kf-shape-label inside{extra_cls}" '
            f'style="font-size:{fs}px;color:{label_color};">{_esc(obj.label)}</div>'
        )
    return f'<div class="{css_class}" data-obj="{_esc(obj.object_id)}" style="{style}">{label_html}</div>'


# ============================================================
# UI primitives
# ============================================================

def _ui_phone(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    return (
        f'<div class="kf-ui kf-ui-phone" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="phone-notch"></div>'
        f'<div class="phone-screen"><div class="phone-title">{label}</div></div>'
        f'</div>'
    )


def _ui_laptop(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    return (
        f'<div class="kf-ui kf-ui-laptop" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="laptop-screen"><div class="laptop-display">'
        f'<div class="laptop-title">{label}</div></div></div>'
        f'<div class="laptop-base"></div>'
        f'</div>'
    )


def _ui_watch(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    return (
        f'<div class="kf-ui kf-ui-watch" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="watch-band top"></div>'
        f'<div class="watch-band bot"></div>'
        f'<div class="watch-case"><div class="watch-title">{label}</div></div>'
        f'</div>'
    )


def _ui_card(obj: ShapeObject) -> str:
    title = _esc(obj.label or "")
    subtitle = _esc(obj.subtitle or "")
    color = obj.color or "#4aa8ff"
    return (
        f'<div class="kf-ui kf-ui-card" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="card-accent" style="background:{color};"></div>'
        f'<div class="card-title">{title}</div>'
        + (f'<div class="card-subtitle">{subtitle}</div>' if subtitle else "")
        + f'</div>'
    )


def _ui_list_row(obj: ShapeObject) -> str:
    title = _esc(obj.label or "")
    subtitle = _esc(obj.subtitle or "")
    icon = _esc(obj.icon or "●")
    color = obj.color or "#4aa8ff"
    return (
        f'<div class="kf-ui kf-ui-list-row" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="row-icon" style="background:{color};">{icon}</div>'
        f'<div class="row-main"><div class="row-title">{title}</div>'
        + (f'<div class="row-sub">{subtitle}</div>' if subtitle else "")
        + f'</div><div class="row-chevron">›</div>'
        f'</div>'
    )


def _ui_toggle(obj: ShapeObject) -> str:
    on = (obj.state or "on") == "on"
    color = obj.color or "#4aa8ff"
    track_color = color if on else "#2a3a52"
    knob_pos = "calc(100% - 46px)" if on else "4px"
    label = _esc(obj.label or "")
    return (
        f'<div class="kf-ui kf-ui-toggle" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="toggle-track" style="background:{track_color};">'
        f'<div class="toggle-knob" style="left:{knob_pos};"></div></div>'
        + (f'<div class="toggle-label">{label}</div>' if label else "")
        + f'</div>'
    )


def _ui_chat_bubble(obj: ShapeObject) -> str:
    text = _esc(obj.label or "")
    icon = _esc(obj.icon or "💬")
    color = obj.color or "#4aa8ff"
    return (
        f'<div class="kf-ui kf-ui-chat" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="chat-icon" style="background:{color};">{icon}</div>'
        f'<div class="chat-text">{text}</div>'
        f'</div>'
    )


def _ui_search_bar(obj: ShapeObject) -> str:
    text = _esc(obj.label or "Поиск")
    return (
        f'<div class="kf-ui kf-ui-search" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<span class="search-glyph">🔍</span>'
        f'<span class="search-text">{text}</span>'
        f'</div>'
    )


def _ui_badge(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    color = obj.color or "#4aa8ff"
    return (
        f'<div class="kf-ui kf-ui-badge" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;'
        f'background:{color};">{label}</div>'
    )


def _ui_progress(obj: ShapeObject) -> str:
    value = obj.value
    fill_html = ""
    if value is not None:
        val = max(0.0, min(1.0, float(value)))
        fill_html = (
            f'<div class="progress-fill" style="width:{val*100:.0f}%;'
            f'background:{obj.color or "#4aa8ff"};"></div>'
        )
    else:
        # Indeterminate motion communicates activity without inventing a
        # percentage or implying a measured completion ratio.
        fill_html = (
            f'<div class="progress-fill progress-indeterminate" '
            f'style="background:{obj.color or "#3677a8"};"></div>'
        )
    label = _esc(obj.label or "")
    return (
        f'<div class="kf-ui kf-ui-progress" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="progress-track">{fill_html}</div>'
        + (f'<div class="progress-label">{label}</div>' if label else "")
        + f'</div>'
    )


def _ui_icon(obj: ShapeObject) -> str:
    icon = _esc(obj.icon or "⭐")
    label = _esc(obj.label or "")
    color = obj.color or "#4aa8ff"
    size = min(obj.width, obj.height)
    glyph_fs = int(size * (0.48 if label else 0.58))
    label_fs = max(11, int(size * 0.14))
    lbl_color = "#050a15" if _is_light_color(color) else "#eef4ff"
    return (
        f'<div class="kf-ui kf-ui-icon" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;'
        f'background:{color};">'
        f'<div class="icon-glyph" style="font-size:{glyph_fs}px;">{icon}</div>'
        + (f'<div class="icon-label" style="font-size:{label_fs}px;color:{lbl_color};">{label}</div>'
           if label else "")
        + f'</div>'
    )


def _ui_icon_grid(obj: ShapeObject) -> str:
    items = obj.items or ["📷", "🎵", "⚙", "✉", "📞", "★"]
    n = max(1, len(items))
    cols = max(1, int(n ** 0.5 + 0.999))
    rows = max(1, (n + cols - 1) // cols)
    color = obj.color or "#4aa8ff"
    label = _esc(obj.label or "")
    cells = "".join(
        f'<div class="grid-cell" style="background:{color};">{_esc(it)}</div>'
        for it in items
    )
    return (
        f'<div class="kf-ui kf-ui-icon-grid" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="grid-cells" style="grid-template-columns: repeat({cols}, 1fr);'
        f'grid-template-rows: repeat({rows}, 1fr);">{cells}</div>'
        + (f'<div class="grid-label">{label}</div>' if label else "")
        + f'</div>'
    )


def _ui_chart_bars(obj: ShapeObject) -> str:
    vals = obj.values
    color = obj.color or "#4aa8ff"
    label = _esc(obj.label or "")
    if vals:
        bars = "".join(
            f'<div class="bar" style="height:{max(0.0, min(1.0, float(v))) * 100:.0f}%;'
            f'background:{color};"></div>'
            for v in vals
        )
    else:
        # Empty axes communicate that there is no verified series; no dummy bars.
        bars = '<div class="chart-empty">Нет подтверждённых данных</div>'
    return (
        f'<div class="kf-ui kf-ui-chart-bars" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="bars">{bars}</div>'
        + (f'<div class="chart-label">{label}</div>' if label else "")
        + f'</div>'
    )


def _ui_chart_line(obj: ShapeObject) -> str:
    vals = obj.values
    color = obj.color or "#4aa8ff"
    label = _esc(obj.label or "")
    w, h = obj.width, obj.height
    label_h = 34
    plot_h = max(10.0, h - label_h - 10)
    pad = 12
    if vals and len(vals) >= 2:
        n = len(vals)
        pts = []
        for i, v in enumerate(vals):
            vv = max(0.0, min(1.0, float(v)))
            px = pad + (w - 2 * pad) * (i / max(1, n - 1))
            py = pad + plot_h * (1.0 - vv)
            pts.append(f"{px:.1f},{py:.1f}")
        polyline = " ".join(pts)
        dots = "".join(
            f'<circle cx="{pt.split(",")[0]}" cy="{pt.split(",")[1]}" r="6" fill="{color}" />'
            for pt in pts
        )
    else:
        polyline = f"{pad},{plot_h+pad:.1f} {w-pad},{plot_h+pad:.1f}"
        dots = '<text x="50%" y="50%" text-anchor="middle" fill="#777">Нет подтверждённых данных</text>'
    return (
        f'<div class="kf-ui kf-ui-chart-line" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{w:.0f}px;height:{h:.0f}px;">'
        f'<svg width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}" '
        f'style="background:rgba(255,255,255,.55);border:1px solid rgba(32,36,42,.16);border-radius:14px;">'
        f'<polyline points="{polyline}" fill="none" stroke="{color}" '
        f'stroke-width="4" stroke-linecap="round" stroke-linejoin="round" />'
        f'{dots}</svg>'
        + (f'<div style="position:absolute;left:0;right:0;bottom:2px;'
           f'text-align:center;font-size:20px;font-weight:700;color:#20242a;">'
           f'{label}</div>' if label else "")
        + f'</div>'
    )


def _ui_stat_card(obj: ShapeObject) -> str:
    value_text = _esc(obj.label or "")
    sub = _esc(obj.subtitle or "")
    color = obj.color or "#3677a8"
    n = max(1, len(value_text))
    w = float(obj.width or 400)
    fs = 88 if n <= 8 else 64 if n <= 14 else 48 if n <= 20 else 36
    fs = min(fs, max(22, int(w / n * 1.9)))
    content = (f'<div class="stat-value" style="color:{color};font-size:{fs}px;">{value_text}</div>'
               if value_text else "")
    return (
        f'<div class="kf-ui kf-ui-stat" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'{content}'
        + (f'<div class="stat-label">{sub}</div>' if sub else "")
        + f'</div>'
    )


def _ui_gauge(obj: ShapeObject) -> str:
    color = obj.color or "#3677a8"
    label = _esc(obj.label or "")
    if obj.value is None:
        return (
            f'<div class="kf-ui kf-ui-gauge gauge-unverified" data-obj="{_esc(obj.object_id)}" '
            f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
            f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;'
            f'border:10px solid rgba(32,36,42,.18);background:transparent;">'
            f'<div class="gauge-center" style="background:transparent;">'
            + (f'<div class="gauge-label">{label}</div>' if label else "")
            + f'</div></div>'
        )
    val = max(0.0, min(1.0, float(obj.value)))
    deg = val * 360
    return (
        f'<div class="kf-ui kf-ui-gauge" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;'
        f'background: conic-gradient(from -90deg, {color} 0deg {deg:.0f}deg, '
        f'rgba(32,36,42,.16) {deg:.0f}deg 360deg);">'
        f'<div class="gauge-center">'
        f'<div class="gauge-value">{int(val*100)}%</div>'
        + (f'<div class="gauge-label">{label}</div>' if label else "")
        + f'</div></div>'
    )


def _ui_atom(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    w, h = obj.width, obj.height
    size = min(w, h)
    orbit_size = size * 0.86
    nucleus = size * 0.16
    orbits = ""
    for angle in (0, 60, -60):
        orbits += (
            f'<div class="atom-orbit" style="'
            f'width:{orbit_size:.0f}px;height:{orbit_size*0.5:.0f}px;'
            f'transform: translate(-50%,-50%) rotate({angle}deg);'
            f'border-color: rgba(74,168,255,.55);"></div>'
        )
    return (
        f'<div class="kf-ui kf-ui-atom" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{w:.0f}px;height:{h:.0f}px;">'
        f'{orbits}'
        f'<div class="atom-nucleus" style="width:{nucleus:.0f}px;height:{nucleus:.0f}px;"></div>'
        + (f'<div class="kf-shape-label" style="font-size:22px;top:calc(100% + 6px);">{label}</div>'
           if label else "")
        + f'</div>'
    )


def _ui_molecule(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    w, h = obj.width, obj.height
    size = min(w, h)
    r = size * 0.18
    a1 = (size / 2, size / 2, "#ffdd55")
    a2 = (size * 0.2, size * 0.35, "#4aa8ff")
    a3 = (size * 0.8, size * 0.65, "#7ed957")
    atoms = ""
    for cx, cy, color in (a1, a2, a3):
        atoms += (
            f'<div class="mol-atom" style="'
            f'left:{cx - r:.0f}px;top:{cy - r:.0f}px;'
            f'width:{2*r:.0f}px;height:{2*r:.0f}px;'
            f'background:{color};"></div>'
        )
    def bond(x1, y1, x2, y2):
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy)
        ang = math.degrees(math.atan2(dy, dx))
        return (
            f'<div class="mol-bond" style="'
            f'left:{x1:.0f}px;top:{y1-3:.0f}px;width:{dist:.0f}px;'
            f'transform: rotate({ang:.1f}deg);"></div>'
        )
    bonds = bond(a1[0], a1[1], a2[0], a2[1]) + bond(a1[0], a1[1], a3[0], a3[1])
    return (
        f'<div class="kf-ui kf-ui-molecule" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{w:.0f}px;height:{h:.0f}px;">'
        f'{bonds}{atoms}'
        + (f'<div class="kf-shape-label" style="font-size:22px;top:calc(100% + 6px);">{label}</div>'
           if label else "")
        + f'</div>'
    )


def _ui_dna(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    w, h = obj.width, obj.height
    n = 24
    parts = []
    for i in range(n):
        t = i / max(1, n - 1)
        y = t * h
        amp = (w * 0.3) * math.sin(t * math.pi * 3)
        x1 = w / 2 + amp
        x2 = w / 2 - amp
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y:.1f}" '
            f'stroke="#8ba0ba" stroke-width="2" opacity="0.4" />'
        )
        parts.append(f'<circle cx="{x1:.1f}" cy="{y:.1f}" r="7" fill="#4aa8ff" />')
        parts.append(f'<circle cx="{x2:.1f}" cy="{y:.1f}" r="7" fill="#ffdd55" />')
    return (
        f'<div class="kf-ui" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{w:.0f}px;height:{h:.0f}px;">'
        f'<svg width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}">'
        + "".join(parts)
        + f'</svg>'
        + (f'<div class="kf-shape-label" style="font-size:22px;top:calc(100% + 6px);">{label}</div>'
           if label else "")
        + f'</div>'
    )


def _ui_wave(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    color = obj.color or "#4aa8ff"
    w, h = obj.width, obj.height
    pts = []
    N = 80
    for i in range(N + 1):
        t = i / N
        x = t * w
        y = h / 2 - math.sin(t * math.pi * 6) * (h * 0.35)
        pts.append(f"{x:.1f},{y:.1f}")
    poly = " ".join(pts)
    return (
        f'<div class="kf-ui kf-ui-wave" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{w:.0f}px;height:{h:.0f}px;">'
        f'<svg width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}">'
        f'<polyline points="{poly}" fill="none" stroke="{color}" '
        f'stroke-width="6" stroke-linecap="round" '
        f'style="filter: drop-shadow(0 0 10px {color});" /></svg>'
        + (f'<div class="kf-shape-label" style="font-size:22px;top:calc(100% + 6px);">{label}</div>'
           if label else "")
        + f'</div>'
    )


def _ui_timeline(obj: ShapeObject) -> str:
    items = obj.items or ["Старт", "Середина", "Финал"]
    n = max(1, len(items))
    w, h = obj.width, obj.height
    label = _esc(obj.label or "")
    points = ""
    for i, text in enumerate(items):
        px = (w - 40) * (i / max(1, n - 1)) + 20
        points += (
            f'<div class="tl-point" style="left:{px:.0f}px;"></div>'
            f'<div class="tl-label" style="left:{px:.0f}px;top:-46px;">{_esc(text)}</div>'
        )
    return (
        f'<div class="kf-ui kf-ui-timeline" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{w:.0f}px;height:{h:.0f}px;">'
        f'<div class="tl-line"></div>{points}'
        + (f'<div style="position:absolute;left:0;right:0;bottom:-24px;'
           f'text-align:center;font-size:20px;font-weight:700;color:#eef4ff;">'
           f'{label}</div>' if label else "")
        + f'</div>'
    )


def _ui_clock(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    w, h = obj.width, obj.height
    size = min(w, h)
    hh, mm = 12, 0
    if label and ":" in label:
        try:
            hh, mm = [int(x) for x in label.split(":")[:2]]
        except ValueError:
            pass
    hour_deg = ((hh % 12) + mm / 60.0) * 30.0
    min_deg = mm * 6.0
    hand_len = size * 0.28
    minute_len = size * 0.38
    return (
        f'<div class="kf-ui kf-ui-clock" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{size:.0f}px;height:{size:.0f}px;">'
        f'<div class="clock-hand" style="width:10px;height:{hand_len:.0f}px;'
        f'transform: translate(-50%, 0) rotate({hour_deg:.1f}deg);"></div>'
        f'<div class="clock-hand" style="width:7px;height:{minute_len:.0f}px;'
        f'transform: translate(-50%, 0) rotate({min_deg:.1f}deg);"></div>'
        f'<div class="clock-center"></div>'
        + (f'<div class="clock-label">{label}</div>' if label else "")
        + f'</div>'
    )


def _ui_calendar(obj: ShapeObject) -> str:
    label = _esc(obj.label or "Месяц")
    hl = int(obj.value) if obj.value is not None else 15
    day_cells = "".join(
        f'<div class="cal-day{" hl" if d == hl else ""}">{d}</div>'
        for d in range(1, 32)
    )
    return (
        f'<div class="kf-ui kf-ui-calendar" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="cal-head">{label}</div>'
        f'<div class="cal-grid">{day_cells}</div>'
        f'</div>'
    )


def _ui_map_pin(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    color = obj.color or "#ff5f56"
    return (
        f'<div class="kf-ui kf-ui-mappin" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="pin-body" style="background:{color};"></div>'
        f'<div class="pin-dot"></div>'
        + (f'<div class="pin-label">{label}</div>' if label else "")
        + f'</div>'
    )


def _ui_coin(obj: ShapeObject) -> str:
    label = _esc(obj.label or "$")
    return (
        f'<div class="kf-ui kf-ui-coin" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="coin-label" style="font-size:{int(min(obj.width,obj.height)*0.4)}px;">'
        f'{label}</div>'
        f'</div>'
    )


def _ui_flow_node(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    subtitle = _esc(obj.subtitle or "")
    color = obj.color or "#4aa8ff"
    return (
        f'<div class="kf-ui kf-ui-flow-node" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;'
        f'border-color:{color};">'
        f'<div class="flow-node-title">{label}</div>'
        + (f'<div class="flow-node-sub">{subtitle}</div>' if subtitle else "")
        + f'</div>'
    )


def _ui_infographic_ring(obj: ShapeObject) -> str:
    items = obj.items or []
    n = max(1, len(items))
    w, h = obj.width, obj.height
    cx, cy = w / 2, h / 2
    r = min(w, h) * 0.40
    sat_size = min(w, h) * 0.24
    center_size = min(w, h) * 0.32
    color = obj.color or "#4aa8ff"
    label = _esc(obj.label or "")
    parts = []
    parts.append(
        f'<div class="ring-center" '
        f'style="left:{cx - center_size/2:.0f}px;top:{cy - center_size/2:.0f}px;'
        f'width:{center_size:.0f}px;height:{center_size:.0f}px;'
        f'border-color:{color};">'
        f'<div class="ring-center-label">{label}</div>'
        f'</div>'
    )
    for i, it in enumerate(items):
        angle = 2 * math.pi * i / n - math.pi / 2
        sx = cx + r * math.cos(angle) - sat_size / 2
        sy = cy + r * math.sin(angle) - sat_size / 2
        if isinstance(it, dict):
            it_icon = _esc(it.get("icon", ""))
            it_label = _esc(it.get("label", ""))
        else:
            it_icon = _esc(str(it))
            it_label = ""
        icon_fs = int(sat_size * 0.5)
        parts.append(
            f'<div class="ring-sat" '
            f'style="left:{sx:.0f}px;top:{sy:.0f}px;'
            f'width:{sat_size:.0f}px;height:{sat_size:.0f}px;'
            f'background:{color};">'
            + (f'<div class="ring-sat-icon" style="font-size:{icon_fs}px;">{it_icon}</div>' if it_icon else "")
            + (f'<div class="ring-sat-label">{it_label}</div>' if it_label else "")
            + f'</div>'
        )
    return (
        f'<div class="kf-ui kf-ui-infographic-ring" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{w:.0f}px;height:{h:.0f}px;">'
        + "".join(parts)
        + f'</div>'
    )

def _ui_browser_window(obj: ShapeObject) -> str:
    label = _esc(obj.label or "Страница")
    subtitle = _esc(obj.subtitle or "")
    icon = _esc(obj.icon or "🌐")
    url = subtitle or "example.com"
    return (
        f'<div class="kf-ui kf-ui-browser" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="bw-chrome">'
        f'<div class="bw-dots">'
        f'<div class="bw-dot"></div>'
        f'<div class="bw-dot"></div>'
        f'<div class="bw-dot"></div>'
        f'</div>'
        f'<div class="bw-tab">{label}</div>'
        f'</div>'
        f'<div class="bw-addr">'
        f'<span class="bw-lock">🔒</span>'
        f'<div class="bw-url">{url}</div>'
        f'</div>'
        f'<div class="bw-content">'
        f'<div class="bw-page">'
        f'<div class="bw-page-icon">{icon}</div>'
        f'<div class="bw-page-title">{label}</div>'
        + (f'<div class="bw-page-url">{url}</div>' if subtitle else "")
        + f'</div>'
        f'</div>'
        f'</div>'
    )


def _ui_video_editor(obj: ShapeObject) -> str:
    project = _esc(obj.label or "Проект")
    preview_icon = _esc(obj.icon or "🎬")
    subtitle = _esc(obj.subtitle or "")
    items = obj.items or ["Клип 1", "Клип 2", "Клип 3"]
    clips_html = ""
    for i, it in enumerate(items[:6]):
        alt = " alt" if i % 2 else ""
        clips_html += f'<div class="ve-clip{alt}">{_esc(str(it))}</div>'
    return (
        f'<div class="kf-ui kf-ui-vedit" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="ve-topbar">'
        f'<div class="ve-tool">▶</div>'
        f'<div class="ve-tool">✂</div>'
        f'<div class="ve-tool">🎨</div>'
        f'<div class="ve-project">{project}</div>'
        f'</div>'
        f'<div class="ve-preview-wrap">'
        f'<div class="ve-preview">'
        f'<div class="ve-preview-icon">{preview_icon}</div>'
        + (f'<div class="ve-preview-badge">{subtitle}</div>' if subtitle else "")
        + f'</div>'
        f'</div>'
        f'<div class="ve-timeline">{clips_html}</div>'
        f'</div>'
    )


def _ui_desktop_screen(obj: ShapeObject) -> str:
    items = obj.items or ["📁", "📝", "🌐", "🎵", "⚙"]
    icons_html = ""
    for it in items[:10]:
        it_icon = _esc(str(it))
        icons_html += (
            f'<div class="dt-icon">'
            f'<div class="dt-icon-glyph">{it_icon}</div>'
            f'</div>'
        )
    search_ph = _esc(obj.label or "Поиск")
    return (
        f'<div class="kf-ui kf-ui-desktop" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="dt-icons">{icons_html}</div>'
        f'<div class="dt-taskbar">'
        f'<div class="dt-start">⊞</div>'
        f'<div class="dt-search">🔍 {search_ph}</div>'
        f'<div class="dt-clock">12:30</div>'
        f'</div>'
        f'</div>'
    )

def _ui_sound_bubble(obj: ShapeObject) -> str:
    text_raw = str(obj.label or "БАХ!")
    text = _esc(text_raw)
    color = obj.color or "#ffdd55"
    w = float(obj.width or 240)
    n = max(1, len(text_raw))
    fs = int(max(28, min(72, w / n * 0.9)))
    return (
        f'<div class="kf-ui kf-ui-sound" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;'
        f'background:{color};">'
        f'<div class="sound-text" style="font-size:{fs}px;">{text}</div>'
        f'</div>'
    )


def _ui_panel_frame(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    subtitle = _esc(obj.subtitle or "")
    return (
        f'<div class="kf-ui kf-ui-panel-frame" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        + (f'<div class="panel-frame-label">{label}</div>' if label else "")
        + (f'<div class="panel-frame-subtitle">{subtitle}</div>' if subtitle else "")
        + f'</div>'
    )


def _ui_character(obj: ShapeObject) -> str:
    emotion = (obj.emotion or "neutral").lower()
    if emotion not in ("neutral", "happy", "surprised", "worried",
                       "scared", "angry", "thinking"):
        emotion = "neutral"
    pose = (obj.pose or "stand").lower()
    if pose not in ("stand", "pointing", "hands_up", "crossed", "working"):
        pose = "stand"
    label = _esc(obj.label or "")
    head_color = obj.color or "#ffdd55"
    shirt_color = "#4aa8ff"
    outline = "#050a15"

    eye_l_x, eye_l_y = 40, 42
    eye_r_x, eye_r_y = 60, 42
    if emotion in ("surprised", "scared"):
        eye_r = 6
    elif emotion == "worried":
        eye_r = 3.5
    else:
        eye_r = 3
    eyes = (
        f'<circle cx="{eye_l_x}" cy="{eye_l_y}" r="{eye_r}" fill="{outline}"/>'
        f'<circle cx="{eye_r_x}" cy="{eye_r_y}" r="{eye_r}" fill="{outline}"/>'
    )

    if emotion == "happy":
        eyebrows = (
            f'<path d="M 33 32 Q 40 26 47 32" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
            f'<path d="M 53 32 Q 60 26 67 32" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
        )
        mouth = f'<path d="M 38 56 Q 50 68 62 56" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
    elif emotion == "surprised":
        eyebrows = (
            f'<path d="M 33 26 Q 40 20 47 26" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
            f'<path d="M 53 26 Q 60 20 67 26" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
        )
        mouth = f'<ellipse cx="50" cy="62" rx="7" ry="9" fill="{outline}"/>'
    elif emotion == "worried":
        eyebrows = (
            f'<path d="M 33 34 L 47 30" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
            f'<path d="M 53 30 L 67 34" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
        )
        mouth = f'<path d="M 42 60 Q 50 55 58 60" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
    elif emotion == "scared":
        eyebrows = (
            f'<path d="M 33 26 Q 40 22 47 28" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
            f'<path d="M 53 28 Q 60 22 67 26" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
        )
        mouth = (
            f'<ellipse cx="50" cy="64" rx="9" ry="10" fill="{outline}"/>'
            f'<path d="M 43 60 L 57 60" stroke="#eef4ff" stroke-width="2"/>'
        )
    elif emotion == "angry":
        eyebrows = (
            f'<path d="M 33 32 L 47 38" fill="none" stroke="{outline}" stroke-width="3.5" stroke-linecap="round"/>'
            f'<path d="M 67 32 L 53 38" fill="none" stroke="{outline}" stroke-width="3.5" stroke-linecap="round"/>'
        )
        mouth = f'<path d="M 42 62 Q 50 58 58 62" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
    elif emotion == "thinking":
        eyebrows = (
            f'<path d="M 33 33 L 47 33" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
            f'<path d="M 53 30 Q 60 26 67 34" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
        )
        mouth = f'<circle cx="50" cy="62" r="5" fill="none" stroke="{outline}" stroke-width="3"/>'
    else:  # neutral
        eyebrows = (
            f'<path d="M 34 33 L 46 33" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
            f'<path d="M 54 33 L 66 33" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'
        )
        mouth = f'<path d="M 42 58 L 58 58" fill="none" stroke="{outline}" stroke-width="3" stroke-linecap="round"/>'

    # pose → arms
    if pose == "pointing":
        arms = (
            f'<line x1="30" y1="95" x2="26" y2="122" stroke="{outline}" stroke-width="6" stroke-linecap="round"/>'
            f'<line x1="70" y1="95" x2="96" y2="88" stroke="{outline}" stroke-width="6" stroke-linecap="round"/>'
            f'<circle cx="98" cy="87" r="5" fill="{outline}"/>'
        )
    elif pose == "hands_up":
        arms = (
            f'<line x1="30" y1="95" x2="18" y2="58" stroke="{outline}" stroke-width="6" stroke-linecap="round"/>'
            f'<line x1="70" y1="95" x2="82" y2="58" stroke="{outline}" stroke-width="6" stroke-linecap="round"/>'
            f'<circle cx="16" cy="56" r="5" fill="{outline}"/>'
            f'<circle cx="84" cy="56" r="5" fill="{outline}"/>'
        )
    elif pose == "crossed":
        arms = (
            f'<line x1="30" y1="95" x2="70" y2="108" stroke="{outline}" stroke-width="6" stroke-linecap="round"/>'
            f'<line x1="70" y1="95" x2="30" y2="108" stroke="{outline}" stroke-width="6" stroke-linecap="round"/>'
        )
    elif pose == "working":
        arms = (
            f'<line x1="30" y1="95" x2="24" y2="118" stroke="{outline}" stroke-width="6" stroke-linecap="round"/>'
            f'<line x1="70" y1="95" x2="76" y2="118" stroke="{outline}" stroke-width="6" stroke-linecap="round"/>'
            f'<rect x="18" y="120" width="64" height="10" rx="2" fill="{outline}"/>'
        )
    else:  # stand
        arms = (
            f'<line x1="30" y1="95" x2="26" y2="122" stroke="{outline}" stroke-width="6" stroke-linecap="round"/>'
            f'<line x1="70" y1="95" x2="74" y2="122" stroke="{outline}" stroke-width="6" stroke-linecap="round"/>'
        )

    svg = (
        f'<svg viewBox="0 0 100 140" preserveAspectRatio="xMidYMid meet" xmlns="http://www.w3.org/2000/svg">'
        + arms
        + f'<rect x="30" y="86" width="40" height="52" rx="10" fill="{shirt_color}" stroke="{outline}" stroke-width="3"/>'
        + f'<rect x="45" y="72" width="10" height="12" fill="{head_color}" stroke="{outline}" stroke-width="2"/>'
        + f'<circle cx="50" cy="45" r="30" fill="{head_color}" stroke="{outline}" stroke-width="3"/>'
        + eyebrows + eyes + mouth
        + f'</svg>'
    )
    label_html = f'<div class="character-label">{label}</div>' if label else ""
    return (
        f'<div class="kf-ui kf-ui-character" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'{svg}{label_html}'
        f'</div>'
    )

def _ui_speech_balloon(obj: ShapeObject) -> str:
    text = _esc(obj.label or "…")
    w = float(obj.width or 400)
    n = max(1, len(str(obj.label or "")))
    fs = max(18, min(38, int(w / n * 0.55)))
    return (
        f'<div class="kf-ui kf-ui-speech-balloon" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        f'<div class="sb-text" style="font-size:{fs}px;">{text}</div>'
        f'</div>'
    )


def _ui_sfx_burst(obj: ShapeObject) -> str:
    text_raw = str(obj.label or "БАМ!")
    text = _esc(text_raw)
    color = obj.color or "#ffdd55"
    w = float(obj.width or 300)
    h = float(obj.height or 200)
    n_points = 16
    pts = []
    for i in range(n_points * 2):
        angle = (i / (n_points * 2)) * 2 * math.pi
        r = 48 if i % 2 == 0 else 26
        px = 50 + r * math.cos(angle)
        py = 50 + r * math.sin(angle)
        pts.append(f"{px:.1f},{py:.1f}")
    polygon = " ".join(pts)
    n = max(1, len(text_raw))
    fs = max(28, min(96, int(min(w, h) / n * 1.2)))
    return (
        f'<div class="kf-ui kf-ui-sfx-burst" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{w:.0f}px;height:{h:.0f}px;">'
        f'<svg viewBox="0 0 100 100" preserveAspectRatio="none">'
        f'<polygon points="{polygon}" fill="{color}" '
        f'stroke="#050a15" stroke-width="1.5" stroke-linejoin="round"/>'
        f'</svg>'
        f'<div class="sfx-text" style="font-size:{fs}px;">{text}</div>'
        f'</div>'
    )


def _ui_narration_box(obj: ShapeObject) -> str:
    label = _esc(obj.label or "")
    subtitle = _esc(obj.subtitle or "")
    return (
        f'<div class="kf-ui kf-ui-narration-box" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;">'
        + (f'<div class="nb-label">{label}</div>' if label else "")
        + (f'<div class="nb-subtitle">{subtitle}</div>' if subtitle else "")
        + f'</div>'
    )


def _ui_speed_lines(obj: ShapeObject) -> str:
    color = obj.color or "#050a15"
    direction = (obj.direction or "diagonal").lower()
    w = float(obj.width or 400)
    h = float(obj.height or 200)
    lines = []
    if direction == "horizontal":
        for i in range(10):
            y = (i + 0.5) * 100 / 10
            x_start = 10 + (i % 3) * 5
            x_end = 90 - (i % 2) * 8
            sw = 1.2 if i % 2 == 0 else 0.7
            lines.append(
                f'<line x1="{x_start}" y1="{y:.1f}" x2="{x_end}" y2="{y:.1f}" '
                f'stroke="{color}" stroke-width="{sw}" stroke-linecap="round"/>'
            )
    elif direction == "vertical":
        for i in range(10):
            x = (i + 0.5) * 100 / 10
            y_start = 10 + (i % 3) * 5
            y_end = 90 - (i % 2) * 8
            sw = 1.2 if i % 2 == 0 else 0.7
            lines.append(
                f'<line x1="{x:.1f}" y1="{y_start}" x2="{x:.1f}" y2="{y_end}" '
                f'stroke="{color}" stroke-width="{sw}" stroke-linecap="round"/>'
            )
    else:
        for i in range(10):
            offset = (i - 5) * 8
            lines.append(
                f'<line x1="{20 + offset}" y1="10" x2="{80 + offset}" y2="90" '
                f'stroke="{color}" stroke-width="1.0" stroke-linecap="round" '
                f'transform="rotate(-30 50 50)"/>'
            )
    inner = "".join(lines)
    return (
        f'<div class="kf-ui kf-ui-speed-lines" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{w:.0f}px;height:{h:.0f}px;">'
        f'<svg viewBox="0 0 100 100" preserveAspectRatio="none">{inner}</svg>'
        f'</div>'
    )


def _ui_halftone_bg(obj: ShapeObject) -> str:
    color = obj.color or "#329cff"
    density = float(obj.value) if obj.value is not None else 0.5
    density = max(0.2, min(1.0, density))
    size = int(24 - density * 14)
    dot = round(1.0 + density * 1.2, 1)
    return (
        f'<div class="kf-ui kf-ui-halftone-bg" data-obj="{_esc(obj.object_id)}" '
        f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
        f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;'
        f'color:{color};'
        f'background-size:{size}px {size}px;'
        f'background-image:radial-gradient(circle, {color} {dot}px, transparent {dot}px);">'
        f'</div>'
    )

_UI_RENDERERS = {
    "phone": _ui_phone,
    "laptop": _ui_laptop,
    "watch": _ui_watch,
    "card": _ui_card,
    "list_row": _ui_list_row,
    "toggle": _ui_toggle,
    "chat_bubble": _ui_chat_bubble,
    "search_bar": _ui_search_bar,
    "badge": _ui_badge,
    "progress": _ui_progress,
    "icon": _ui_icon,
    "icon_grid": _ui_icon_grid,
    "chart_bars": _ui_chart_bars,
    "chart_line": _ui_chart_line,
    "stat_card": _ui_stat_card,
    "gauge": _ui_gauge,
    "atom": _ui_atom,
    "wave": _ui_wave,
    "molecule": _ui_molecule,
    "dna": _ui_dna,
    "timeline": _ui_timeline,
    "clock": _ui_clock,
    "calendar": _ui_calendar,
    "map_pin": _ui_map_pin,
    "coin": _ui_coin,
    "flow_node": _ui_flow_node,
    "infographic_ring": _ui_infographic_ring,
    "browser_window": _ui_browser_window,
    "video_editor": _ui_video_editor,
    "desktop_screen": _ui_desktop_screen,
    "sound_bubble": _ui_sound_bubble,
    "panel_frame": _ui_panel_frame,
    "character": _ui_character,
    "speech_balloon": _ui_speech_balloon,
    "sfx_burst": _ui_sfx_burst,
    "narration_box": _ui_narration_box,
    "speed_lines": _ui_speed_lines,
    "halftone_bg": _ui_halftone_bg,
}


def _render_ui(obj: ShapeObject) -> str:
    kind = obj.ui_kind or "card"
    handler = _UI_RENDERERS.get(kind)
    if handler is None:
        log.warning("unknown ui_kind %r for %s — fallback to rect", kind, obj.object_id)
        return _shape_div(obj)
    return handler(obj)


# ============================================================
# Low-level primitives (rect/circle/ellipse/line/polyline/polygon/path)
# ============================================================

def _render_primitive(obj: PrimitiveObject) -> str:
    """Render low-level primitive.

    For rect/circle/ellipse — HTML <div> with inline style.
    For line/polyline/polygon/path — inline <svg> with viewBox 0 0 1920 1080.
    Points (for line/polyline/polygon) are ABSOLUTE frame coords.
    """
    pt = obj.primitive_type
    oid = _esc(obj.object_id)
    op = obj.opacity

    # --- HTML div for rect/circle/ellipse ---
    if pt in ("rect", "circle", "ellipse"):
        fill = obj.fill or "transparent"
        stroke = obj.stroke
        sw = obj.stroke_width or 0
        if pt == "circle":
            d = obj.width or obj.height or 100
            w, h = d, d
            radius = "50%"
        elif pt == "ellipse":
            w, h = obj.width, obj.height
            radius = "50%"
        else:  # rect
            w, h = obj.width, obj.height
            radius = f"{obj.rx:.0f}px" if obj.rx else "0"
        style = (
            f"left:{obj.x:.0f}px;top:{obj.y:.0f}px;"
            f"width:{w:.0f}px;height:{h:.0f}px;"
            f"background:{fill};border-radius:{radius};opacity:{op};"
        )
        if stroke:
            style += f"border:{sw:.0f}px solid {stroke};box-sizing:border-box;"
        return f'<div class="kf-prim" data-obj="{oid}" style="{style}"></div>'

    # --- SVG for line/polyline/polygon/path ---
    stroke_val = obj.stroke or TOKENS["accent"]
    sw = obj.stroke_width or 3
    fill_val = obj.fill or "none"

    if pt == "line" and obj.points and len(obj.points) >= 2:
        try:
            x1, y1 = float(obj.points[0][0]), float(obj.points[0][1])
            x2, y2 = float(obj.points[1][0]), float(obj.points[1][1])
            inner = (
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="{stroke_val}" stroke-width="{sw:.1f}" stroke-linecap="round"/>'
            )
        except (TypeError, ValueError, IndexError):
            inner = ""
    elif pt == "polyline" and obj.points:
        try:
            pts = " ".join(
                f"{float(p[0]):.1f},{float(p[1]):.1f}"
                for p in obj.points if p and len(p) >= 2
            )
            inner = (
                f'<polyline points="{pts}" fill="none" stroke="{stroke_val}" '
                f'stroke-width="{sw:.1f}" stroke-linecap="round" stroke-linejoin="round"/>'
            )
        except (TypeError, ValueError, IndexError):
            inner = ""
    elif pt == "polygon" and obj.points:
        try:
            pts = " ".join(
                f"{float(p[0]):.1f},{float(p[1]):.1f}"
                for p in obj.points if p and len(p) >= 2
            )
            inner = (
                f'<polygon points="{pts}" fill="{fill_val}" stroke="{stroke_val}" '
                f'stroke-width="{sw:.1f}" stroke-linejoin="round"/>'
            )
        except (TypeError, ValueError, IndexError):
            inner = ""
    elif pt == "path" and obj.d:
        inner = (
            f'<path d="{_esc(obj.d)}" fill="{fill_val}" stroke="{stroke_val}" '
            f'stroke-width="{sw:.1f}" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    else:
        # fallback — пустой прямоугольник (чтобы не падать)
        return (
            f'<div class="kf-prim" data-obj="{oid}" '
            f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
            f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;opacity:{op};"></div>'
        )

    if not inner:
        return (
            f'<div class="kf-prim" data-obj="{oid}" '
            f'style="left:{obj.x:.0f}px;top:{obj.y:.0f}px;'
            f'width:{obj.width:.0f}px;height:{obj.height:.0f}px;opacity:{op};"></div>'
        )

    return (
        f'<svg class="kf-prim-svg" data-obj="{oid}" '
        f'viewBox="0 0 {FRAME_W} {FRAME_H}" preserveAspectRatio="none" '
        f'style="opacity:{op};">{inner}</svg>'
    )


def _hex_relative_luminance(value: str) -> float | None:
    """WCAG relative luminance for a CSS #RRGGBB color."""
    import re as _re
    if not isinstance(value, str) or not _re.fullmatch(r"#[0-9A-Fa-f]{6}", value.strip()):
        return None
    channels = [int(value[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    linear = [
        channel / 12.92 if channel <= 0.04045
        else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(foreground: str, background: str) -> float:
    fg = _hex_relative_luminance(foreground)
    bg = _hex_relative_luminance(background)
    if fg is None or bg is None:
        return 0.0
    lighter, darker = max(fg, bg), min(fg, bg)
    return (lighter + 0.05) / (darker + 0.05)


def _sketch_theme_text_color(color: str | None, palette: dict, font_size: int) -> str:
    """Ensure every explicit text color remains readable on the paper canvas.

    Old Scene Director plans often carry dark-theme near-white text (#eef4ff).
    Inline styles outrank the theme CSS, so the renderer must normalize these
    colors before emitting HTML. Accent colors are preserved only when their
    contrast is sufficient for the actual text size.
    """
    ink = palette.get("ink", "#20242a")
    paper = palette.get("paper", "#f6f2e9")
    requested = str(color or ink).strip()
    minimum = 3.0 if int(font_size or 48) >= 24 else 4.5
    if _contrast_ratio(requested, paper) < minimum:
        return ink
    return requested


def _text_div(obj, palette=None, sketch_theme=False, is_narration_caption=None):
    text = str(obj.content.text or "")
    size = int(obj.font_size or 48)
    role = obj.role
    # P1f: kinetic default — крупный, жёлтый
    if role == "kinetic" and size <= 60:
        size = 96
    # авто-уменьшение для длинных caption/badge — иначе вылезает за границы карточки
    if role in ("caption", "badge", None):
        n = len(text)
        if n > 140:
            size = min(size, 28)
        elif n > 100:
            size = min(size, 34)
        elif n > 70:
            size = min(size, 40)
    palette = palette or {}
    if sketch_theme:
        color = obj.color or palette.get("ink", "#20242a")
        if role == "kinetic" and not obj.color:
            color = palette.get("yellow", "#e9b949")
        color = _sketch_theme_text_color(color, palette, size)
    else:
        color = obj.color or TOKENS["text"]
        if role == "kinetic" and not obj.color:
            color = "#ffdd55"
        # On the legacy dark theme, force dark text to a light contrast color.
        if _is_dark_color(color):
            color = "#eef4ff"
    if role in ("headline", "title"):
        cls = "kf-text headline"
    elif role == "kinetic":
        cls = "kf-text kinetic"
    elif role == "label":
        cls = "kf-text label-pill"
    elif role == "badge":
        cls = "kf-text badge-pill"
    elif role == "caption" and is_narration_caption is False:
        cls = "kf-text secondary-caption"
    else:
        cls = "kf-text caption-card"
    fit_roles = {"headline", "title", "kinetic", "label", "badge"}
    fit_attr = ' data-kf-fit="width"' if role in fit_roles or cls == "kf-text secondary-caption" else ""
    style = (f"left:{obj.x:.0f}px;top:{obj.y:.0f}px;width:{obj.width:.0f}px;"
             f"font-size:{size}px;color:{color};")

    # Only the main narration caption is split into words for speech-paced reveal.
    if cls == "kf-text caption-card":
        words = [w for w in text.split() if w]
        if len(words) > 1:
            spans = " ".join(
                f'<span class="kf-word" data-word-index="{i}">{_esc(w)}</span>'
                for i, w in enumerate(words)
            )
            inner = f'<span class="kf-caption-inner">{spans}</span>'
            return (
                f'<div class="{cls}" data-obj="{_esc(obj.object_id)}"{fit_attr} '
                f'style="{style}">{inner}</div>'
            )
    return f'<div class="{cls}" data-obj="{_esc(obj.object_id)}"{fit_attr} style="{style}">{_esc(text)}</div>'


def _build_connectors(shot: Shot, shot_idx: int):
    obj_by_id = {o.object_id: o for o in shot.composition.objects}
    defs = []
    groups = []

    # bboxes всех НЕ-connector объектов (для проверки пересечения подписи)
    other_bboxes: list[tuple[float, float, float, float]] = []
    for o in shot.composition.objects:
        if _is_connector(o):
            continue
        try:
            bx1 = float(o.x)
            by1 = float(o.y)
            bx2 = bx1 + float(o.width)
            by2 = by1 + float(o.height)
            other_bboxes.append((bx1, by1, bx2, by2))
        except (TypeError, ValueError):
            continue

    def _overlap(a, b) -> bool:
        return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])

    def _label_bbox(mx, my, text_w, text_h):
        return (mx - text_w / 2, my - text_h, mx + text_w / 2, my)

    def _place_label(mx, my, text_w, text_h, x1, y1, x2, y2):
        """Сдвинуть подпись перпендикулярно линии, пока не выйдет из чужих bbox."""
        dx, dy = x2 - x1, y2 - y1
        dist = (dx * dx + dy * dy) ** 0.5 or 1.0
        px, py = -dy / dist, dx / dist
        base_x, base_y = mx, my
        candidates = [(0, 0), (1, 1), (-1, -1), (2, 2), (-2, -2), (3, 3), (-3, -3)]
        step = 100
        for k, sign in candidates:
            cx = base_x + sign * step * px
            cy = base_y + sign * step * py
            lb = _label_bbox(cx, cy, text_w, text_h)
            if not any(_overlap(lb, b) for b in other_bboxes):
                return cx, cy
        return base_x, base_y

    for ci, obj in enumerate(o for o in shot.composition.objects if _is_connector(o)):
        start = obj_by_id.get(obj.start_object_id or "")
        end = obj_by_id.get(obj.end_object_id or "")
        if not start or not end:
            log.warning("connector %s: missing endpoint", obj.object_id)
            continue

        cx1, cy1 = _obj_center(start)
        cx2, cy2 = _obj_center(end)

        def _bbox_exit(o, tx, ty):
            cx, cy = _obj_center(o)
            dx, dy = tx - cx, ty - cy
            if dx == 0 and dy == 0:
                return cx, cy
            hw, hh = o.width / 2.0, o.height / 2.0
            t_x = hw / abs(dx) if dx != 0 else float("inf")
            t_y = hh / abs(dy) if dy != 0 else float("inf")
            t = min(t_x, t_y)
            return cx + t * dx, cy + t * dy

        x1, y1 = _bbox_exit(start, cx2, cy2)
        x2, y2 = _bbox_exit(end, cx1, cy1)
        dx, dy = x2 - x1, y2 - y1
        dist = (dx * dx + dy * dy) ** 0.5
        if dist < 40:
            log.warning("connector %s too short", obj.object_id)
            continue
        length = int(dist) + 30
        color = obj.color or TOKENS["accent"]
        marker_id = f"arr_{shot_idx}_{ci}"
        marker_attr = ""
        if obj.shape_type in ("arrow", "connector"):
            defs.append(
                f'<marker id="{marker_id}" viewBox="0 0 10 10" refX="9" refY="5" '
                f'markerWidth="10" markerHeight="10" orient="auto-start-reverse">'
                f'<path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>'
            )
            marker_attr = f' marker-end="url(#{marker_id})"'
        line = (
            f'<line class="kf-conn" x1="{x1:.0f}" y1="{y1:.0f}" '
            f'x2="{x2:.0f}" y2="{y2:.0f}" stroke="{color}" stroke-width="3" '
            f'stroke-dasharray="{length}" stroke-dashoffset="{length}"{marker_attr} '
            f'style="filter: drop-shadow(0 0 10px {color});" />'
        )
        label_el = ""
        if obj.label:
            text_w = max(70, int(len(obj.label) * 13))
            text_h = 28
            mx = (x1 + x2) / 2.0
            my = (y1 + y2) / 2.0 - 18
            mx, my = _place_label(mx, my, text_w, text_h, x1, y1, x2, y2)
            bg_x = mx - text_w / 2
            bg_y = my - text_h + 4
            label_el = (
                f'<rect x="{bg_x:.0f}" y="{bg_y:.0f}" '
                f'width="{text_w}" height="{text_h}" rx="8" '
                f'fill="rgba(5,10,26,0.88)" />'
                f'<text x="{mx:.0f}" y="{my:.0f}" fill="{color}">{_esc(obj.label)}</text>'
            )
        groups.append(f'<g class="kf-conn-group" data-obj="{_esc(obj.object_id)}">{line}{label_el}</g>')
    return defs, groups


def _action_to_gsap(ev, selector, offset_s, is_svg_prim: bool = False):
    act = ev.action
    t0 = offset_s + ev.start_ms / 1000.0
    dur = max(0.05, ev.duration_ms / 1000.0)
    params = ev.params or {}
    if act == "show":
        if is_svg_prim:
            return (f'gsap.set("{selector}", {{opacity:0}});'
                    f'tl.to("{selector}", {{opacity:1, duration:{dur:.3f}}}, {t0:.3f});')
        return (f'gsap.fromTo("{selector}", {{opacity:0, y:24}}, '
                f'{{opacity:1, y:0, duration:{dur:.3f}, ease:"power2.out"}}, {t0:.3f});')
    if act == "fade":
        return (f'gsap.set("{selector}", {{opacity:0}});'
                f'tl.to("{selector}", {{opacity:1, duration:{dur:.3f}}}, {t0:.3f});')
    if act == "hide":
        return f'tl.to("{selector}", {{opacity:0, duration:{dur:.3f}}}, {t0:.3f});'
    if act == "move":
        if "from" in params and "to" in params:
            fx, fy = params["from"][:2]
            tx, ty = params["to"][:2]
            dx = (tx - fx) * FRAME_W
            dy = (ty - fy) * FRAME_H
            # КРИТИЧНО: значения px — в кавычках! Иначе {x:58px} — JS SyntaxError,
            # весь <script> не парсится, window.__timelines не создаётся, scene
            # полностью статична и caption невидим.
            return (f'tl.fromTo("{selector}", {{x:"{dx:.0f}px", y:"{dy:.0f}px"}}, '
                    f'{{x:0, y:0, duration:{dur:.3f}}}, {t0:.3f});')
        if is_svg_prim:
            return (f'gsap.set("{selector}", {{opacity:0}});'
                    f'tl.to("{selector}", {{opacity:1, duration:{dur:.3f}}}, {t0:.3f});')
        return (f'gsap.fromTo("{selector}", {{opacity:0, y:24}}, '
                f'{{opacity:1, y:0, duration:{dur:.3f}}}, {t0:.3f});')
    if act == "scale":
        sf = params.get("from", 0.85); st = params.get("to", 1.0)
        return (f'gsap.set("{selector}", {{scale:{sf}}});'
                f'tl.to("{selector}", {{scale:{st}, duration:{dur:.3f}}}, {t0:.3f});')
    if act == "rotate":
        rf = params.get("from", -8); rt = params.get("to", 0)
        return (f'tl.fromTo("{selector}", {{rotate:{rf}}}, '
                f'{{rotate:{rt}, duration:{dur:.3f}}}, {t0:.3f});')
    return ""


def _connector_draw_gsap(ev, shot_dom_id, offset_s):
    t0 = offset_s + ev.start_ms / 1000.0
    dur = max(0.05, ev.duration_ms / 1000.0)
    line_sel = f"#{shot_dom_id} [data-obj='{ev.target_object_id}'] line"
    text_sel = f"#{shot_dom_id} [data-obj='{ev.target_object_id}'] text"
    rect_sel = f"#{shot_dom_id} [data-obj='{ev.target_object_id}'] rect"
    if ev.action in ("show", "fade"):
        return (
            f'tl.to("{line_sel}", {{strokeDashoffset:0, duration:{dur:.3f}, ease:"power2.inOut"}}, {t0:.3f});'
            f'gsap.set("{text_sel}", {{opacity:0}});'
            f'gsap.set("{rect_sel}", {{opacity:0}});'
            f'tl.to("{text_sel}", {{opacity:1, duration:{dur * 0.5:.3f}}}, {t0 + dur * 0.5:.3f});'
            f'tl.to("{rect_sel}", {{opacity:1, duration:{dur * 0.5:.3f}}}, {t0 + dur * 0.5:.3f});'
        )
    if ev.action == "hide":
        return f'tl.to("#{shot_dom_id} [data-obj=\'{ev.target_object_id}\']", {{opacity:0, duration:{dur:.3f}}}, {t0:.3f});'
    return ""


def _is_svg_primitive(obj) -> bool:
    return (
        isinstance(obj, PrimitiveObject)
        and obj.primitive_type in ("line", "polyline", "polygon", "path")
    )

def _inject_layers(html: str, plan) -> str:
    """Insert generated raster layers inside #root at explicit z-index levels."""
    import base64
    from pathlib import Path
    from ..config import get_settings

    s = get_settings()
    scene_id = plan.scene_id
    peeps = getattr(plan, "peeps", None) or []
    root = Path(s.root).resolve()
    assets = root / "assets"
    tags = []

    def data_uri(p: Path) -> str:
        ext = p.suffix.lower().lstrip(".") or "png"
        mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                "svg": "image/svg+xml"}.get(ext, "image/png")
        return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"

    # KADR_UNDRAW is intentionally ignored by this production renderer.
    # Legacy .env values must not break scenes that do not request unDraw.

    if s.kadr_sketch == 1 and getattr(plan, "render_sketch", None) is not False:
        p = assets / "sketch" / f"{scene_id}.png"
        if p.is_file() and p.stat().st_size > 0:
            is_sketch_theme = (
                getattr(getattr(plan, "style_bible", None), "style_profile", "")
                == "sketch_infographic"
            )
            if is_sketch_theme:
                zones = (getattr(plan, "layout_contract", None) or {}).get("zones") or {}
                zone = zones.get("sketch") or zones.get("main_visual")
                if not isinstance(zone, dict):
                    raise RuntimeError(f"Sketch zone missing for scene {scene_id}")
                left, top = int(zone["x"]), int(zone["y"])
                width, height = int(zone["width"]), int(zone["height"])
                tags.append(
                    f'<div class="kf-sketch-zone" aria-hidden="true" '
                    f'style="position:absolute;left:{left}px;top:{top}px;'
                    f'width:{width}px;height:{height}px;z-index:2;'
                    f'display:flex;align-items:center;justify-content:center;'
                    f'pointer-events:none;overflow:hidden;">'
                    f'<img src="{data_uri(p)}" style="width:100%;height:100%;'
                    f'object-fit:contain;display:block;"></div>'
                )
            else:
                tags.append(
                    f'<img aria-hidden="true" src="{data_uri(p)}" '
                    f'style="position:absolute;inset:0;width:100%;height:100%;'
                    f'object-fit:contain;z-index:2;pointer-events:none;">'
                )

    if s.kadr_peeps == 1:
        for peep in peeps:
            if peep.get("_skip"):
                continue
            peep_id = str(peep.get("id") or "")
            if not peep_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for ch in peep_id):
                raise ValueError(f"Unsafe Open Peeps id in scene {scene_id}: {peep_id!r}")
            p = assets / "peeps" / f"{peep_id}_{scene_id}.png"
            if p.is_file() and p.stat().st_size > 0:
                x = max(0.0, min(1.0, float(peep.get("x", 0.5)))) * 100
                y = max(0.0, min(1.0, float(peep.get("y", 0.5)))) * 100
                tags.append(
                    f'<img aria-hidden="true" src="{data_uri(p)}" '
                    f'style="position:absolute;left:{x:.2f}%;top:{y:.2f}%;width:14%;'
                    f'height:auto;transform:translate(-50%,-50%);'
                    f'z-index:3;pointer-events:none;">'
                )

    if tags:
        marker = '<div class="grid-bg"></div>'
        if marker not in html:
            raise RuntimeError("HyperFrames root marker missing; hybrid layers were not injected")
        html = html.replace(marker, marker + "\n  " + "\n  ".join(tags), 1)
    return html

def _plan_palette(plan):
    """Return a validated, CSS-safe palette from the plan's StyleBible."""
    import re as _re
    style = getattr(plan, "style_bible", None)
    raw = getattr(style, "palette", None) or {}
    defaults = {"ink": "#20242a", "paper": "#f6f2e9", "blue": "#3677a8",
                "yellow": "#e9b949", "red": "#c6534a"}
    safe = dict(defaults)
    for key in defaults:
        value = raw.get(key) if isinstance(raw, dict) else None
        if isinstance(value, str) and _re.fullmatch(r"#[0-9A-Fa-f]{6}", value.strip()):
            safe[key] = value.strip()
    return safe


def build_composition_html(plan: SceneCompositionPlan, fps: int = 25) -> str:
    total_ms = sum(s.duration_ms for s in plan.shots)
    total_s = total_ms / 1000.0
    comp_id = _esc(plan.scene_id)
    palette = _plan_palette(plan)
    style_profile = getattr(getattr(plan, "style_bible", None), "style_profile", "")
    sketch_theme = style_profile == "sketch_infographic"
    theme_class = "sketch-infographic" if sketch_theme else ""
    theme_style = (
        f"--ink:{palette['ink']};--paper:{palette['paper']};--blue:{palette['blue']};"
        f"--yellow:{palette['yellow']};--red:{palette['red']};"
    ) if sketch_theme else ""
    theme_css = _SKETCH_THEME_CSS if sketch_theme else ""
    auto_headline_color = palette["ink"] if sketch_theme else "#eef4ff"
    all_shots_html = []
    all_gsap = []
    cursor_s = 0.0

    for shot_idx, shot in enumerate(plan.shots):
        shot_dur_s = shot.duration_ms / 1000.0
        shot_dom_id = f"shot-{shot_idx}"
        obj_by_id = {o.object_id: o for o in shot.composition.objects}
        bg_parts, fg_shapes, fg_texts = [], [], []

        has_headline = any(isinstance(o, TextObject) and o.role in ("headline", "title")
                           for o in shot.composition.objects)
        if not has_headline and plan.title:
            fg_texts.append(
                f'<div class="kf-text headline" data-obj="auto_headline" '
                f'style="left:100px;top:60px;width:1720px;font-size:72px;color:{auto_headline_color};">'
                f'{_esc(plan.title)}</div>')

        for obj in shot.composition.objects:
            if _is_connector(obj):
                continue
            if _is_bg_rect(obj):
                if isinstance(obj, ShapeObject) and obj.shape_type == "ui":
                    bg_parts.append(_render_ui(obj))
                else:
                    bg_parts.append(_shape_div(obj, "kf-bg", palette["blue"] if sketch_theme else None))
                continue
            if isinstance(obj, TextObject):
                narration_text = str(shot.narration_text or "").strip()
                text_value = str(obj.content.text or "").strip()
                is_main_caption = (
                    obj.role == "caption"
                    and (obj.object_id == "caption" or (narration_text and text_value == narration_text))
                )
                fg_texts.append(_text_div(
                    obj, palette=palette, sketch_theme=sketch_theme,
                    is_narration_caption=is_main_caption if obj.role == "caption" else None,
                ))
            elif isinstance(obj, PrimitiveObject):
                fg_shapes.append(_render_primitive(obj))
            elif isinstance(obj, ShapeObject):
                if obj.shape_type == "ui":
                    fg_shapes.append(_render_ui(obj))
                else:
                    fg_shapes.append(_shape_div(obj, default_color=palette["blue"] if sketch_theme else None))

        defs, conn_groups = _build_connectors(shot, shot_idx)
        defs_html = f"<defs>{''.join(defs)}</defs>" if defs else ""
        shot_html = (
            f'<div class="shot clip" id="{shot_dom_id}" data-shot-id="{_esc(shot.shot_id)}" '
            f'data-start="{cursor_s:.3f}" data-duration="{shot_dur_s:.3f}">'
            f'<div class="bg-layer">{"".join(bg_parts)}</div>'
            f'<svg class="connections" viewBox="0 0 {FRAME_W} {FRAME_H}" preserveAspectRatio="none">'
            f'{defs_html}{"".join(conn_groups)}</svg>'
            f'<div class="fg-layer">{"".join(fg_shapes)}{"".join(fg_texts)}</div>'
            f'</div>')
        all_shots_html.append(shot_html)

        event_targets = set()
        for ev in shot.events:
            target = obj_by_id.get(ev.target_object_id)
            if target is None:
                continue
            narration_text = str(shot.narration_text or "").strip()
            target_text = str(target.content.text or "").strip() if isinstance(target, TextObject) else ""
            is_narration_caption = (
                isinstance(target, TextObject)
                and target.role == "caption"
                and len(target_text.split()) > 1
                and (target.object_id == "caption" or (narration_text and target_text == narration_text))
            )
            if is_narration_caption and ev.action in ("show", "fade"):
                # The narration caption is revealed word-by-word below. Other
                # panel captions must keep their own event timing.
                event_targets.add(ev.target_object_id)
                continue
            if _is_connector(target):
                code = _connector_draw_gsap(ev, shot_dom_id, cursor_s)
            else:
                sel = f"#{shot_dom_id} [data-obj='{ev.target_object_id}']"
                code = _action_to_gsap(ev, sel, cursor_s, is_svg_prim=_is_svg_primitive(target))
            if code:
                all_gsap.append(code)
            event_targets.add(ev.target_object_id)

        auto_idx = 0
        candidate_ids = []
        if not has_headline and plan.title:
            candidate_ids.append("auto_headline")
        for obj in shot.composition.objects:
            if _is_bg_rect(obj):
                continue
            candidate_ids.append(obj.object_id)
        for oid in candidate_ids:
            if oid in event_targets:
                continue
            target = obj_by_id.get(oid)
            t = cursor_s + 0.10 + auto_idx * 0.22
            if target is not None and _is_connector(target):
                line_sel = f"#{shot_dom_id} [data-obj='{oid}'] line"
                text_sel = f"#{shot_dom_id} [data-obj='{oid}'] text"
                all_gsap.append(f'tl.to("{line_sel}", {{strokeDashoffset:0, duration:0.5, ease:"power2.inOut"}}, {t:.3f});')
                all_gsap.append(f'gsap.set("{text_sel}", {{opacity:0}});')
                all_gsap.append(f'tl.to("{text_sel}", {{opacity:1, duration:0.25}}, {t + 0.25:.3f});')
            elif target is not None and _is_svg_primitive(target):
                sel = f"#{shot_dom_id} [data-obj='{oid}']"
                all_gsap.append(f'gsap.set("{sel}", {{opacity:0}});')
                all_gsap.append(f'tl.to("{sel}", {{opacity:1, duration:0.45, ease:"power2.out"}}, {t:.3f});')
            else:
                sel = f"#{shot_dom_id} [data-obj='{oid}']"
                all_gsap.append(f'gsap.fromTo("{sel}", {{opacity:0, y:24}}, '
                                f'{{opacity:1, y:0, duration:0.45, ease:"power2.out"}}, {t:.3f});')
            auto_idx += 1

        # Reveal every multi-word caption. Only the narration caption uses a
        # speech-paced word timeline. Panel notes/labels reveal as a whole at
        # their own show/fade event; otherwise they stay transparent forever.
        caption_objects = [
            obj for obj in shot.composition.objects
            if isinstance(obj, TextObject) and obj.role == "caption"
        ]
        narration_text = str(shot.narration_text or "").strip()
        for caption_obj in caption_objects:
            text_value = str(caption_obj.content.text or "").strip()
            is_narration_caption = (
                caption_obj.object_id == "caption"
                or (narration_text and text_value == narration_text)
            )
            if not is_narration_caption:
                # Secondary captions are plain text labels and reveal as a
                # single object through their own show/fade event.
                continue
            words = [word for word in text_value.split() if word]
            if len(words) <= 1:
                continue

            selector = f"#{shot_dom_id} [data-obj='{caption_obj.object_id}'] .kf-word"
            cap_event = next((
                ev for ev in shot.events
                if ev.target_object_id == caption_obj.object_id
                and ev.action in ("show", "fade")
            ), None)
            if cap_event is None:
                # No explicit event: ordinary auto-show handles the parent.
                all_gsap.append(f'gsap.set("{selector}", {{opacity:1}});')
                continue

            # WAV starts at 0; Pipeline pads only at the end. Use the actual
            # audio window, not the LLM's approximate speech-anchor timestamp.
            start_ms = 100
            end_ms = max(start_ms + 100, shot.duration_ms - 300)
            weights = [len(word) for word in words]
            total = sum(weights) or 1
            cumulative = 0
            for word_index, word in enumerate(words):
                word_start_ms = start_ms + (cumulative / total) * (end_ms - start_ms)
                cumulative += weights[word_index]
                t_word = cursor_s + word_start_ms / 1000.0
                word_selector = (
                    f"#{shot_dom_id} [data-obj='{caption_obj.object_id}'] "
                    f"[data-word-index='{word_index}']"
                )
                all_gsap.append(
                    f'tl.to("{word_selector}", {{opacity:1, duration:0.2, '
                    f'ease:"power1.out"}}, {t_word:.3f});'
                )

        cursor_s += shot_dur_s

    gsap_block = "\n  ".join(all_gsap)
    fade_out_start = max(0.0, total_s - 0.15)
    html = f"""<!doctype html>
<html><head><meta charset="utf-8">
<script src="gsap.min.js"></script>
<style>{CSS}{theme_css}</style></head>
<body>
<div id="root" class="{theme_class}" style="{theme_style}" data-composition-id="{comp_id}" data-width="{FRAME_W}" data-height="{FRAME_H}"
     data-duration="{total_s:.3f}" data-fps="{fps}">
  <div class="grid-bg"></div>
  {"".join(all_shots_html)}
  <div class="vignette"></div>
  <div class="scene-fade"></div>
</div>
<script>
(function() {{
  const compId = "{comp_id}";
  const totalDuration = {total_s:.3f};
  window.__timelines = window.__timelines || {{}};
  // Final browser-metric guard: actual glyph widths can differ from the
  // deterministic Python estimate. Fit one-line objects before GSAP starts.
  function kfFitTextToWidth() {{
    document.querySelectorAll('[data-kf-fit="width"]').forEach((el) => {{
      const base = parseFloat(getComputedStyle(el).fontSize) || 48;
      const min = Math.max(14, Math.floor(base * 0.62));
      const target = Math.max(1, el.clientWidth - 18);
      let low = min, high = Math.floor(base), best = min;
      while (low <= high) {{
        const mid = Math.floor((low + high) / 2);
        el.style.fontSize = mid + 'px';
        if (el.scrollWidth <= target) {{ best = mid; low = mid + 1; }}
        else {{ high = mid - 1; }}
      }}
      el.style.fontSize = best + 'px';
      if (el.scrollWidth > target) el.dataset.kfFitOverflow = 'true';
    }});
  }}
  kfFitTextToWidth();
  if (document.fonts && document.fonts.ready) {{
    document.fonts.ready.then(kfFitTextToWidth);
  }}
  if (typeof gsap === 'undefined') {{ console.error('[kadrfarm] GSAP missing'); throw new Error('GSAP missing'); }}
  const tl = gsap.timeline({{ paused: true }});
  tl.fromTo(".scene-fade", {{opacity: 1}}, {{opacity: 0, duration: 0.15, ease: "power1.out"}}, 0);
  {gsap_block}
  tl.to(".scene-fade", {{opacity: 1, duration: 0.15, ease: "power1.in"}}, {fade_out_start:.3f});
  tl.to({{}}, {{duration: totalDuration}}, 0);
  window.__timelines[compId] = tl;
}})();
</script>
</body></html>"""
    return _inject_layers(html, plan)


def _ensure_gsap_file(assets_dir: Path) -> Path:
    assets_dir.mkdir(parents=True, exist_ok=True)
    target = assets_dir / "gsap.min.js"
    if target.is_file() and target.stat().st_size > GSAP_MIN_SIZE:
        return target
    log.info("downloading GSAP: %s -> %s", GSAP_URL, target)
    with urllib.request.urlopen(GSAP_URL, timeout=30) as resp:
        data = resp.read()
    if len(data) < GSAP_MIN_SIZE:
        raise RuntimeError(f"GSAP download too small: {len(data)} bytes")
    target.write_bytes(data)
    return target


class HyperFramesRenderer:
    def __init__(self, settings: Settings):
        self.s = settings

    def _resolve_command(self) -> list[str]:
        parts = self.s.hyperframes_cmd.split()
        exe = shutil.which(parts[0])
        if not exe:
            raise RuntimeError(f"Executable not found in PATH: {parts[0]!r}. Install Node.js or set hyperframes_cmd in .env.")
        return [exe, *parts[1:]]

    def render_scene(self, plan: SceneCompositionPlan, work_dir: Path) -> Path:
        work_dir.mkdir(parents=True, exist_ok=True)
        html = build_composition_html(plan, fps=self.s.video_fps)
        html_hash = hashlib.sha256(html.encode("utf-8")).hexdigest()
        hf_project = work_dir / "hf_project"
        hf_project.mkdir(parents=True, exist_ok=True)
        gsap_file = _ensure_gsap_file(self.s.root / "assets")
        shutil.copy2(gsap_file, hf_project / "gsap.min.js")
        (hf_project / "index.html").write_text(html, encoding="utf-8")
        out_path = (work_dir / f"{plan.scene_id}.mp4").resolve()
        hash_path = work_dir / f".{plan.scene_id}.html_hash"
        if out_path.exists() and hash_path.exists():
            if hash_path.read_text(encoding="utf-8").strip() == html_hash:
                log.info("hyperframes: cache hit for %s", plan.scene_id)
                return out_path
        os.environ.setdefault("PRODUCER_FORCE_SCREENSHOT", "true")
        cmd = [*self._resolve_command(), "render", str(hf_project), "-o", str(out_path),
               "--format", "mp4", "--fps", str(self.s.video_fps),
               "--video-bitrate", self.s.video_bitrate,
               "--keyframe-interval", str(max(1, self.s.video_gop // self.s.video_fps))]
        if not os.environ.get("HF_VERBOSE"):
            cmd.append("--quiet")
        log.info("hyperframes: %s", " ".join(cmd))
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"hyperframes render failed (exit {proc.returncode})\n--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}")
        if not out_path.is_file():
            raise RuntimeError(f"hyperframes produced no output at {out_path}")
        hash_path.write_text(html_hash, encoding="utf-8")
        return out_path