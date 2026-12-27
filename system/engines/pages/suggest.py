"""A change to a page that Jah suggests, checked when it is suggested (interface.md §7).

`ready` is called for every `suggest` before it is recorded, so a change that
could never be accepted is refused while the agent can still correct it:

- an `edit` or `delete` of a block: `before` is the block's text now (filled in
  when the agent left it out);
- a placement, an `edit` of the page's `in`: the contexts exist, and each block
  it names is on the page. A block with no id yet, as most of the principal's
  lines are, is named by its range in the body (`:37-72`, as the prompt note
  shows it). The act then keeps the block's words beside the range in `words`,
  and the block gets its id when the principal accepts (`settle`), not before:
  a suggestion writes nothing into a page.
"""

from __future__ import annotations

import re
from typing import Any

from addresses.grammar import BLOCK_ID_RE, Address, parse_address
from pages import lib

RANGE_RE = re.compile(r":?(\d+)-(\d+)")


def ready(act: Any) -> Any:
    """The proposed act, ready to be accepted. Raises ValueError with what to correct.

    Acts on anything but a page's block or `in` come back as they are.
    """
    if not isinstance(act, dict) or act.get("op") not in ("edit", "delete") or not isinstance(act.get("at"), str):
        return act
    try:
        address = parse_address(act["at"])
    except ValueError:
        return act  # validate_act says what is wrong with it
    if not address.target.startswith("page.") or lib._old_layout():
        return act
    if address.field not in (None, "in", "about") or (address.field is None and address.block is None and address.start is None):
        return act
    try:
        page = lib.read_page(lib._page_path(address.target))
    except (LookupError, OSError, ValueError) as exc:
        raise ValueError(f"no page {address.target}: {exc}") from None
    if address.field is not None:
        return _ready_placement(act, address, page)
    return _ready_block(act, address, page)


def _ready_block(act: dict, address: Address, page: lib.Page) -> dict:
    raws = lib._parse_raw(page.body)
    try:
        raw = lib._locate(raws, page.body, address)
    except LookupError as exc:
        raise ValueError(str(exc)) from None
    now = (raw.block.text, lib._own_md(raw, page.body.split("\n")))
    if act.get("before") is None:
        return {**act, "before": raw.block.text}
    if act["before"] not in now:
        raise ValueError(f"before is not the block's text now, which is {raw.block.text!r}")
    return act


def _ready_placement(act: dict, address: Address, page: lib.Page) -> dict:
    if address.field == "about":
        raise ValueError(f"where a page belongs is its `in`: propose an edit at {address.target}#in")
    if act["op"] != "edit":
        raise ValueError("change `in` with an edit")
    now = page.frontmatter.get("in")
    if act.get("before") is not None and act["before"] != now:
        raise ValueError(f"before is not the page's `in` now, which is {now!r}")
    after, words = act.get("after"), {}
    if isinstance(after, list):
        places: dict[Any, Any] = {key: "all" for key in after}
    elif isinstance(after, dict):
        places = after
    else:
        raise ValueError('after is the page\'s whole new `in`: ["project.x"], or {"project.x": ["k3f9", ":37-72"]} for some of its blocks')
    ready_places = {}
    for context, blocks in places.items():
        _known_context(context)
        if blocks == "all":
            ready_places[context] = "all"
            continue
        named = [blocks] if isinstance(blocks, str) else blocks
        if not isinstance(named, list) or not named:
            raise ValueError(f"{context} needs `all` or a list of blocks")
        ready_places[context] = [_named_block(page, ref, words) for ref in named]
    out = {**act, "before": now, "after": after if isinstance(after, list) else ready_places}
    if words:
        out["words"] = words
    return out


def _known_context(context: Any) -> None:
    from addresses.index import resolve_id

    if not isinstance(context, str) or not context.startswith(("project.", "personal.")) or resolve_id(context) is None:
        raise ValueError(f"no context {context!r}: name a project or personal.main by its id")


def _named_block(page: lib.Page, ref: Any, words: dict[str, str]) -> str:
    """The block's id when it has one, else its range as `:start-end`, its words added to `words`."""
    if isinstance(ref, str) and BLOCK_ID_RE.fullmatch(ref.removeprefix("^")):
        if lib.find_block(page, ref.removeprefix("^")) is None:
            raise ValueError(f"no block ^{ref.removeprefix('^')} on {page.id}")
        return ref.removeprefix("^")
    match = RANGE_RE.fullmatch(ref) if isinstance(ref, str) else None
    if match is None:
        raise ValueError(f"name a block by its id (k3f9) or its range in the body (:37-72), not {ref!r}")
    address = Address(page.id, start=int(match[1]), end=int(match[2]))
    try:
        raw = lib._locate(lib._parse_raw(page.body), page.body, address)
    except LookupError as exc:
        raise ValueError(str(exc)) from None
    if raw.block.block_id:
        return raw.block.block_id
    lib.ensure_block_id(page, raw.block.index)  # raises ValueError for a block that cannot carry one
    start, end = lib._span(page.body, raw.block)
    words[f":{start}-{end}"] = raw.block.text
    return f":{start}-{end}"


def settle(page: lib.Page, act: dict) -> tuple[Any, str]:
    """An accepted placement: the `in` to write, and the body in which each block it named by range has an id.

    The page may have changed since the suggestion: a block is found by its
    words, at its range first. Raises ValueError when they are gone, or are
    there more than once elsewhere.
    """
    after, words = act.get("after"), act.get("words")
    if not isinstance(after, dict) or not isinstance(words, dict):
        return after, page.body
    index_of = {ref: _index_by_words(page, ref, text) for ref, text in words.items()}
    body, ids = page.body, {}
    for ref, index in index_of.items():
        body, ids[ref] = lib.ensure_block_id(lib.Page(page.id, page.path, page.frontmatter, body, page.blocks), index)
    return {context: blocks if blocks == "all" else [ids.get(b, b) for b in blocks] for context, blocks in after.items()}, body


def _index_by_words(page: lib.Page, ref: str, text: str) -> int:
    same = [block for block in page.blocks if block.text == text]
    for block in same:
        if f":{lib._span(page.body, block)[0]}-" == ref[: ref.index("-") + 1]:
            return block.index
    if len(same) != 1:
        raise ValueError(f"stale act: {text!r} is {'no longer' if not same else 'more than once'} on the page")
    return same[0].index
