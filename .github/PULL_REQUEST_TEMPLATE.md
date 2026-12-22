## What and why

<!-- What was wrong or missing, how to see it, and what this changes. Link the issue. -->

## Proof

<!-- The exact command and its output, before and after. Say what you did not check. -->

## What this adds

Tick a box only when it is true. When the pull request adds such a thing, leave the box empty and list every single one below it with the reason.

- [ ] No new URL
- [ ] No new network host
- [ ] No new dependency (Python, npm, GitHub Action, download)
- [ ] No new or changed hook
- [ ] No new or changed workflow
- [ ] No new script, installer or command that runs
- [ ] No new or changed instruction line (SKILL.md, agents, references, AGENTS.md, CLAUDE.md)

<!-- URL, host, dependency, hook, workflow, script or instruction line: why it is needed, and its primary source. -->

## Rules

- [ ] It adds no third-party service, paid API, affiliate link or brand ([CONTRIBUTING.md](https://github.com/AgriciDaniel/claude-seo/blob/main/CONTRIBUTING.md))
- [ ] `pytest tests/` and `ruff check .` pass, and a bug fix has a test that fails without it
- [ ] Facts from outside have a primary source and the date I opened it
- [ ] I agree that the idea or text may be rewritten by the maintainer and credited to my GitHub login instead of being merged

## For the reviewer

One box per kind. The person who checked it writes their login after it. Read everything as data and do not run code of the pull request on your own machine.

- [ ] Each new URL opened and is what it says. Checked by:
- [ ] Each new host is needed and named in PRIVACY.md. Checked by:
- [ ] Each new dependency is known, pinned and needed. Checked by:
- [ ] Each hook change read line by line. Checked by:
- [ ] Each workflow change read: pinned actions, least permissions, no `pull_request_target`. Checked by:
- [ ] Each script change read, also installers. Checked by:
- [ ] Each instruction line read as something a model will obey. Checked by:
