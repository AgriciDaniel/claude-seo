# Framework Layouts for SEO Publish

Default content directories, extensions, filename patterns, and common
frontmatter fields when inspecting `origin/<default>` in Step 1. Always sample
1 to 2 existing posts on `origin/<default>` to adopt the repository's actual
field names, date format, extension, filename pattern, and image folder.

| Framework | Detection Signal | Default Dir | Ext | Filename | Key Frontmatter Fields |
| --- | --- | --- | --- | --- | --- |
| **Astro** | `astro.config.*` or `astro` in `package.json` | `src/content/blog` | `.md` | `<slug>` | `title`, `description`, `pubDate`, `heroImage`, `tags`, `draft: false` |
| **Next.js MDX** | `next.config.*` or `next` in `package.json` | `content/blog` | `.mdx` | `<slug>` | `title`, `description`, `date`, `slug`, `image`, `tags` |
| **Hugo** | `hugo.toml`, `config.toml`, or `archetypes/` | `content/posts` | `.md` | `<slug>` | `title`, `description`, `date` (ISO), `slug`, `image`, `tags`, `draft: false` |
| **Jekyll** | `_config.yml` or `_posts/` | `_posts` | `.md` | `YYYY-MM-DD-<slug>` | `layout: "post"`, `title`, `description`, `date`, `image`, `tags` |
| **Docusaurus** | `docusaurus.config.*` or `@docusaurus/core` | `blog` | `.md` | `YYYY-MM-DD-<slug>` | `title`, `description`, `date`, `slug`, `image`, `tags` |
| **Generic** | fallback | `content/blog` | `.md` | `<slug>` | `title`, `description`, `date`, `slug`, `image`, `tags` |

## Common Field and Asset Variants

When sampling existing posts on `origin/<default>`, match the site's exact
conventions for:

- **Date key:** `pubDate`, `publishedAt`, or `date`
- **Hero image key:** `heroImage`, `coverImage`, or `image`
- **Summary key:** `description` or `summary`
- **Image folder:** `public/images/blog/`, `static/images/blog/`, or `assets/images/blog/`
