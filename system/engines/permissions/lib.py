#!/usr/bin/env python3
"""Permissions: does a change by Jah to this target land as a suggestion?

`requires_approval` is a key any instance or type may carry (`type.base`).
A change by Jah to a target where it is true lands as a `suggest` act,
unless the principal asked for that change in words (`agency.md`). Pages
carry it on their type, so Jah writes in the margin, never in the
principal's sentences, unless asked.

Instances and type packages are found through declarations (`interfaces.lib`, `layout`), on
either layout.

Spec: system/agent/interface.md §7.
"""

from __future__ import annotations

from pathlib import Path


def requires_approval(target: Path) -> bool:
    """True when `requires_approval: true` sits on the instance or along its type chain.

    A list there (as on session instances) names actions, not the content, and
    counts as false. The instance is what sits at `target`: a page (its
    frontmatter), an instance folder or file (its `instance.yaml`), or a
    declared field (its spec); its type chain is read from the registry. A
    path that holds nothing gives False.
    """
    from interfaces.lib import _registry, _root, _type_yaml, describe_instance, type_chain

    info = describe_instance(target)
    if info is None:
        return False
    if info["fields"].get("requires_approval") is True:
        return True
    root = _root()
    registry = _registry(root)
    for key in type_chain(info["type"], registry):
        if _type_yaml(key, root, registry).get("requires_approval") is True:
            return True
    return False
