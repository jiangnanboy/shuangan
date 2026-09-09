"""Unit tests for ExcelCsvConnector file watcher (trailing-edge debounce)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock


class FakeTimer:
    """Test double for threading.Timer — records arm/cancel, fired manually."""

    def __init__(self, delay: float, fn) -> None:
        self.delay = delay
        self._fn = fn
        self.started = False
        self.cancelled = False

    def start(self) -> None:
        self.started = True

    def cancel(self) -> None:
        self.cancelled = True

    def fire(self) -> None:
        """Simulate timer expiry by invoking the armed function."""
        self._fn()


def _recording_factory(record: list[FakeTimer]):
    """Build a timer factory that appends every created FakeTimer to ``record``."""

    def factory(delay: float, fn) -> FakeTimer:
        timer = FakeTimer(delay, fn)
        record.append(timer)
        return timer

    return factory


def _file_event(path, event_type: str = "modified") -> MagicMock:
    event = MagicMock()
    event.is_directory = False
    event.src_path = str(path)
    event.event_type = event_type
    return event


class TestFileWatcher:
    def test_import(self):
        from shuangan.connectors.docs.watcher import FileWatcher

        assert FileWatcher is not None

    def test_init_stores_paths_and_callback(self):
        from shuangan.connectors.docs.watcher import FileWatcher

        cb = MagicMock()
        watcher = FileWatcher(paths=["/tmp/test.xlsx"], callback=cb)
        assert watcher._paths == [Path("/tmp/test.xlsx").resolve()]
        assert watcher._callback is cb

    def test_debounce_default(self):
        from shuangan.connectors.docs.watcher import FileWatcher

        cb = MagicMock()
        watcher = FileWatcher(paths=["/tmp/test.xlsx"], callback=cb, debounce_ms=1000)
        assert watcher._debounce_ms == 1000

    def test_not_running_before_start(self):
        from shuangan.connectors.docs.watcher import FileWatcher

        cb = MagicMock()
        watcher = FileWatcher(paths=["/tmp/test.xlsx"], callback=cb)
        assert not watcher._running

    async def test_stop_cancels_pending_timer(self, tmp_path):
        """stop() must cancel a pending debounce timer — no callback after stop."""
        from shuangan.connectors.docs.watcher import FileWatcher, _DebouncedHandler

        target = tmp_path / "test.xlsx"
        target.touch()
        cb = MagicMock()
        timers: list[FakeTimer] = []
        handler = _DebouncedHandler(
            paths={str(target)},
            callback=cb,
            debounce_sec=10.0,
            timer_factory=_recording_factory(timers),
        )
        handler.dispatch(_file_event(target))
        assert len(timers) == 1
        assert not timers[0].cancelled

        watcher = FileWatcher(paths=[str(target)], callback=cb)
        watcher._handler = handler
        watcher._observer = MagicMock()
        watcher._running = True

        await watcher.stop()

        assert timers[0].cancelled
        # Even if the timer expiry races the cancel, the callback must not fire.
        timers[0].fire()
        cb.assert_not_called()
        assert not watcher.running


class TestDebouncedHandler:
    """Trailing-edge debounce contract: the callback fires once, after a full
    quiet period, never on the first event of a burst."""

    def _handler(self, target, cb, timers, debounce_sec=0.5):
        from shuangan.connectors.docs.watcher import _DebouncedHandler

        return _DebouncedHandler(
            paths={str(target)},
            callback=cb,
            debounce_sec=debounce_sec,
            timer_factory=_recording_factory(timers),
        )

    def test_single_event_fires_once_after_quiet_period(self, tmp_path):
        target = tmp_path / "test.xlsx"
        target.touch()
        cb = MagicMock()
        timers: list[FakeTimer] = []
        handler = self._handler(target, cb, timers, debounce_sec=0.5)

        handler.dispatch(_file_event(target))

        # Trailing edge: nothing fires at dispatch time.
        cb.assert_not_called()
        assert len(timers) == 1
        assert timers[0].started
        assert timers[0].delay == 0.5

        timers[0].fire()
        cb.assert_called_once()

    def test_rapid_events_rearm_and_fire_once(self, tmp_path):
        """Two events inside the window: first timer cancelled, second fires (AE1)."""
        target = tmp_path / "test.xlsx"
        target.touch()
        cb = MagicMock()
        timers: list[FakeTimer] = []
        handler = self._handler(target, cb, timers)

        handler.dispatch(_file_event(target))
        handler.dispatch(_file_event(target))

        cb.assert_not_called()
        assert len(timers) == 2
        assert timers[0].cancelled
        assert timers[1].started
        assert not timers[1].cancelled

        timers[1].fire()
        cb.assert_called_once()

    def test_ignores_read_only_events(self, tmp_path):
        """opened/closed_no_write (Linux inotify read events) must arm nothing.

        The refresh callback itself reads the watched file; on Linux that
        read emits these events, so reacting to them would re-arm the timer
        and self-trigger an endless refresh loop (seen on CI as the debounce
        test observing [7, 7, 7]).
        """
        target = tmp_path / "test.xlsx"
        target.touch()
        cb = MagicMock()
        timers: list[FakeTimer] = []
        handler = self._handler(target, cb, timers)

        handler.dispatch(_file_event(target, event_type="opened"))
        handler.dispatch(_file_event(target, event_type="closed_no_write"))

        assert timers == []
        cb.assert_not_called()

        # A real write event still arms normally afterwards.
        handler.dispatch(_file_event(target, event_type="modified"))
        assert len(timers) == 1

    def test_ignores_non_matching_path(self, tmp_path):
        target = tmp_path / "test.xlsx"
        target.touch()
        cb = MagicMock()
        timers: list[FakeTimer] = []
        handler = self._handler(target, cb, timers)

        handler.dispatch(_file_event(tmp_path / "other.xlsx"))

        assert timers == []
        cb.assert_not_called()

    def test_ignores_directory_events(self, tmp_path):
        target = tmp_path / "test.xlsx"
        target.touch()
        cb = MagicMock()
        timers: list[FakeTimer] = []
        handler = self._handler(target, cb, timers)

        event = _file_event(target)
        event.is_directory = True
        handler.dispatch(event)

        assert timers == []
        cb.assert_not_called()

    def test_superseded_timer_racing_expiry_does_not_fire(self, tmp_path):
        """A cancelled timer whose function already started must not produce a
        second callback — only the newest timer may fire (lock-protected)."""
        target = tmp_path / "test.xlsx"
        target.touch()
        cb = MagicMock()
        timers: list[FakeTimer] = []
        handler = self._handler(target, cb, timers)

        handler.dispatch(_file_event(target))
        handler.dispatch(_file_event(target))  # supersedes timers[0]

        # Simulate cancel() losing the race: the stale timer fires anyway.
        timers[0].fire()
        cb.assert_not_called()

        timers[1].fire()
        cb.assert_called_once()

    def test_cancel_prevents_pending_callback(self, tmp_path):
        target = tmp_path / "test.xlsx"
        target.touch()
        cb = MagicMock()
        timers: list[FakeTimer] = []
        handler = self._handler(target, cb, timers)

        handler.dispatch(_file_event(target))
        handler.cancel()

        assert timers[0].cancelled
        # Even if expiry already started when cancel() ran, no callback.
        timers[0].fire()
        cb.assert_not_called()

    def test_second_burst_after_callback_fires_again(self, tmp_path):
        """Debounce resets after a completed callback — not one-shot."""
        target = tmp_path / "test.xlsx"
        target.touch()
        cb = MagicMock()
        timers: list[FakeTimer] = []
        handler = self._handler(target, cb, timers)

        handler.dispatch(_file_event(target))
        timers[0].fire()
        assert cb.call_count == 1

        handler.dispatch(_file_event(target))
        assert len(timers) == 2
        assert timers[1].started
        timers[1].fire()
        assert cb.call_count == 2

    def test_raising_callback_is_swallowed_and_next_burst_fires(self, tmp_path):
        """A raising connector.refresh() must not propagate off the timer thread,
        and the handler must stay alive: the next burst re-arms and fires."""
        target = tmp_path / "test.xlsx"
        target.touch()
        calls: list[int] = []

        def flaky_cb() -> None:
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("refresh exploded")

        timers: list[FakeTimer] = []
        handler = self._handler(target, flaky_cb, timers)

        handler.dispatch(_file_event(target))
        timers[0].fire()  # must NOT raise despite the callback raising
        assert len(calls) == 1

        handler.dispatch(_file_event(target))
        assert len(timers) == 2
        timers[1].fire()
        assert len(calls) == 2

    def test_drain_waits_for_in_flight_callback(self, tmp_path):
        """cancel() cannot stop a callback already executing; drain() reports it.

        While the callback blocks, drain(short) returns False; once released,
        drain() returns True.
        """
        import threading

        target = tmp_path / "test.xlsx"
        target.touch()
        started = threading.Event()
        release = threading.Event()

        def blocking_cb() -> None:
            started.set()
            release.wait(5.0)

        timers: list[FakeTimer] = []
        handler = self._handler(target, blocking_cb, timers)
        handler.dispatch(_file_event(target))

        worker = threading.Thread(target=timers[0].fire, daemon=True)
        worker.start()
        assert started.wait(5.0), "callback never started"

        handler.cancel()  # cannot affect the in-flight callback
        assert handler.drain(0.05) is False

        release.set()
        assert handler.drain(5.0) is True
        worker.join(5.0)

    def test_drain_returns_true_when_idle(self, tmp_path):
        target = tmp_path / "test.xlsx"
        target.touch()
        handler = self._handler(target, MagicMock(), [])
        assert handler.drain(0.0) is True

    def test_zero_debounce_is_still_trailing_edge(self, tmp_path):
        """debounce_sec=0.0 arms a zero-delay timer — never fires synchronously."""
        target = tmp_path / "test.xlsx"
        target.touch()
        cb = MagicMock()
        timers: list[FakeTimer] = []
        handler = self._handler(target, cb, timers, debounce_sec=0.0)

        handler.dispatch(_file_event(target))

        cb.assert_not_called()
        assert len(timers) == 1
        assert timers[0].delay == 0.0

        timers[0].fire()
        cb.assert_called_once()
