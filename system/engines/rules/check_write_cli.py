#!/usr/bin/env python3
"""Advisory check before writing to a path — warns on L4+ without pre_approval checkpoint, on
type-system work without a coherence review, and on a target where `requires_approval` is true."""

from __future__ import annotations

import argparse
import sys

import layout
from rules.check_write import (
    advisory_message,
    approval_advisory,
    classify_write_level,
    has_pre_approval_checkpoint,
    has_type_coherence_review,
    target_requires_approval,
    type_coherence_advisory,
)
from rules.lib import resolve_session


def main() -> int:
    parser = argparse.ArgumentParser(description="Advisory write-level check for Jah sessions.")
    parser.add_argument(
        "session_path",
        help="the session folder: from the Jah root (users/<id>/…), from the principal root, or absolute",
    )
    parser.add_argument(
        "--target",
        required=True,
        help="Write target: from the Jah root (users/…, system/…), from the principal root, or absolute",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when any advisory applies (an L4+ write without a pre_approval checkpoint, "
        "type-system work without a coherence review, a target that requires approval; for CI opt-in)",
    )
    args = parser.parse_args()

    try:
        session_path = resolve_session(args.session_path).path
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    level = classify_write_level(args.target, session_path)
    trace_path = layout.field_path(session_path, "trace") or session_path / "trace.md"
    trace_text = trace_path.read_text(encoding="utf-8") if trace_path.is_file() else ""
    has_checkpoint = has_pre_approval_checkpoint(trace_text)
    has_review = has_type_coherence_review(trace_text, args.target)
    requires = target_requires_approval(args.target)

    print(f"target: {args.target}")
    print(f"level: {level}")
    print(f"pre_approval_checkpoint: {'yes' if has_checkpoint else 'no'}")
    print(f"type_coherence_review: {'yes' if has_review else 'no'}")
    print(f"requires_approval: {'yes' if requires else 'no'}")

    warnings: list[str] = []
    approval_warning = advisory_message(level, args.target, has_checkpoint)
    if approval_warning:
        warnings.append(approval_warning)
    coherence_warning = type_coherence_advisory(args.target, has_review)
    if coherence_warning:
        warnings.append(coherence_warning)
    suggestion_warning = approval_advisory(args.target, requires)
    if suggestion_warning:
        warnings.append(suggestion_warning)

    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)

    if warnings:
        return 1 if args.strict else 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
