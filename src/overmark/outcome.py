"""How a scene step or a sweep rule ended: the words the page, the API and a notice use.

Kept apart from both, so the settings (which hold the sweep rules) and the scenes (which run a
sweep as a step) share them without importing each other.
"""

DONE = "done"
SKIPPED = "skipped"
FAILED = "failed"
FINAL = (DONE, SKIPPED, FAILED)
