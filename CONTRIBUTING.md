# Contributing to claude-seo

Thanks for your interest in contributing! Here's how to get involved.

## What we accept

Bug fixes with proof, corrections of outdated facts, better tests, clearer text, and support for more platforms.

We do not accept, also when the code is good:

- a new third-party service, data provider or paid API
- affiliate links, referral codes, or links that promote a product, agency or person
- a new brand name in skills, agents, docs or examples
- text that tells the model to recommend something, or that hides anything from the user

## How contributions are used

Every pull request is read line by line as data, and its code is not run on a maintainer's machine. A useful idea is often **rewritten by us instead of merged**, because each instruction line reaches thousands of users. You are then credited with your GitHub login in the changelog and in [CONTRIBUTORS.md](CONTRIBUTORS.md). If you do not want that, say so in the pull request.

Small pull requests with one topic are read first. The pull request template has one box for each kind of thing that needs a separate look.

## Reporting Bugs

Open a [GitHub Issue](https://github.com/AgriciDaniel/claude-seo/issues). Security problems go to a private report instead, see [SECURITY.md](SECURITY.md). A good report has:

- the version of Claude SEO, how you installed it (plugin or script), your OS and Python version
- the exact command, or the script with its arguments
- what happened: the full output, copied as text. Remove keys, tokens and customer names
- what you expected, and why. For a wrong SEO fact: the primary source (Google, the vendor, the standard) and the date you opened it. A blog post about it is not enough
- the smallest input that shows it: a few lines of HTML are better than a URL that can change

An AI-written report is fine when you ran the command yourself and saw the result. Reports that only guess from reading the code are closed when nobody can reproduce them.

## Suggesting Features

Use [GitHub Discussions](https://github.com/AgriciDaniel/claude-seo/discussions). Describe the problem first, then your idea.

## Pull Requests

1. Fork the repository and create a branch (`git checkout -b fix/short-name`)
2. Make one change, with a test that fails without it
3. Run the checks:

   ```bash
   pip install -r requirements.txt pytest ruff
   pytest tests/
   ruff check .
   python3 -I .github/scripts/hidden_unicode.py . .github/scripts/hidden-unicode-allow.txt
   ```

4. Fill in the template, with the output as proof

A fact from outside that can change (a price, limit, date, field name) also needs a row in `data/facts.json`: source, date on the page, the day you checked it and the day to look again. If a user would act on it, add the exact words to `states`; when the fact changes, change the file and the row together.

Every sentence in `skills/`, `agents/` and `extensions/` that quotes Google or speaks of rankings stands word for word in `data/claims.json`. Run `python3 -I .github/scripts/claim_sentences.py` after you change one. It prints what differs. Open the source first, then change the list. A quote of Google also needs its exact words in `data/facts.json`, in `quotes` of the row that names the page and the day you read it. These checks work offline, so they cannot tell whether the page really says it. `python3 -I .github/scripts/claim_sentences.py --online` opens the pages and looks for the words. It needs `pdftotext` for the rater guidelines. Run it before a release and when the weekly facts check turns red.

### Development Setup

#### Option A: Local install

```bash
git clone https://github.com/YOUR_USERNAME/claude-seo.git
cd claude-seo
bash install.sh
```

#### Option B: GitHub Codespaces / VS Code Dev Containers

A `.devcontainer/devcontainer.json` is included so you can develop without any
local setup. Two paths:

- **GitHub Codespaces**: click **Code -> Codespaces -> Create codespace on
  main** on the repo's GitHub page. You get a fully provisioned Python 3.12
  environment with `requirements.txt` installed and Playwright + Chromium
  ready, in about 60 seconds.
- **VS Code Remote Containers**: with the [Dev Containers extension](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers)
  installed, clone the repo locally then run **Dev Containers: Reopen in
  Container** from the command palette.

Both paths use the same image (`mcr.microsoft.com/devcontainers/python:3.12`)
and post-create command (`pip install -r requirements.txt && playwright
install chromium`). No additional setup needed for either.

### Guidelines

- All Python scripts should output JSON for Claude Code to parse
- Shell scripts should use `set -euo pipefail` for safety
- SKILL.md files must stay under 500 lines
- Reference files should be focused and under 200 lines
- Follow kebab-case naming for all directories and files
- Keep dependencies minimal

### Code Style

- Python: Follow PEP 8 conventions. Use `ruff check` or `flake8` for linting before submitting
- Shell: Use `set -euo pipefail` and quote all variables
- Markdown: Keep lines under 120 characters where practical

## Community Extensions

Earlier releases took in extensions from community challenges; [CONTRIBUTORS.md](CONTRIBUTORS.md) has the credits. The rules above apply to extensions too: an extension for a new third-party service or paid API is not accepted. You can publish it in your own repository.

For work on an existing extension:

1. Follow the patterns in this repo. Files under `skills/` and `extensions/` that mirror each other must stay identical (`tests/test_extension_mirrors.py`)
2. Keep SKILL.md under 500 lines and reference files under 200 lines
3. Every script that fetches a user-supplied URL goes through `scripts/url_safety.py`, the one place with the SSRF and DNS rebinding checks. `google_auth.py` handles sign-in only and is no replacement
4. An action that costs money, publishes or deletes goes through `scripts/approval_gate.py`. Do not edit that file and add no flag that skips it
