---
name: ffmpeg-ui-pixel-check
description: Zoom into a screenshot and sample raw RGB pixels with ffmpeg when a colour or corner looks wrong but is hard to judge by eye. Use for UI colour comparisons, clipped edges and corner-radius checks.
---

# Measure the pixels before guessing the CSS

**Trigger:** Two surfaces look "slightly different" in a screenshot, or you cannot tell whether a chip's corner is clipped.

## Lesson

PIL is often unavailable; ffmpeg can both zoom and sample without installing anything.

```sh
# Zoom a region (crop=W:H:X:Y)
ffmpeg -y -loglevel error -i shot.png -vf "crop=600:160:285:190,scale=1200:320" zoom.png

# Read one pixel as three unsigned bytes
ffmpeg -y -loglevel error -i shot.png -vf "crop=1:1:600:160" -f rawvideo -pix_fmt rgb24 row.rgb
od -An -tu1 row.rgb
```

Sample the suspected element, the container and a known-good neighbour. Compare numbers, then inspect the zoom for corner shape and clipping.

## Pitfall

A point that looks like "background" may still be inside a padded row. Take several samples at different x/y before concluding two surfaces match.

## Verify

The sampled values should agree when the styling is right; the zoom should show rounded corners and no shaved chip edge.
