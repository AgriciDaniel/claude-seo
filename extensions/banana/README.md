# Banana Image Generation Extension for Claude SEO

Generate production-ready SEO images using AI: OG/social previews, blog heroes,
product photography, infographics, and more. Powered by Google Gemini via the
banana Creative Director pipeline.

> For general image work outside SEO there is a separate plugin, [Claude Banana](https://github.com/AgriciDaniel/banana-claude).

## Prerequisites

- **Claude SEO**, as a plugin or installed by script
- **Google AI API key** from [aistudio.google.com/apikey](https://aistudio.google.com/apikey), in a project
  with billing enabled. The key is free to create. The images are not: Google has no free tier for its
  image models
- **ImageMagick** and **exiftool** (optional, for conversion and for the AI label)

The bundled Python scripts call the Gemini API directly. No MCP server and no Node.js are needed.

## Installation

```bash
./extensions/banana/install.sh
```

The installer:
1. Checks that Claude SEO is installed
2. Removes the old `nanobanana-mcp` server, but only an entry that an earlier Claude SEO installer wrote,
   and keeps its API key (see [Upgrading](docs/BANANA-SETUP.md#upgrading-from-v300-or-older))
3. Asks for your Google AI API key if none is set, and stores it in `~/.config/claude-seo/banana.json`
4. Script install only: installs the `seo-image-gen` skill, agent, scripts and references

A plugin install already has the skill and the scripts. There you can also set `GOOGLE_AI_API_KEY`
yourself and skip the installer. On Windows, run `setup_key.py`, see
[docs/BANANA-SETUP.md](docs/BANANA-SETUP.md).

## Costs and approval

Every paid call stops first and shows a plan: model, number of images, size, usual price and highest
possible cost. Nothing is sent until you approve that plan in the Claude Code prompt or in your own
terminal window. A batch has one plan for all its images.

Prices, models and sizes are in one table:
[gemini-models.md](../../skills/seo-image-gen/references/gemini-models.md).

## Commands

| Command | What it does |
|---------|-------------|
| `/seo image-gen og <description>` | OG/social preview image (1200x630 feel) |
| `/seo image-gen hero <description>` | Blog hero image (widescreen, dramatic) |
| `/seo image-gen product <description>` | Product photography (clean, white BG) |
| `/seo image-gen infographic <description>` | Infographic visual (vertical, data-heavy) |
| `/seo image-gen custom <description>` | Custom with full Creative Director pipeline |
| `/seo image-gen batch <description> [N]` | Generate N variations (default: 3) |

Check and price a CSV of image requests for free (add `--generate` to make them, after your approval):
```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension banana batch.py --csv requests.csv --model gemini-nano-banana-3
```

## How It Works

Claude acts as a **Creative Director**. It never passes raw text to the API.
Instead, it analyzes your intent, selects the optimal domain mode, and constructs
an optimized prompt using a proven 6-component Reasoning Brief system:

1. **Subject** (30%):Physical specificity and micro-details
2. **Style** (25%):Camera specs, film stock, brand references
3. **Context** (15%):Location, time, weather, supporting elements
4. **Action** (10%):Pose, gesture, movement, state
5. **Composition** (10%):Shot type, framing, focal length
6. **Lighting** (10%):Direction, quality, color temperature

## Post-Generation SEO Checklist

After every generation, Claude provides:
- Alt text suggestion (descriptive, names the subject)
- SEO-friendly file naming convention
- WebP conversion command
- The IPTC label that Google Merchant Center requires on AI-made product images, added and checked
- ImageObject schema snippet
- OG meta tag markup (for social previews)

## Audit Integration

The `seo-image-gen` agent, which you start by name, does this:
- Audits existing OG/social images across the site
- Identifies missing or low-quality images
- Creates a prioritized generation plan with prompt suggestions
- Estimates total cost for the generation plan

The agent never auto-generates images. It produces a plan for your review.

## Uninstallation

```bash
./extensions/banana/uninstall.sh
```

This removes the skill and agent of a script install, and the old `nanobanana-mcp` entry if an earlier
Claude SEO installer wrote it. Your API key stays in `~/.config/claude-seo/banana.json`. Delete that file
if you no longer need it.

## Troubleshooting

See [docs/BANANA-SETUP.md](docs/BANANA-SETUP.md) for detailed setup instructions
and common issues.
