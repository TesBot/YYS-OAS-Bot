# This Python file uses the following encoding: utf-8
"""协助悬赏封印邀请：检测弹窗并按实例配置处理。"""

import json
import time
from pathlib import Path
from typing import Any

import cv2

ROOT = Path(__file__).resolve().parent.parent
GG_DIR = ROOT / "tasks" / "GlobalGame" / "gg"
CONFIG_DIR = ROOT / "config"

THRESHOLD = 0.8
DEFAULT_ACTION = "accept"
ACTIONS = ("accept", "reject", "only_jade", "jade_and_food", "ignore")

# key: (模板文件, 搜索范围 x/y/w/h, 点击坐标)
BUTTONS = {
    "accept": ("gg_g_accept.png", (810, 448, 120, 192), (873, 497)),
    "reject": ("gg_g_reject.png", (826, 458, 99, 172), (872, 585)),
    "ignore": ("gg_g_ignore.png", (725, 40, 197, 142), (801, 96)),
    "jade": ("gg_g_jade.png", (549, 483, 202, 111), (698, 537)),
    "cat_food": ("gg_g_cat_food.png", (558, 472, 191, 132), (664, 533)),
    "dog_food": ("gg_g_dog_food.png", (541, 485, 234, 115), (673, 536)),
}


def read_action(config_name: str) -> str:
    path = CONFIG_DIR / f"{config_name}.json"
    try:
        with path.open("r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
        action = ((data.get("global_game") or {}).get("emergency") or {}).get("friend_invitation")
    except (OSError, ValueError):
        action = None
    return action if action in ACTIONS else DEFAULT_ACTION


class InviteGuard:
    def __init__(self, device, config_name: str):
        self.device = device
        self._screenshot = device.screenshot
        self.action = read_action(config_name)
        self._templates: dict[str, Any] = {}
        self._last_click = 0.0

    def _template(self, key: str):
        if key not in self._templates:
            name = BUTTONS[key][0]
            self._templates[key] = cv2.imread(str(GG_DIR / name))
        return self._templates[key]

    def _hit(self, frame, key: str) -> bool:
        template = self._template(key)
        if template is None:
            return False
        x, y, w, h = BUTTONS[key][1]
        x2 = min(frame.shape[1], x + w)
        y2 = min(frame.shape[0], y + h)
        roi = frame[y:y2, x:x2]
        if roi.shape[0] < template.shape[0] or roi.shape[1] < template.shape[1]:
            return False
        score = float(cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED).max())
        return score >= THRESHOLD

    def _click(self, key: str) -> None:
        cx, cy = BUTTONS[key][2]
        self.device.click(cx, cy, control_check=False, control_name="POPUP_GUARD")
        self._last_click = time.monotonic()

    def _target(self, frame) -> str:
        action = self.action
        if action == "reject":
            return "reject"
        if action == "ignore":
            return "ignore"
        if action == "only_jade":
            return "accept" if self._hit(frame, "jade") else "ignore"
        if action == "jade_and_food":
            wanted = any(self._hit(frame, k) for k in ("jade", "cat_food", "dog_food"))
            return "accept" if wanted else "ignore"
        return "accept"

    def check(self, frame=None) -> bool:
        try:
            if frame is None:
                frame = self._screenshot()
            if frame is None or not self._hit(frame, "accept"):
                return False
            if time.monotonic() - self._last_click < 1.0:
                return True
            self._click(self._target(frame))
            return True
        except Exception:
            return False
