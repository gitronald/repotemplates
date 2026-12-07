"""Links from a repo into cloud-synced folders, made and checked from a record.

A repo commits ``.links.toml`` (:mod:`.record`), naming each folder the way its
drive names it. :mod:`.resolve` finds that folder on this machine,
:mod:`.state` reads what is at each link's path, and :mod:`.run` makes the
missing links and reports on them. Nothing here writes inside a synced folder:
the only writes are the links themselves, the parent directories they sit in,
and the user's setting.
"""
