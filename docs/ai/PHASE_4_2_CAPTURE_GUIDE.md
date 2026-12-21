# Phase 4.2 — Dataset preparation

The staged capture workspace is ready. Actual photographs and permission confirmations are still pending. The [dataset design](DATASET_DESIGN.md) is the authoritative collection and evaluation policy.

## Capture checklist

Use one physical object for each ID. Choose ordinary possessions with permission, emphasizing similar-looking objects that have meaningful differences. Capture one gallery photograph and at least one independently captured query photograph per object. Two query viewpoints are preferred.

| Category | Item IDs | Count | Suggested variation |
| --- | --- | ---: | --- |
| Backpacks | itm-0001–itm-0006 | 6 | Two similar black backpacks with contrasting zipper colors, plus varied size or straps |
| Water bottles | itm-0007–itm-0010 | 4 | Cap shape, color and metal/plastic |
| Umbrellas | itm-0011–itm-0014 | 4 | Canopy pattern, folded shape and handle |
| Wallets | itm-0015–itm-0017 | 3 | Empty wallet, material and stitching |
| Headphones | itm-0018–itm-0020 | 3 | Headband, earbud form and color |
| Mobile accessories | itm-0021–itm-0023 | 3 | Charger, cable, case or connector |
| Watches | itm-0024–itm-0025 | 2 | Strap color and watch face |
| Books and notebooks | itm-0026–itm-0028 | 3 | Size, cover, binding with no personal notes |
| Keys | itm-0029–itm-0030 | 2 | Keyring and safe accessories, concealing real key cuts |
| **Total** | | **30** | **30 gallery + 30 required query photos, 30 additional query photos preferred** |

## Photograph an item

1. Use a phone camera with normal lighting and visibly sharp subject. Aim for at least 640 pixels on the longest side, preferably a clean full-object view.
2. Take the gallery photograph on a plain background. Take a genuinely new photograph of the same physical item from a different viewpoint, lighting or background. A second new viewpoint is ideal.
3. Avoid identifiable people, addresses, contacts, serial numbers, private contents, reflections and location metadata when capturing. Review each photograph visually. Raw captures remain local and private. Sanitized derivatives and annotation are part of the next validation milestone.
4. Use JPEG or PNG, single-frame images with the existing backend limits (8 MiB per file, 12 million pixels and 6,000 pixels maximum side). If the phone outputs another format, export a JPEG from the device while retaining the intended separate viewpoint. Never rename an incompatible file extension.
5. Give the photos stable names in the staged directory. For example, use the following filenames for the first backpack.

```text
dataset/v01/originals/staged/itm-0001_gallery_01.jpg
dataset/v01/originals/staged/itm-0001_query_01.jpg
dataset/v01/originals/staged/itm-0001_query_02.jpg
```

Use lowercase `.jpg`, `.jpeg` or `.png`. The second query is optional. Do not duplicate the gallery photo, resize it to pretend it is a new shot, or photograph a screen showing the gallery image. Choose actual different physical objects for the 30 IDs. The checker detects byte-identical photos but human review is still needed for near-duplicates, unsafe content and true independent capture.

## Local workspace

From the project root, the existing virtual environment suffices. The first command is safe to repeat and preserves recorded values.

```bash
.venv/bin/python experiments/prepare_dataset.py prepare
```

```text
dataset/v01/
  originals/staged/              Raw personally captured photographs
  originals/supplementary/       Optional separately sourced photographs
  gallery/                       Reserved for sanitized approved gallery
  queries/calibration/           Reserved for partitioned query files
  queries/heldout/
  manifests/capture_plan.csv     30 planned IDs and 90 photo slots
  manifests/capture_manifest.csv Current actual decoded photo inventory
  private_ground_truth/          Reserved for Phase 4.3
  reports/                       Local reports
```

The whole dataset directory is already ignored by Git. Capture plan rows describe planned slots, not evidence that photographs exist. The manifest lists only actual successfully decoded files. No personal information, photos, private manifests or rights records belong in Git.

## Record permission and conditions

Open the local capture plan CSV with a spreadsheet editor and preserve its header and IDs. For each actual photograph, edit the corresponding row only after reviewing it.

| Column | Values or guidance |
| --- | --- |
| rights_status | Set approved only after permission and usage scope are confirmed; pending or rejected otherwise |
| rights_basis | own_capture for personally captured and authorized assets, consented_capture for authorized borrowed possessions/permissions |
| privacy_reviewed | yes after manually reviewing the visible content, no or pending otherwise |
| independent_capture | n/a for gallery, yes for a genuinely separate query capture, no or pending otherwise |
| capture_condition | Brief non-identifying condition such as front view, indoor side view or back view in daylight |

Keep permission evidence locally where necessary, and do not include owner names or exact private locations in this plan. The staged checker requires all of these confirmations and generates a manifest with file hashes, dimensions, format and status. Raw EXIF metadata can still exist until separate sanitization. Passing this checker does not certify rights legally or verify the visible image content automatically.

Supplementary AI-generated or licensed public photos are optional. Keep them under originals/supplementary and a separate local record containing the provenance, license, attribution and permitted use. See [full manifest schema](DATASET_DESIGN.md#field-schema). The staged checker deliberately excludes supplementary assets from the 30-item primary target. No supplementary assets have been obtained for this milestone.

## Run capture validation

```bash
.venv/bin/python experiments/prepare_dataset.py check
```

This checks the known file naming convention and slot assignment, bounded decode, extension/actual format, single-frame size restrictions, duplicate SHA-256 checks, actual rights and capture confirmations. It creates or replaces only the generated local capture manifest, leaving raw photographs and plan unchanged. Terminal output contains aggregate counts and reason codes. Exit 0 means the 30-item capture check passes, 1 indicates incomplete or invalid captures, and 2 indicates workspace or input errors. Low resolution is reported as a recommendation.

The Phase 4.2 capture handoff needs at least 30 galleries and 30 independent query photographs across all 30 planned item IDs, with actual permission and visible-privacy confirmations. A second query per object is preferred. The capture check passing is a preliminary validation. Phase 4.3 still needs annotation, metadata-free derivatives, manual near-duplicate review, item/partition checks, independent descriptions and separate private answers. Do not assign partitions from filenames now.

## Verified preparation status

- The workspace was created with 30 planned physical-item IDs and 90 planned image slots. Actual captured images at setup: 0.
- Existing Pillow 13.0.0 was sufficient. No AI packages or weights were installed.
- Eight isolated unit tests passed, using transient synthetic fixture bytes only, covering preparation retries, empty workspace, accepted metadata and hashes, exact duplicates, unconfirmed review, corrupt/mislabeled/oversized files, unexpected files, symlinks, duplicate extensions and a 30-item/60-photo minimum simulated capture.
- The actual empty dataset check correctly reported INCOMPLETE. The simulated test images are not part of the user's dataset.
