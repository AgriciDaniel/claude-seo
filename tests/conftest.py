"""Keeps the suite independent of the developer's own claude-seo setup.

Removed before pytest imports any test module:

- CLAUDE_SEO_PROFILE_DIR: a rejected value would otherwise stop the import
  of google_auth and abort collection, and the installer tests in
  test_matomo_report.py expect the default directory.
- CLAUDE_SEO_DATA_DIR: the runtime gives it precedence over
  CLAUDE_PLUGIN_DATA, so the runtime tests, which point CLAUDE_PLUGIN_DATA
  at a temporary directory, would otherwise set up, replace and remove the
  developer's real runtime.
"""

import os

os.environ.pop("CLAUDE_SEO_PROFILE_DIR", None)
os.environ.pop("CLAUDE_SEO_DATA_DIR", None)
