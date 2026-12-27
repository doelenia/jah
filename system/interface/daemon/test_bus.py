from __future__ import annotations

import asyncio
import gc
import threading
import unittest

from daemon.bus import Bus


async def take(sub, n: int, timeout: float = 1.0) -> list[dict]:
    out = []

    async def run() -> None:
        async for event in sub:
            out.append(event)
            if len(out) == n:
                return

    await asyncio.wait_for(run(), timeout)
    return out


async def nothing_within(sub, timeout: float = 0.05) -> bool:
    try:
        await asyncio.wait_for(sub.__anext__(), timeout)
    except asyncio.TimeoutError:
        return True
    except StopAsyncIteration:
        return True
    return False


class PublishTest(unittest.IsolatedAsyncioTestCase):
    async def test_every_subscriber_gets_every_event_in_order(self) -> None:
        bus = Bus()
        a, b = bus.subscribe(), bus.subscribe()
        for i in range(3):
            bus.publish({"type": "act", "act": {"id": f"2026-12-22.{i + 1}"}})
        self.assertEqual([e["act"]["id"] for e in await take(a, 3)], ["2026-12-22.1", "2026-12-22.2", "2026-12-22.3"])
        self.assertEqual(len(await take(b, 3)), 3)

    async def test_registered_at_once(self) -> None:
        bus = Bus()
        sub = bus.subscribe()  # not yet iterated
        bus.publish({"type": "file", "path": "items/pages/now-2026-12-22.md"})
        self.assertEqual(await take(sub, 1), [{"type": "file", "path": "items/pages/now-2026-12-22.md"}])

    async def test_no_subscribers_is_fine(self) -> None:
        Bus().publish({"type": "current", "current": {}})

    async def test_subscribers_get_their_own_copy(self) -> None:
        bus = Bus()
        a, b = bus.subscribe(), bus.subscribe()
        bus.publish({"type": "file", "path": "x"})
        (ea,) = await take(a, 1)
        ea["path"] = "changed"
        (eb,) = await take(b, 1)
        self.assertEqual(eb["path"], "x")

    async def test_events_are_dicts(self) -> None:
        with self.assertRaises(TypeError):
            Bus().publish(["act"])  # type: ignore[arg-type]

    async def test_close_ends_iteration_after_queued_events(self) -> None:
        bus = Bus()
        sub = bus.subscribe()
        bus.publish({"type": "file", "path": "a"})
        await sub.aclose()
        bus.publish({"type": "file", "path": "b"})
        got = [e async for e in sub]
        self.assertEqual(got, [{"type": "file", "path": "a"}])
        self.assertTrue(sub.closed)

    async def test_async_with(self) -> None:
        bus = Bus()
        async with bus.subscribe() as sub:
            bus.publish({"type": "file", "path": "a"})
            self.assertEqual(len(await take(sub, 1)), 1)
        self.assertEqual(bus._snapshot(), [])

    async def test_waiting_subscriber_wakes(self) -> None:
        bus = Bus()
        sub = bus.subscribe()
        waiter = asyncio.ensure_future(take(sub, 1))
        await asyncio.sleep(0.01)
        bus.publish({"type": "file", "path": "a"})
        self.assertEqual(await waiter, [{"type": "file", "path": "a"}])

    async def test_slow_subscriber_drops_oldest(self) -> None:
        bus = Bus(max_queue=3)
        sub = bus.subscribe()
        for i in range(5):
            bus.publish({"type": "file", "path": str(i)})
        self.assertEqual([e["path"] for e in await take(sub, 3)], ["2", "3", "4"])
        self.assertEqual(sub.dropped, 2)

    async def test_publish_from_another_thread(self) -> None:
        bus = Bus()
        sub = bus.subscribe()
        threads = [
            threading.Thread(target=lambda i=i: bus.publish({"type": "file", "path": str(i)}))
            for i in range(10)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        got = await take(sub, 10)
        self.assertEqual(sorted(int(e["path"]) for e in got), list(range(10)))

    async def test_forgotten_subscription_is_dropped(self) -> None:
        bus = Bus()
        bus.subscribe()
        gc.collect()
        self.assertEqual(bus._snapshot(), [])
        bus.publish({"type": "file", "path": "a"})

    async def test_bus_close_ends_all(self) -> None:
        bus = Bus()
        a, b = bus.subscribe(), bus.subscribe()
        bus.close()
        self.assertEqual([e async for e in a], [])
        self.assertEqual([e async for e in b], [])


class ChannelTest(unittest.IsolatedAsyncioTestCase):
    async def test_attach_and_list_newest_last(self) -> None:
        bus = Bus()
        first = bus.attach_channel("claude-code")
        second = bus.attach_channel("claude-code")
        other = bus.attach_channel("codex")
        self.assertNotEqual(first, second)
        self.assertEqual(bus.channels("claude-code"), [first, second])
        self.assertEqual(bus.channels("codex"), [other])
        self.assertEqual(bus.channels("nobody"), [])

    async def test_detach(self) -> None:
        bus = Bus()
        first = bus.attach_channel("claude-code")
        second = bus.attach_channel("claude-code")
        bus.detach_channel(second)
        self.assertEqual(bus.channels("claude-code"), [first])
        bus.detach_channel(second)  # unknown now: ignored
        bus.detach_channel("never-attached")
        bus.detach_channel(first)
        self.assertEqual(bus.channels("claude-code"), [])

    async def test_channels_returns_a_copy(self) -> None:
        bus = Bus()
        bus.attach_channel("claude-code")
        bus.channels("claude-code").clear()
        self.assertEqual(len(bus.channels("claude-code")), 1)

    async def test_attach_needs_a_host(self) -> None:
        with self.assertRaises(ValueError):
            Bus().attach_channel("")

    async def test_deliver_goes_to_the_channel_in_that_session_only(self) -> None:
        bus = Bus()
        ui = bus.subscribe()
        sid = "session.demo.2026-12-22-001"
        by_thread = bus.attach_channel("claude-code", thread="t-1")
        by_session = bus.attach_channel("claude-code", thread="t-9", session=sid)
        elsewhere = bus.attach_channel("claude-code", thread="t-2", session="session.demo.2026-12-22-002")
        silent = bus.attach_channel("claude-code")
        codex = bus.attach_channel("codex", thread="t-1", session=sid)
        subs = {c: bus.subscribe(c) for c in (by_thread, by_session, elsewhere, silent, codex)}
        event = {"type": "deliver", "host": "claude-code", "session_id": sid, "text": "Go on."}

        self.assertEqual(bus.deliver("claude-code", sid, "Go on.", thread="t-1"), by_session)  # both are in it: the newest
        self.assertEqual(await take(subs[by_session], 1), [event])
        bus.detach_channel(by_session)
        self.assertEqual(bus.deliver("claude-code", sid, "Go on.", thread="t-1"), by_thread)
        self.assertEqual(await take(subs[by_thread], 1), [event])
        self.assertIsNone(bus.deliver("claude-code", sid, "Go on."))  # its thread is not known yet
        self.assertIsNone(bus.deliver("claude-code", "session.demo.2026-12-22-003", "Go on.", thread="t-3"))
        self.assertIsNone(bus.deliver("claude-code", "", "Go on.", thread=""))  # nothing matches nothing
        for other in (ui, subs[elsewhere], subs[silent], subs[codex], subs[by_thread]):
            self.assertTrue(await nothing_within(other))

    async def test_channel_subscriptions_get_only_deliver(self) -> None:
        bus = Bus()
        cid = bus.attach_channel("claude-code")
        sub = bus.subscribe(cid)
        bus.publish({"type": "act", "act": {}})
        self.assertTrue(await nothing_within(sub))

    async def test_deliver_after_newest_detaches_goes_to_previous(self) -> None:
        bus = Bus()
        old = bus.attach_channel("claude-code", session="session.x")
        new = bus.attach_channel("claude-code", session="session.x")
        old_sub = bus.subscribe(old)
        bus.detach_channel(new)
        self.assertEqual(bus.deliver("claude-code", "session.x", "hi"), old)
        self.assertEqual((await take(old_sub, 1))[0]["text"], "hi")

    async def test_deliver_without_channel(self) -> None:
        bus = Bus()
        ui = bus.subscribe()
        self.assertIsNone(bus.deliver("claude-code", "session.x", "hi"))
        with self.assertRaises(ValueError):  # it is for one channel, never for everyone
            bus.publish({"type": "deliver", "host": "claude-code", "session_id": "s", "text": "t"})
        self.assertTrue(await nothing_within(ui))

    async def test_detach_ends_its_subscriptions(self) -> None:
        bus = Bus()
        cid = bus.attach_channel("claude-code")
        sub = bus.subscribe(cid)
        bus.detach_channel(cid)
        self.assertEqual([e async for e in sub], [])

    async def test_subscribe_to_unknown_channel(self) -> None:
        with self.assertRaises(ValueError):
            Bus().subscribe("channel-99")


if __name__ == "__main__":
    unittest.main()
