# SEO Image Presets

**Contents:** Preset Templates; Creating Custom Presets; Preset Selection Logic

Pre-configured presets for common SEO image use cases. These map to banana's
preset format (see `references/presets.md` for schema details).

## Preset Templates

### og-default:Standard OG/Social Preview

```json
{
  "name": "og-default",
  "description": "Clean, professional OG image for social sharing",
  "colors": ["#FFFFFF", "#F5F5F5"],
  "style": "clean product look",
  "mood": "Professional, clean, trustworthy",
  "lighting": "Bright, even studio lighting with soft shadows",
  "typography": "Modern sans-serif if text needed",
  "default_ratio": "16:9",
  "default_resolution": "1K"
}
```

Afterwards: `magick output.png -resize 1200x630^ -gravity center -extent 1200x630 output-og.webp`

### blog-hero:Widescreen Blog Hero Image

```json
{
  "name": "blog-hero",
  "description": "Dramatic widescreen hero for blog posts",
  "colors": ["contextual"],
  "style": "cinema style",
  "mood": "Dramatic, atmospheric, editorial",
  "lighting": "Golden hour or moody blue hour, directional",
  "typography": "None:image only",
  "default_ratio": "16:9",
  "default_resolution": "2K"
}
```

Afterwards: `magick output.png -quality 85 output-hero.webp`

### product-white:E-commerce Product Shot

```json
{
  "name": "product-white",
  "description": "Clean white background product photography",
  "colors": ["#FFFFFF"],
  "style": "Studio product photography, clean white background, professional catalog shot, high resolution",
  "mood": "Clean, professional, catalog-ready",
  "lighting": "360-degree soft studio lighting, minimal shadows",
  "typography": "None",
  "default_ratio": "4:3",
  "default_resolution": "2K"
}
```

Afterwards: `magick output.png -quality 85 output.webp`

### social-square:Social Media Square

```json
{
  "name": "social-square",
  "description": "1:1 square image for social media platforms",
  "colors": ["brand-contextual"],
  "style": "ui/web style",
  "mood": "Engaging, scroll-stopping, platform-native",
  "lighting": "Bright, even, high-contrast",
  "typography": "Bold sans-serif if text needed, under 25 characters",
  "default_ratio": "1:1",
  "default_resolution": "1K"
}
```

### infographic-vertical:Data-Heavy Infographic

```json
{
  "name": "infographic-vertical",
  "description": "Tall vertical infographic for data visualization",
  "colors": ["brand-contextual", "data-visualization palette"],
  "style": "infographic style",
  "mood": "Informative, structured, authoritative",
  "lighting": "Flat, even, no dramatic shadows",
  "typography": "Clear hierarchy:headline, subheads, body, captions",
  "default_ratio": "2:3",
  "default_resolution": "4K"
}
```

Use thinking: high for better text rendering accuracy.

### favicon-mark:Favicon / App Icon

```json
{
  "name": "favicon-mark",
  "description": "Minimal iconic mark for favicon or app icon",
  "colors": ["2-3 brand colors max"],
  "style": "logo style",
  "mood": "Minimal, recognizable, scalable",
  "lighting": "Flat, no shadows",
  "typography": "Single letter or symbol only",
  "default_ratio": "1:1",
  "default_resolution": "1K"
}
```

Afterwards: `magick output.png -define icon:auto-resize=96,48,32,16 favicon.ico && magick output.png -resize 180x180 apple-touch-icon.png`

## Creating Custom Presets

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension banana presets.py create my-brand --colors "#2563EB,#F8FAFC" --style "clean minimal illustration" --ratio 16:9 --resolution 2K
```

This writes `~/.banana/presets/my-brand.json` (fields: `presets.md`).
Custom presets override SEO defaults when specified.

## Preset Selection Logic

1. If user specifies a use case command (og, hero, product), load the matching preset
2. If user mentions a brand preset name, load from `~/.banana/presets/`
3. Brand presets override SEO presets for colors, mood, and typography
4. SEO presets always provide aspect ratio and resolution defaults
