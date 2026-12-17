from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .charts import Axis

AXIS_GUTTER = 34
RIGHT_PAD = 10
TOP_PAD = 22 
BOTTOM_PAD = 26
MIN_LABEL_SPACING = 44
BAR_FILL = 0.62
MAX_BAR_WIDTH = 28
MIN_PLOT = 40


HOUR_STEPS = (1, 2, 3, 4, 6, 8, 12, 24)


@dataclass(frozen=True)
class Frame:

    width: float
    height: float
    left: float = AXIS_GUTTER
    top: float = TOP_PAD
    right: float = RIGHT_PAD
    bottom: float = BOTTOM_PAD

    @property
    def plot_width(self) -> float:
        return max(MIN_PLOT, self.width - self.left - self.right)

    @property
    def plot_height(self) -> float:
        return max(MIN_PLOT, self.height - self.top - self.bottom)

    @property
    def plot_bottom(self) -> float:
        return self.top + self.plot_height


def make_frame(width: float, height: float, has_axis: bool = True) -> Frame:

    return Frame(width=max(0.0, width), height=max(0.0, height),
                 left=AXIS_GUTTER if has_axis else RIGHT_PAD)


def slot_width(frame: Frame, count: int) -> float:
    return frame.plot_width / count if count > 0 else frame.plot_width


def x_center(frame: Frame, count: int, index: int) -> float:

    return frame.left + (index + 0.5) * slot_width(frame, count)


def y_for(value: float, axis: Axis, frame: Frame) -> float:

    span = axis.high - axis.low
    if span <= 0:
        return frame.top + frame.plot_height / 2
    share = (min(max(value, axis.low), axis.high) - axis.low) / span
    return frame.top + (1 - share) * frame.plot_height


def bar_width(frame: Frame, count: int) -> float:
    return min(MAX_BAR_WIDTH, slot_width(frame, count) * BAR_FILL)


def bar_rect(frame: Frame, axis: Axis, count: int, index: int,
             low: float, high: float) -> tuple[float, float, float, float]:

    width = bar_width(frame, count)
    top = y_for(max(low, high), axis, frame)
    bottom = y_for(min(low, high), axis, frame)
    height = max(2.0, bottom - top)
    return (x_center(frame, count, index) - width / 2, min(top, bottom - height), width, height)


def label_indexes(count: int, plot_width: float, spacing: float = MIN_LABEL_SPACING,
                  steps: Sequence[int] = HOUR_STEPS) -> tuple[int, ...]:

    if count <= 0:
        return ()
    slot = plot_width / count
    step = next((s for s in steps if s * slot >= spacing), None)
    if step is None:
        step = max(1, math.ceil(spacing / slot)) if slot > 0 else count
    return tuple(range(0, count, step))


def runs(values: Sequence[float | None]) -> tuple[tuple[int, ...], ...]:

    found: list[tuple[int, ...]] = []
    current: list[int] = []
    for i, value in enumerate(values):
        if value is None:
            if current:
                found.append(tuple(current))
            current = []
        else:
            current.append(i)
    if current:
        found.append(tuple(current))
    return tuple(found)


def line_points(frame: Frame, axis: Axis, values: Sequence[float | None]
                ) -> tuple[tuple[tuple[float, float], ...], ...]:
    count = len(values)
    return tuple(
        tuple((x_center(frame, count, i), y_for(v, axis, frame))
              for i in run if (v := values[i]) is not None)
        for run in runs(values)
    )
