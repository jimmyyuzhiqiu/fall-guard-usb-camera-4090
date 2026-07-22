from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EpisodeDecision:
    timestamp: float
    score: float
    state: str
    episode_started: bool = False
    episode_ended: bool = False
    alarm: bool = False
    suppressed_by_cooldown: bool = False
    episode_start: float | None = None
    episode_span_seconds: float = 0.0
    max_score: float = 0.0


class FallEpisodeTracker:
    """Turn 0.5-second VideoMAE scores into the tested `.90 + 3` alarm.

    Threshold hits separated by at most ``merge_gap_seconds`` belong to the
    same episode. An alarm is emitted when the first-to-last hit span reaches
    ``confirm_span_seconds``. With a 0.5-second score stride, a 1-second span
    is three nominal score windows. Cooldown is per camera.
    """

    def __init__(
        self,
        threshold: float = 0.90,
        confirm_span_seconds: float = 1.0,
        merge_gap_seconds: float = 1.0,
        cooldown_seconds: float = 30.0,
    ) -> None:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("threshold must be between 0 and 1")
        if confirm_span_seconds < 0 or merge_gap_seconds <= 0 or cooldown_seconds < 0:
            raise ValueError("episode durations are invalid")
        self.threshold = threshold
        self.confirm_span_seconds = confirm_span_seconds
        self.merge_gap_seconds = merge_gap_seconds
        self.cooldown_seconds = cooldown_seconds
        self._episode_start: float | None = None
        self._last_hit: float | None = None
        self._max_score = 0.0
        self._current_alarm_decided = False
        self._last_alarm: float | None = None
        self._last_update: float | None = None

    @property
    def state(self) -> str:
        if self._episode_start is None:
            return "normal"
        return "alarm" if self._current_alarm_decided else "suspicious"

    def reset(self, *, preserve_cooldown: bool = True) -> None:
        self._episode_start = None
        self._last_hit = None
        self._max_score = 0.0
        self._current_alarm_decided = False
        self._last_update = None
        if not preserve_cooldown:
            self._last_alarm = None

    def update(self, timestamp: float, score: float) -> EpisodeDecision:
        timestamp = float(timestamp)
        score = float(score)
        if self._last_update is not None and timestamp < self._last_update:
            raise ValueError("timestamps must be monotonic")
        self._last_update = timestamp

        ended = self._expire_if_needed(timestamp)
        started = False
        alarm = False
        suppressed = False

        if score >= self.threshold:
            if self._episode_start is None:
                self._episode_start = timestamp
                self._last_hit = timestamp
                self._max_score = score
                self._current_alarm_decided = False
                started = True
            else:
                self._last_hit = timestamp
                self._max_score = max(self._max_score, score)

            span = timestamp - self._episode_start
            if span >= self.confirm_span_seconds and not self._current_alarm_decided:
                self._current_alarm_decided = True
                if self._last_alarm is None or timestamp - self._last_alarm >= self.cooldown_seconds:
                    alarm = True
                    self._last_alarm = timestamp
                else:
                    suppressed = True

        span = 0.0
        if self._episode_start is not None and self._last_hit is not None:
            span = max(0.0, self._last_hit - self._episode_start)
        return EpisodeDecision(
            timestamp=timestamp,
            score=score,
            state=self.state,
            episode_started=started,
            episode_ended=ended,
            alarm=alarm,
            suppressed_by_cooldown=suppressed,
            episode_start=self._episode_start,
            episode_span_seconds=span,
            max_score=self._max_score,
        )

    def _expire_if_needed(self, timestamp: float) -> bool:
        if self._last_hit is None or timestamp - self._last_hit <= self.merge_gap_seconds:
            return False
        self._episode_start = None
        self._last_hit = None
        self._max_score = 0.0
        self._current_alarm_decided = False
        return True

