#!/usr/bin/env python3
"""The watcher: changes to the principal's declared files become acts (system/agent/interface.md §4).

What is watched. `addresses.index.watch_roots()` gives the declared folders
(1,227 on the principal's Jah, J6's measurement). Two ways to watch them:

- **recursive** (macOS, FSEvents): one recursive watch of the principal root.
  FSEvents is recursive by nature and cheap in the kernel; 1,227 separate
  streams are not. Events are filtered by string checks before anything else:
  a hidden folder, `node_modules`, `.next`, `.venv`, `.git` or the activity
  store anywhere in the path drops it, and a file must sit directly in a
  declared folder (a set lookup). So a flood under a code folder costs little.
- **roots** (every other observer: polling, kqueue, inotify): one watch per
  declared folder, without recursion. Every file `tracked_file` records sits
  directly in one of them.

`JAH_WATCH_OBSERVER` (or `observer=`) picks `auto` (FSEvents on macOS, else
watchdog's default), `fsevents`, `kqueue` or `polling`. When a folder or an
`instance.yaml` appears, disappears or changes, `watch_roots()` is read
again, and files in new folders are looked at.

What is recorded. Only files `tracked_file` knows. Each change waits
`debounce` seconds (2 by default, api.md) after its last event, then is
compared with what the watcher last saw of that file (its baseline). Nothing
changed: nothing recorded. The baseline is taken at start in the background,
a few folders per worker job, so the API answers meanwhile (`ready` is set
when it is done). It holds each file's text, compressed, up to 256 KB (1 MB
for a page); a larger file is never read: its size and mtime stand for it,
and a change to it is a `summary`. Otherwise:

- a page: `pages.diff_blocks` (a new page is a `create`, then its blocks);
- another file: an `edit` with a unified `diff`, or a `summary` when the file
  is too large or not text; a new `instance.yaml` is a `create` with its
  fields; a new other file a `create` with its diff;
- a file gone: a `delete` at the address it had (`before`: its path);
- a file gone and another come with the same id in one batch: a `move`.

Who did it. `actor: external`, `via: file`, unless `POST /api/attribute`
left a mark on that path in the last 60 seconds: then `actor: jah`, its
`via` and `session`. The daemon's own writes (a page saved from the writer,
an accepted suggestion, a new page) are recorded once, by the route that made
them: the route calls `World.note_written`, which moves the baseline, so the
watcher finds nothing new.

Links. The watcher keeps each item's last `in`. When an item (a page, an item's
`instance.yaml`, a YAML file instance) in the `items` or `setup` homes
changes, `layout.refresh_items` runs for each context named before or after
the change (an item with no `in` names personal).

The watcher runs only inside the daemon; with the daemon off, a changed file
makes no act and the file stays the truth.
"""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import logging
import os
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger("jah.watcher")

# A file larger than this is never read: its size and mtime stand for its content, and a change
# to it is recorded as a `summary`. On the principal's Jah (old layout, read-only count),
# 4,973 of 5,407 tracked files are 256 KB or less (36 MB in all); the rest add 561 MB.
TEXT_LIMIT = 256 * 1024
PAGE_TEXT_LIMIT = 1024 * 1024
SNAPSHOT_CHUNK = 25  # folders per worker job at start, so routes are answered between chunks
INSTANCE_FILE = "instance.yaml"


@dataclass
class Seen:
    """What the watcher last saw of one tracked file."""

    address: str
    hash: str  # SHA-256 of the bytes, or `stat:<size>:<mtime_ns>` for a file over the limit
    blob: bytes | None  # the text, zlib-compressed; None: over the limit or not text
    page: bool
    item: bool
    members: tuple[str, ...] = ()

    @property
    def text(self) -> str | None:
        return zlib.decompress(self.blob).decode("utf-8", errors="replace") if self.blob is not None else None


@dataclass
class _Change:
    path: Path
    old: Seen | None
    new: Seen | None
    moved_from: Path | None = None
    extra: dict = field(default_factory=dict)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _blob(data: bytes) -> bytes | None:
    if b"\x00" in data:
        return None  # not text
    return zlib.compress(data, 6)


