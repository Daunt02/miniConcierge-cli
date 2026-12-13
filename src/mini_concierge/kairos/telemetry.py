"""Telemetry frames and feeders for the Kairos reflex path.

Telemetry enters the reflex path as frames (MINIHDC-HARDEN-001 slice
011, determination D-011-6). The bundle pack's telemetry layer
(ingesting ASR partials, calculating v(t) and sigma via miniHDC) does
not exist at the pin — no ASR exists there — so this slice ships the
frame interface plus two feeders: ``CorpusFeeder`` (the filed 010
regression corpus) and ``ScriptedFeeder`` (tests). A live ASR feeder
is a later slice.

Units: v(t) and the stress measure are carried in trace units
(OF-010-1: ungrounded). The ungrounded flag stands here, in the
evidence records, and in the receipt; grounding the units requires a
definitional ruling this slice does not make (011 proposal §5).

Frame validation is fail-soft per frame, by design: an invalid frame
(non-finite or negative v, stress or activity outside [0, 1], zero
tokens, missing telemetry fields) yields an INVALID_FRAME outcome
with the reason recorded as evidence, and the loop continues — a
frame never crashes the loop (011 proposal §5). Configuration errors,
by contrast, fail loud at construction (see reflex.py).
"""

import json
import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Protocol, Union

#: Units basis carried by every frame and evidence record (OF-010-1).
UNITS_BASIS = "trace v_t units (ungrounded, OF-010-1)"


class _Unset:
    """Sentinel distinguishing "v_prev not provided" from None.

    A frame whose feeder provides v_prev explicitly (the filed corpus
    does, including an explicit null at each scenario's first frame)
    carries that value; a frame without one leaves v_prev UNSET and
    the loop uses its own tracked previous velocity.
    """

    _instance: Optional["_Unset"] = None

    def __new__(cls) -> "_Unset":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "UNSET"


UNSET = _Unset()


class InvalidFrameError(ValueError):
    """A telemetry frame (or mapping) that cannot be evaluated.

    Carries the rejection reason; the loop turns it into an
    INVALID_FRAME outcome with the reason recorded as evidence.
    """

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class TelemetryFrame:
    """One 20 ms telemetry tick.

    ``v_t`` is the frame velocity in trace v_t units (ungrounded,
    OF-010-1); ``stress`` is the frame stress measure on a 0.0-1.0
    scale (the bundle pack's ``stress_tensor_norm`` is taken to be
    this field — an assumption with its basis, carried from 010 M4,
    not a verified identity); ``activity`` is the dialogue-activity
    level a(t) in [0, 1]; ``tokens`` are the frame's active dialogue
    tokens (the Relevance term's input).

    Construction does not raise on out-of-range values: validation is
    the loop's per-tick step (``validate_frame``), so an invalid frame
    produces evidence instead of crashing a feeder. Use
    ``from_mapping`` to build a frame from untrusted mappings — it
    raises InvalidFrameError on missing or mistyped fields.
    """

    v_t: float
    stress: float
    activity: float
    tokens: tuple[str, ...]
    v_prev: Union[float, None, _Unset] = UNSET
    topic_tokens: Optional[tuple[str, ...]] = None
    scenario_id: Optional[str] = None
    frame_index: Optional[int] = None

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "TelemetryFrame":
        """Build a frame from a mapping, or raise InvalidFrameError.

        Required telemetry fields: ``v_t``, ``stress``, ``activity``,
        ``tokens``. A mapping without them — e.g. a SENTINEL-shaped
        record carrying delta-S / delta-t fields — is rejected as an
        invalid frame: the reflex path consumes EDFT telemetry only
        (contract §4, T-C-5).
        """
        if not isinstance(mapping, Mapping):
            raise InvalidFrameError(
                f"frame is not a mapping or TelemetryFrame: {type(mapping).__name__}"
            )
        required = ("v_t", "stress", "activity", "tokens")
        missing = [key for key in required if key not in mapping]
        if missing:
            raise InvalidFrameError(
                "missing telemetry fields: " + ", ".join(missing)
                + " (reflex path consumes EDFT telemetry frames only)"
            )
        v_t = _as_number(mapping["v_t"], "v_t")
        stress = _as_number(mapping["stress"], "stress")
        activity = _as_number(mapping["activity"], "activity")
        tokens = _as_tokens(mapping["tokens"], "tokens")
        v_prev: Union[float, None, _Unset] = UNSET
        if "v_prev" in mapping:
            raw_prev = mapping["v_prev"]
            v_prev = None if raw_prev is None else _as_number(raw_prev, "v_prev")
        topic_tokens = None
        if mapping.get("topic_tokens") is not None:
            topic_tokens = _as_tokens(mapping["topic_tokens"], "topic_tokens")
        frame_index = mapping.get("frame", mapping.get("frame_index"))
        if frame_index is not None and not isinstance(frame_index, int):
            raise InvalidFrameError(f"frame index is not an int: {frame_index!r}")
        return cls(
            v_t=v_t,
            stress=stress,
            activity=activity,
            tokens=tokens,
            v_prev=v_prev,
            topic_tokens=topic_tokens,
            scenario_id=mapping.get("scenario_id"),
            frame_index=frame_index,
        )

    def to_mapping(self) -> dict[str, Any]:
        """JSON-safe mapping of the frame's telemetry fields."""
        return {
            "v_t": self.v_t,
            "v_prev": None if isinstance(self.v_prev, _Unset) else self.v_prev,
            "stress": self.stress,
            "activity": self.activity,
            "tokens": list(self.tokens),
            "topic_tokens": (
                list(self.topic_tokens) if self.topic_tokens is not None else None
            ),
            "scenario_id": self.scenario_id,
            "frame_index": self.frame_index,
        }


