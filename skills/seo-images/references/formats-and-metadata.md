# Image Formats, Preferred Image and Metadata

> Facts with a date, and the exiftool recipes for `seo-images`. Everything here was checked 2026-12-22.

## Browser support

| Format | Full support, share of users | Note |
|---|---|---|
| WebP | 97.22% | |
| AVIF | 96.58% | |
| JPEG XL | 62.53%, plus 15.2% partial | See below |

Source: the caniuse data files for [WebP](https://caniuse.com/webp), [AVIF](https://caniuse.com/avif)
and [JPEG XL](https://caniuse.com/jpegxl). They change often, so check again before you quote them.

Google Images lists these formats for `src`: "BMP, GIF, JPEG, PNG, WebP, SVG, and AVIF"
([Google Images guide](https://developers.google.com/search/docs/appearance/google-images), 2026-03-02).

## JPEG XL

* Chrome: "Chrome is shipping decoding support for the JPEG XL (.jxl) image format starting from Chrome
  155" ([Chrome blog](https://developer.chrome.com/blog/jpeg-xl-in-chrome), 2026-10-06).
* Firefox 158: "Firefox now supports the JPEG XL image format"
  ([release notes](https://www.firefox.com/en-US/firefox/158.0/releasenotes/), 2026-10-13).
* Safari has partial support since 17.0: no animation and no progressive decoding. Edge has none. Both
  come from caniuse, not from Apple or Microsoft.
* Google Images does not list JPEG XL.

So it can be an extra first source, with a fallback in a format that Google lists:

```html
<picture>
  <source srcset="image.jxl" type="image/jxl">
  <source srcset="image.avif" type="image/avif">
  <img src="image.jpg" alt="Descriptive alt text" width="800" height="600">
</picture>
```

Chrome recommends trying both AVIF and JPEG XL, and expects JPEG XL to help most with high-fidelity or
lossless images. Put the smaller file first. Do not report a missing JPEG XL version as a problem.

## Preferred image

* "You can influence which image gets selected by providing your preferred image through one of the
  following metadata sources": `primaryImageOfPage`, `image` on the main entity (with
  `mainEntity` or `mainEntityOfPage`), and `og:image`
  ([Google Images guide](https://developers.google.com/search/docs/appearance/google-images), 2026-03-02).
* The same guide advises against generic images such as a logo, images with text, and extreme aspect ratios.
* Discover asks for images "At least 1200 px wide" and "Enabled by the max-image-preview:large setting"
  ([Discover guide](https://developers.google.com/search/docs/appearance/google-discover), 2026-12-01).
* For Discover large-image eligibility and editorial filtering, target images with more than 300,000 total pixels (at least 1200 px wide) in a 16:9 aspect ratio, and avoid clickbait, sensationalized, or misleading thumbnails and titles that trigger Discover editorial filters.

## IPTC and XMP metadata

WebP holds EXIF and XMP but no IPTC block, so write the XMP fields for WebP files.

```bash
# Read
exiftool -G1 -IPTC:all -XMP:all -EXIF:ImageDescription image.jpg

# Write creator, credit and copyright
exiftool \
  -IPTC:By-line="Brand Name Photography" -XMP-dc:Creator="Brand Name Photography" \
  -IPTC:Credit="Brand Name" -XMP-photoshop:Credit="Brand Name" \
  -IPTC:CopyrightNotice="Copyright 2026 Brand Name" -XMP-dc:Rights="Copyright 2026 Brand Name" \
  -XMP-dc:Description="Detailed image description" \
  image.jpg

# Find images without a creator
exiftool -if 'not $IPTC:By-line and not $XMP-dc:Creator' -filename *.jpg *.webp *.png
```

exiftool keeps the old file as `image.jpg_original`. With `-overwrite_original` it keeps no copy, so ask
the user before you use that on a folder.

**Licensable badge:** give either `ImageObject` markup with `license` (and `acquireLicensePage`), or IPTC
metadata with Web Statement of Rights (and Licensor URL). The `seo-schema` skill writes the markup.

## `DigitalSourceType` values

| Value | Use for |
|---|---|
| `trainedAlgorithmicMedia` | Fully made with generative AI |
| `compositeWithTrainedAlgorithmicMedia` | A real photo edited with generative AI, such as inpainting |
| `compositeSynthetic` | A composite with at least one synthetic element |
| `algorithmicMedia` | Made by an algorithm without training data |
| `digitalCapture` | A normal photo. Valid in IPTC, but not in Google's list |

* Google reads the first four
  ([image metadata](https://developers.google.com/search/docs/appearance/structured-data/image-license-metadata), 2025-12-10).
* Merchant Center: "All images created using generative AI must contain meta data indicating that the
  image was AI-generated", with the `TrainedAlgorithmicMedia` tag, and "Don't remove embedded metadata
  tags" ([policy](https://support.google.com/merchants/answer/14743464)).
* The written value is the IPTC identifier, which starts with `http://`:
  `http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia`
  ([IPTC list](https://cv.iptc.org/newscodes/digitalsourcetype/)). Labels with `https://` from older
  versions of this plugin are still recognised, so nobody has to label an image twice.
* AI-written product titles and descriptions need the `structured_title` and `structured_description`
  attributes in the feed. See `seo-ecommerce`.
* SynthID watermarks and C2PA credentials are other signals. They do not replace the IPTC label.
