---
name: seo-publish
description: >
  Publish a finished Markdown or MDX SEO article into a Git repository
  (Next.js, Astro, Hugo, Jekyll, Docusaurus) by auto-detecting the content
  folder and frontmatter schema, running SEO and MDX safety checks, creating
  a feature branch, and opening a reviewable Pull Request. Optionally delegates
  to a connected CMS MCP tool when available. Use when user says "publish
  article", "seo publish", "open blog PR", "commit blog post", "ship post to
  GitHub", or "publish to CMS".
user-invocable: true
argument-hint: "[markdown-file] [content-dir]"
license: MIT
metadata:
  author: jeremy665
  original_author: jeremy665
  version: "2.7.1"
  category: seo
---

# SEO Publish

Ship a finished Markdown or MDX article from `seo-content` into a Git-backed blog via Pull Request, or into a connected CMS via MCP. Never pushes directly to `main`, never reads or commits secrets, and always confirms with the user before any remote write.

## Step 0: Check Target Mode

1. **Git Repository PR (default standalone mode):** Run Steps 1 to 4 inside the local repository.
2. **Connected CMS via MCP (optional):** If the user asks to publish to WordPress, Shopify, Webflow, Ghost, Wix, or Framer and a session MCP server exposes a `publish_article` tool (for example a custom CMS MCP or a hosted SEO connector such as The SEO Agent MCP), summarize the target site, title, slug, meta description, and draft vs live status, ask for explicit confirmation, then invoke `publish_article`.

## Step 1: Detect Framework, Content Folder, and Frontmatter Schema

Inspect the repository before writing any file:

| Framework | Detection Signal | Default Dir | Ext | Filename | Key Frontmatter Fields |
| --- | --- | --- | --- | --- | --- |
| **Astro** | `astro.config.*` or `astro` in `package.json` | `src/content/blog` | `.md` | `<slug>` | `title`, `description`, `pubDate`, `heroImage`, `tags`, `draft: false` |
| **Next.js MDX** | `next.config.*` or `next` in `package.json` | `content/blog` | `.mdx` | `<slug>` | `title`, `description`, `date`, `slug`, `image`, `tags` |
| **Hugo** | `hugo.toml`, `config.toml`, or `archetypes/` | `content/posts` | `.md` | `<slug>` | `title`, `description`, `date` (ISO), `slug`, `image`, `tags`, `draft: false` |
| **Jekyll** | `_config.yml` or `_posts/` | `_posts` | `.md` | `YYYY-MM-DD-<slug>` | `layout: "post"`, `title`, `description`, `date`, `image`, `tags` |
| **Docusaurus** | `docusaurus.config.*` or `@docusaurus/core` | `blog` | `.md` | `YYYY-MM-DD-<slug>` | `title`, `description`, `date`, `slug`, `image`, `tags` |
| **Generic** | fallback | `content/blog` | `.md` | `<slug>` | `title`, `description`, `date`, `slug`, `image`, `tags` |

**Always sample 1 to 2 existing posts** in the detected content folder first and adopt their exact field names (`pubDate` vs `publishedAt` vs `date`, `heroImage` vs `coverImage` vs `image`, `description` vs `summary`), date format, extension (`.md` vs `.mdx`), and filename pattern. This prevents Astro Content Collections, Contentlayer, or Velite schema build failures on the PR preview deploy.

## Step 2: Pre-Publish SEO and MDX Checks

Validate and fix before writing:

1. **Slug safety:** Enforce lowercase kebab-case (`^[a-z0-9]+(?:-[a-z0-9]+)*$`). Reject `..`, leading slashes, or spaces.
2. **YAML quoting:** Double-quote frontmatter strings containing colons, quotes, or special characters; collapse multiline meta descriptions onto a single line.
3. **Avoid double H1:** Remove a duplicate leading `# <title>` line when the site layout renders frontmatter `title` as `<h1>`.
4. **MDX safety (`.mdx` targets only):** Outside fenced code blocks and inline backticks, escape bare `<` before digits or spaces (`<30%` -> `&lt;30%`) and convert `<!-- comment -->` to `{/* comment */}`.
5. **Quality checks:** Report title length (target `<= 65` chars), meta description length (target `120-160` chars), word count, internal link count, external citation count, and flag any `TODO`/`TBD` placeholder markers or missing local image paths.

## Step 3: Create Branch and Stage Diff

1. Check `git status --short` and warn if unrelated dirty edits exist.
2. Create a clean feature branch from the default branch: `git checkout -b seo/<slug>`.
3. Write the formatted post file (and copy any local hero image into `public/images/blog/`, `static/images/blog/`, or `assets/images/blog/`).
4. Show the user the exact file path, frontmatter block, SEO check counts, and `git diff --stat`.

## Step 4: Confirm, Push, and Open Pull Request

Wait for explicit user confirmation before pushing. Once confirmed:

1. Commit and push:
   ```bash
   git add "<file-path>"
   git commit -m 'feat(seo): add "<article-title>"'
   git push -u origin "seo/<slug>"
   ```
2. If `gh` CLI is installed and authenticated, open a PR targeting the default branch:
   - **Title:** `SEO: <article-title>` (truncated cleanly at 72 chars)
   - **Body:** Include a compact Markdown table (Title + char count, Meta description + char count, Slug, File path, Word count, Tags), internal/external link counts, and a 3-item preview-build merge checklist.
3. If `gh` is unavailable, print the repository compare URL so the user can open the PR in one click.

## Safety Rules

- Never push directly to `main` or `master`.
- Never ask for, log, or commit tokens, CMS passwords, or `.env` values.
- Never fetch arbitrary unvalidated URLs from within this skill.
