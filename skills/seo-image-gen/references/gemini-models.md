# Gemini Image Models: prices, sizes, limits

> The one home for these facts in this repo. Checked 2026-12-22 against
> [pricing](https://ai.google.dev/gemini-api/docs/pricing),
> [image generation](https://ai.google.dev/gemini-api/docs/image-generation),
> [deprecations](https://ai.google.dev/gemini-api/docs/deprecations) and
> [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits).
> The scripts refuse a model they have no checked price for.

## Models and prices

USD list price of one output image, paid tier. **No image model has a free tier.** A key is free to
create, but its Google project needs billing enabled.

| Model ID | Name | 512 | 1K | 2K | 4K | 8K | Use it for |
|---|---|---|---|---|---|---|---|
| `gemini-nano-banana-3` | Nano Banana 3 | no | $0.0336 | $0.0504 | $0.113 | $0.3402 | Default. Google: "Use Nano Banana 3 for new projects" |
| `gemini-nano-banana-2.1` | Nano Banana 2.1 | no | $0.0336 | $0.0504 | $0.113 | no | Keeping the look of images made with it |
| `gemini-3.1-flash-lite-image` | Nano Banana 2 Lite | no | $0.0336 | no | no | no | Fast drafts |
| `gemini-3-pro-image` | Nano Banana Pro | no | $0.134 | $0.134 | $0.24 | no | Complex instructions, a lot of exact text |
| `gemini-3.1-flash-image` | Nano Banana 2 | $0.045 | $0.067 | $0.101 | $0.151 | no | Deprecated 2026-10-06, no shutdown date. Costs more than Nano Banana 3 |
| `gemini-2.5-flash-image` | Nano Banana | no | $0.039 | no | no | no | Nothing new. Shuts down 2027-03-15 at the earliest |

* Google also bills the input text and image and the thinking. That is why the approval plan shows a
  usual price and a much higher maximum. Tell the user both.
* The Batch API costs half. The bundled `batch.py` does not use it: it sends normal requests one by one.
* Already shut down: every image model ID that ends in `-preview` (2026-06-25 for the 3.x models) and all
  Imagen models. An error that says the model is not found usually means an old ID.

## Rate limits

`gemini-nano-banana-3`, per project: Tier 1 has 100 requests a minute and 1,000 a day, Tier 2 has 1,000
and 15,000. The Free row says "Not supported". Limits of the other models are shown in Google AI Studio.

## Sizes

Write the size with a capital K. 1K at 16:9 on Nano Banana 3 is 1344x756, 2K is 2720x1530 and 4K is
5440x3060. The other models differ by a few pixels, so read the real size from the file.

## Aspect ratios

| Ratio | Use | Models |
|---|---|---|
| `1:1` | Social posts, icons | all |
| `16:9`, `21:9` | Blog heroes, previews, wide banners | all |
| `9:16` | Stories, mobile | all |
| `4:3`, `3:2`, `5:4` | Product shots, photos | all |
| `3:4`, `2:3`, `4:5` | Pins, posters, portraits | all |
| `1:4`, `4:1`, `1:8`, `8:1` | Strips and banners | all except `gemini-3-pro-image` and `gemini-2.5-flash-image` |

## Thinking levels

| Model | Levels | Default |
|---|---|---|
| Nano Banana 3 and 2.1 | `minimal`, `medium`, `high` | `medium` |
| 3.1 Flash Image and 2 Lite | `minimal`, `high` | `minimal` |
| Pro and 2.5 Flash Image | no setting | |

`high` helps with dense layouts and text. 4K and 8K at `high` can take several minutes.

## Transparent backgrounds

Nano Banana 3 makes real transparent PNG files. In the `generateContent` API the field is
`imageConfig.background` (`auto`, `opaque` or `transparent`,
[model page](https://ai.google.dev/gemini-api/docs/models/gemini-nano-banana-3)). The default `auto`
decides from the prompt. `generate.py` does not send the field, so:

1. Use `gemini-nano-banana-3`, describe only the subject and add "isolated on a transparent background".
   Do not mention a white or solid background or a checkerboard.
2. Check the result: `magick FILE -alpha on -channel A -separate -format "%[fx:minima]" info:`. The answer
   1 means the image is opaque.
3. Opaque, or another model: use the green screen recipe in `post-processing.md`.

## Output files

* The scripts save the format Google returns: usually JPEG for an opaque Nano Banana 3 image, PNG for a
  transparent one. Use the path they print and never assume `.png`.
* Every image carries an invisible SynthID watermark. This does not replace the IPTC label, see step 3 of
  the checklist in the skill.

## When there is no image

| Reason in the error | Meaning | Next step |
|---|---|---|
| `IMAGE_SAFETY`, `SAFETY` | The safety filter blocked it | Rephrase, see `prompt-adaptation-safety.md` |
| `PROHIBITED_CONTENT` | Not allowed | Stop, tell the user |
| `RECITATION` | Too close to existing content | Make the prompt more original |

A new try is a new paid request and needs a new approval.