def _as_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidFrameError(f"{name} is not a number: {value!r}")
    return float(value)


def _as_tokens(value: Any, name: str) -> tuple[str, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise InvalidFrameError(f"{name} is not a token sequence: {value!r}")
    tokens = tuple(value)
    for token in tokens:
        if not isinstance(token, str):
            raise InvalidFrameError(f"{name} contains a non-string token: {token!r}")
    return tokens


def validate_frame(frame: TelemetryFrame) -> Optional[str]:
    """Return the invalidity reason for a frame, or None if valid.

    Invalid (011 proposal §5): non-finite or negative v (including a
    provided v_prev), stress outside [0, 1], activity outside [0, 1],
    zero tokens (Relevance undefined). No invalid frame can fire the
    trigger under either the harness's raise-posture or this
    record-and-continue posture; the difference is failure posture,
    not trigger semantics.
    """
    if not math.isfinite(frame.v_t) or frame.v_t < 0:
        return f"v_t is non-finite or negative: {frame.v_t!r}"
    if not isinstance(frame.v_prev, _Unset) and frame.v_prev is not None:
        if not math.isfinite(frame.v_prev) or frame.v_prev < 0:
            return f"v_prev is non-finite or negative: {frame.v_prev!r}"
    if not math.isfinite(frame.stress) or not 0.0 <= frame.stress <= 1.0:
        return f"stress outside [0, 1]: {frame.stress!r}"
    if not math.isfinite(frame.activity) or not 0.0 <= frame.activity <= 1.0:
        return f"activity outside [0, 1]: {frame.activity!r}"
    if len(frame.tokens) == 0:
        return "zero tokens: Relevance undefined"
    return None


class TelemetryFeeder(Protocol):
    """A source of telemetry ticks for the reflex loop."""

    def frames(self) -> Iterator[Union[TelemetryFrame, Mapping[str, Any]]]:
        """Yield frames (or frame mappings) in tick order."""
        ...


class ScriptedFeeder:
    """Feeds a fixed script of frames/mappings (tests, demos)."""

    def __init__(self, frames: Iterable[Union[TelemetryFrame, Mapping[str, Any]]]):
        self._frames = list(frames)

    def frames(self) -> Iterator[Union[TelemetryFrame, Mapping[str, Any]]]:
        yield from self._frames


class CorpusFeeder:
    """Feeds the filed 010 regression corpus (read at test time).

    The corpus is NOT vendored into the repo (011 proposal §7): it is
    read from the mission's ``010/010-corpus/`` directory. Frames
    carry their scenario's topic tokens and the filed v_prev
    (explicit null at each scenario's first frame), so the loop
    reproduces the calibrated evaluation exactly. ``split`` is
    "heldout", "train", or "all" (train then held-out).
    """

    def __init__(self, corpus_dir: Union[str, Path], split: str = "heldout") -> None:
        if split not in ("heldout", "train", "all"):
            raise ValueError(f"unknown corpus split: {split!r}")
        self.corpus_dir = Path(corpus_dir)
        self.split = split
        scenarios_path = self.corpus_dir / "scenarios.json"
        if not scenarios_path.is_file():
            raise FileNotFoundError(
                f"010 corpus scenarios not found: {scenarios_path} "
                "(the corpus is read from the mission's 010/010-corpus/, "
                "never vendored)"
            )
        with open(scenarios_path) as f:
            scenarios = json.load(f)
        self._topics = {
            s["scenario_id"]: tuple(s["topic_tokens"]) for s in scenarios
        }
        self._labels: dict[tuple[Optional[str], Optional[int]], str] = {}

    def _load_split(self, split: str) -> list[dict[str, Any]]:
        path = self.corpus_dir / f"frames_{split}.jsonl"
        if not path.is_file():
            raise FileNotFoundError(f"010 corpus frames not found: {path}")
        frames = []
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    frames.append(json.loads(line))
        return frames

    def frames(self) -> Iterator[TelemetryFrame]:
        splits = ("train", "heldout") if self.split == "all" else (self.split,)
        for split in splits:
            for raw in self._load_split(split):
                self._labels[(raw["scenario_id"], raw["frame"])] = raw["label"]
                yield TelemetryFrame(
                    v_t=float(raw["v_t"]),
                    stress=float(raw["stress"]),
                    activity=float(raw["activity"]),
                    tokens=tuple(raw["tokens"]),
                    v_prev=(
                        None if raw.get("v_prev") is None else float(raw["v_prev"])
                    ),
                    topic_tokens=self._topics[raw["scenario_id"]],
                    scenario_id=raw["scenario_id"],
                    frame_index=int(raw["frame"]),
                )

    def label_of(self, frame: TelemetryFrame) -> Optional[str]:
        """The filed ground-truth label for a corpus frame (test use)."""
        return self._labels.get((frame.scenario_id, frame.frame_index))