def _make_observer(kind: str, poll_interval: float | None) -> tuple[Any, str]:
    """A watchdog observer and the way it watches (`recursive` or `roots`)."""
    kind = (kind or "auto").strip().lower()
    if kind == "polling":
        from watchdog.observers.polling import PollingObserver

        return PollingObserver(timeout=poll_interval or 1.0), "roots"
    if kind == "kqueue":
        from watchdog.observers.kqueue import KqueueObserver

        return KqueueObserver(), "roots"
    if kind == "fsevents" or (kind == "auto" and sys.platform == "darwin"):
        from watchdog.observers.fsevents import FSEventsObserver

        return FSEventsObserver(), "recursive"
    if kind != "auto":
        raise ValueError(f"unknown observer {kind!r}: use auto, fsevents, kqueue or polling")
    from watchdog.observers import Observer

    return Observer(), "roots"


class Watcher:
    def __init__(
        self,
        world: Any,
        *,
        debounce: float = 2.0,
        observer: str = "auto",
        poll_interval: float | None = None,
    ) -> None:
        self.world = world
        self.debounce = max(0.0, float(debounce))
        self.observer_kind = observer
        self.poll_interval = poll_interval
        self.mode = "roots"
        self.baseline: dict[str, Seen] = {}
        self.roots: set[str] = set()
        self._watches: dict[str, Any] = {}
        self._pending: dict[str, float] = {}
        self._rescan_at: float | None = None
        self._fresh: set[str] = set()  # folders created since the last rescan (recursive mode)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._observer: Any = None
        self._root = Path()
        self._real_root = ""
        self._root_text = ""
        self._activity = ""
        self._page_dirs: set[str] = set()
        self._homes: tuple[str, ...] = ()
        self._v1 = False
        self.errors: list[str] = []
        self.ready = asyncio.Event()  # set once the baseline is taken

    # --- life ------------------------------------------------------------

    async def start(self) -> None:
        """Read the roots and start watching; the baseline is taken in the background (`ready`)."""
        self._loop = asyncio.get_running_loop()
        self.ready = asyncio.Event()
        await self.world.run(self._prepare)
        await self.world.run(self._start_observer)
        self._task = self._loop.create_task(self._run())

    async def _run(self) -> None:
        folders = sorted(self.roots)
        for i in range(0, len(folders), SNAPSHOT_CHUNK):
            await self.world.run(self._snapshot, folders[i:i + SNAPSHOT_CHUNK])
        self.ready.set()
        await self._tick()

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        observer, self._observer = self._observer, None
        if observer is not None:
            observer.stop()
            await asyncio.get_running_loop().run_in_executor(None, observer.join, 5)

    def _prepare(self) -> None:
        import env
        import layout

        self._root = env.principal_root()
        self._root_text = str(self._root)
        self._real_root = os.path.realpath(self._root)
        activity = layout.store_named("activity")
        self._activity = str(activity) if activity is not None else ""
        self._v1 = layout.version() == "v1"
        homes = [p for p in (layout.items_root(), layout.setup_root()) if p is not None]
        self._homes = tuple(str(p) for p in homes)
        self._read_roots()

    def _read_roots(self) -> tuple[set[str], set[str]]:
        from addresses.index import scan_index

        scan = scan_index()
        roots = {str(p) for p in scan.folders}
        self._page_dirs = {str(p) for p in scan.page_dirs}
        added, removed = roots - self.roots, self.roots - roots
        self.roots = roots
        return added, removed

    def _start_observer(self) -> None:
        from watchdog.events import FileSystemEventHandler

        watcher = self

        class Handler(FileSystemEventHandler):
            def on_any_event(self, event: Any) -> None:  # observer thread
                if event.event_type not in ("created", "modified", "deleted", "moved"):
                    return
                watcher._from_observer(event.src_path, event.is_directory, event.event_type)
                dest = getattr(event, "dest_path", "")
                if dest:
                    watcher._from_observer(dest, event.is_directory, event.event_type)

        self._handler = Handler()
        self._observer, self.mode = _make_observer(self.observer_kind, self.poll_interval)
        if self.mode == "recursive":
            self._observer.schedule(self._handler, self._real_root, recursive=True)
        else:
            for folder in sorted(self.roots):
                self._watch(folder)
        self._observer.start()

    def _watch(self, folder: str) -> None:
        if folder in self._watches or not os.path.isdir(folder):
            return
        try:
            self._watches[folder] = self._observer.schedule(self._handler, folder, recursive=False)
        except OSError as exc:
            self.errors.append(f"cannot watch {folder}: {exc}")

    def _unwatch(self, folder: str) -> None:
        watch = self._watches.pop(folder, None)
        if watch is not None:
            try:
                self._observer.unschedule(watch)
            except (KeyError, OSError, ValueError):
                pass

    # --- events (observer thread, then the loop) ---------------------------

    def _local(self, raw: Any) -> str | None:
        """An event path as a path under the principal root (as the engines name it), or None."""
        path = os.fsdecode(raw)
        for base in (self._root_text, self._real_root):
            if path == base or path.startswith(base + os.sep):
                return self._root_text + path[len(base):]
        return None

    def _from_observer(self, raw: Any, is_dir: bool, kind: str) -> None:
        from addresses.index import is_pruned_name

        path = self._local(raw)
        if path is None or path == self._root_text:
            return
        rel = path[len(self._root_text) + 1:]
        if any(is_pruned_name(part) for part in rel.split(os.sep)):
            return
        if self._activity and (path == self._activity or path.startswith(self._activity + os.sep)):
            return
        parent = os.path.dirname(path)
        name = os.path.basename(path)
        if self.mode == "recursive" and not is_dir and name != INSTANCE_FILE:
            if parent not in self.roots and parent not in self._fresh:
                return
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._note, path, is_dir, kind)
        except RuntimeError:
            pass

    def _note(self, path: str, is_dir: bool, kind: str) -> None:
        now = self._loop.time() if self._loop else 0.0
        if is_dir:
            if kind != "modified":
                if os.path.dirname(path) in self.roots or path in self.roots:
                    self._fresh.add(path)
                self._ask_rescan(now)
            return
        if os.path.basename(path) == INSTANCE_FILE:
            self._ask_rescan(now)
        self._pending[path] = now + self.debounce

    def _ask_rescan(self, now: float) -> None:
        due = now + min(self.debounce, 0.5)
        if self._rescan_at is None or due < self._rescan_at:
            self._rescan_at = due

    async def _tick(self) -> None:
        interval = max(0.02, min(0.25, self.debounce / 4 or 0.05))
        while True:
            await asyncio.sleep(interval)
            try:
                await self.flush()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the watcher keeps running
                log.exception("watcher: %s", exc)
                self.errors.append(repr(exc))

    async def flush(self, *, everything: bool = False) -> int:
        """Process what is due (with `everything`, all that is pending). Returns how many files were looked at."""
        loop = asyncio.get_running_loop()
        now = loop.time()
        if self._rescan_at is not None and (everything or self._rescan_at <= now):
            self._rescan_at = None
            fresh, self._fresh = self._fresh, set()
            look = await self.world.run(self._rescan, fresh)
            for path in look:
                self._pending.setdefault(path, now)
        due = [p for p, t in self._pending.items() if everything or t <= now]
        if not due:
            return 0
        for path in due:
            del self._pending[path]
        await self.world.run(self._process, sorted(due))
        return len(due)

    @property
    def pending(self) -> int:
        """Changes not yet processed (the baseline still being taken counts as one)."""
        return len(self._pending) + (1 if self._rescan_at is not None else 0) + (0 if self.ready.is_set() else 1)

    # --- the worker thread -------------------------------------------------

    def _rescan(self, fresh: set[str]) -> list[str]:
        """Read watch_roots again; the files to look at in new folders and in folders gone."""
        added, removed = self._read_roots()
        if added or removed:
            self.world.bump()
        look: list[str] = []
        if self.mode == "roots":
            for folder in sorted(added):
                self._watch(folder)
            for folder in sorted(removed):
                self._unwatch(folder)
        for folder in sorted(added | (fresh & self.roots)):
            look += self._files_in(folder)
        for folder in removed | fresh:
            prefix = folder + os.sep
            look += [p for p in self.baseline if p.startswith(prefix)]
        return look

    def _files_in(self, folder: str) -> list[str]:
        from addresses.index import is_pruned_name

        try:
            entries = list(os.scandir(folder))
        except OSError:
            return []
        out = []
        for entry in entries:
            if is_pruned_name(entry.name):
                continue
            try:
                if entry.is_file():
                    out.append(os.path.join(folder, entry.name))
            except OSError:
                continue
        return out

    def _snapshot(self, folders: list[str]) -> None:
        """The baseline: every tracked file directly in these declared folders, as it is now."""
        for folder in folders:
            for path in self._files_in(folder):
                if path in self.baseline:
                    continue
                seen = self._read(Path(path))
                if seen is not None:
                    self.baseline[path] = seen

    def _read(self, path: Path) -> Seen | None:
        """What a file is now, if `tracked_file` knows it (None when it does not, or it is gone)."""
        from addresses.index import tracked_file

        try:
            address = tracked_file(path)
        except Exception as exc:  # noqa: BLE001
            self.errors.append(f"tracked_file({path}): {exc!r}")
            return None
        if address is None:
            return None
        page = path.suffix == ".md" and (str(path.parent) in self._page_dirs or address.startswith("page."))
        try:
            st = path.stat()
            if st.st_size > (PAGE_TEXT_LIMIT if page else TEXT_LIMIT):
                digest, blob, text = f"stat:{st.st_size}:{st.st_mtime_ns}", None, None
            else:
                data = path.read_bytes()
                digest, blob = _sha(data), _blob(data)
                text = data.decode("utf-8", errors="replace") if blob is not None else None
        except OSError:
            return None
        item = self._is_item(path, address, page)
        members = self._members(path, text, page) if item else ()
        return Seen(address=address, hash=digest, blob=blob, page=page, item=item, members=members)

    def _is_item(self, path: Path, address: str, page: bool) -> bool:
        if not self._v1:
            return False
        text = str(path)
        if not any(text.startswith(home + os.sep) for home in self._homes):
            return False
        if page:
            return True
        if path.name == INSTANCE_FILE:
            from addresses.index import is_directory, read_yaml

            data = read_yaml(path)
            kind = str(data.get("type") or "").removeprefix("type.")
            return bool(data.get("id")) and not is_directory(data) and kind not in ("items", "setup")
        return path.suffix in (".yaml", ".yml") and "/" not in address and "." in address

    def _members(self, path: Path, text: str | None, page: bool) -> tuple[str, ...]:
        import layout
        from addresses.index import read_yaml
        from pages.lib import parse_frontmatter, split_frontmatter

        if page:
            data = parse_frontmatter(split_frontmatter(text or "")[1])
            where = path
        else:
            data = read_yaml(path)
            where = path.parent if path.name == INSTANCE_FILE else path
        try:
            return tuple(layout.membership(data, where))
        except Exception:  # noqa: BLE001
            return ()

    def note_written(self, *paths: Path | str) -> None:
        """Move the baseline to what the daemon itself just wrote (or removed)."""
        for raw in paths:
            path = Path(raw)
            if path.is_dir():
                for folder, dirs, files in os.walk(path):
                    from addresses.index import is_pruned_name

                    dirs[:] = [d for d in dirs if not is_pruned_name(d)]
                    for name in files:
                        if not is_pruned_name(name):
                            self.note_written(Path(folder) / name)
                continue
            key = str(path)
            seen = self._read(path) if path.is_file() else None
            if seen is None:
                self.baseline.pop(key, None)
            else:
                self.baseline[key] = seen

    def _process(self, paths: list[str]) -> None:
        changes: list[_Change] = []
        for key in paths:
            path = Path(key)
            old = self.baseline.get(key)
            new = self._read(path) if path.is_file() else None
            if new is None and old is None:
                continue
            if old is not None and new is not None and old.hash == new.hash:
                if old.address != new.address:
                    self.baseline[key] = new
                continue
            changes.append(_Change(path=path, old=old, new=new))

        # A file gone and one come with the same id in one batch: one move.
        gone = {c.old.address: c for c in changes if c.old is not None and c.new is None and "/" not in c.old.address}
        for change in changes:
            if change.old is None and change.new is not None and change.new.address in gone:
                source = gone.pop(change.new.address)
                change.moved_from, change.old = source.path, source.old
                source.extra["merged"] = True
        for change in changes:
            if change.extra.get("merged"):
                continue
            try:
                self._record(change)
            except Exception as exc:  # noqa: BLE001 - one bad file does not stop the others
                log.exception("watcher: %s: %s", change.path, exc)
                self.errors.append(f"{change.path}: {exc!r}")

    def _rel(self, path: Path) -> str:
        try:
            return path.relative_to(self._root).as_posix()
        except ValueError:
            return path.as_posix()

    def _record(self, change: _Change) -> None:
        from activity.store import InvalidAct

        path, old, new = change.path, change.old, change.new
        rel = self._rel(path)
        mark = self.world.take_mark(rel)
        if mark is None and change.moved_from is not None:
            mark = self.world.take_mark(self._rel(change.moved_from))
        who: dict[str, Any] = {"actor": "external", "via": "file"}
        if mark is not None:
            who = {"actor": "jah", "via": mark.via}
            if mark.session:
                who["session"] = mark.session

        self.world.bump()
        acts = self._acts(change, rel)
        for fields in acts:
            try:
                self.world.record({**who, **fields})
            except InvalidAct as exc:
                self.errors.append(f"{rel}: {exc.issues}")
                log.warning("watcher: act refused for %s: %s", rel, exc.issues)

        key = str(path)
        if new is None:
            self.baseline.pop(key, None)
        else:
            self.baseline[key] = new
        if change.moved_from is not None:
            self.baseline.pop(str(change.moved_from), None)
        self.world.publish({"type": "file", "path": rel})
        if change.moved_from is not None:
            self.world.publish({"type": "file", "path": self._rel(change.moved_from)})
        if (old is not None and old.item) or (new is not None and new.item):
            self.world.refresh_contexts(old.members if old is not None and old.item else None,
                                        new.members if new is not None and new.item else None)

    def _acts(self, change: _Change, rel: str) -> list[dict]:
        old, new = change.old, change.new
        acts: list[dict] = []
        if change.moved_from is not None and old is not None and new is not None:
            acts.append({"op": "move", "at": new.address, "before": self._rel(change.moved_from), "after": rel})
            if old.hash == new.hash:
                return acts
        if new is None:
            return [{"op": "delete", "at": old.address, "before": rel}]
        if new.page:
            from pages.lib import diff_blocks, page_from_text

            if new.text is None or (old is not None and old.text is None):
                return acts + [{"op": "edit", "at": new.address, "summary": "changed (too large to compare)"}]
            before = page_from_text(old.text, change.path) if old is not None else None
            return acts + diff_blocks(before, page_from_text(new.text, change.path))
        if old is None:
            if change.path.name == INSTANCE_FILE or change.path.suffix in (".yaml", ".yml"):
                from addresses.index import read_yaml

                fields = {k: v for k, v in read_yaml(change.path).items() if k != "id"}
                return acts + [{"op": "create", "at": new.address, "after": json.loads(json.dumps(fields, default=str))}]
            if new.text is None:
                return acts + [{"op": "create", "at": new.address, "summary": "new file"}]
            return acts + [{"op": "create", "at": new.address, "diff": _diff("", new.text, rel)}]
        if old.text is None or new.text is None:
            return acts + [{"op": "edit", "at": new.address, "summary": "changed"}]
        return acts + [{"op": "edit", "at": new.address, "diff": _diff(old.text, new.text, rel)}]


def _diff(before: str, after: str, rel: str) -> str:
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=f"a/{rel}",
        tofile=f"b/{rel}",
    )
    out = []
    for line in lines:
        out.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(out)
