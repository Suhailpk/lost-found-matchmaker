# Phase 3.6 explained

An ItemImage belongs to one found item or one lost report. PostgreSQL keeps that parent immutable and enforces unique positions within each parent. Django saves a validated original under a random key. Hidden EXIF and text may still be present in the private original, which is only delivered as an attachment to the active report owner or staff assigned to the found item's current custody site.

Pillow validates and decodes single-frame JPEG and PNG images with an 8 MiB byte limit, a 12-million-pixel limit and a 6,000-pixel side limit. A sanitized preview reapplies orientation, scales to a 1,600-pixel maximum side, flattens transparency against white and copies the pixels into a fresh JPEG. Assigned staff must review the visible pixels, including any faces, serial numbers and personal details, before approving the current preview token. Photos with sensitive visible content should be kept private or replaced with a safe photo. Visual review is manual. [Pillow image reference](https://pillow.readthedocs.io/en/stable/reference/Image.html)

Public reads serve only the approved derivative of a listed found item held at an active location of an active, catalog-enabled organization. Revocation invalidates the old approval and review token. Every request rechecks the policy and successful reads use `Cache-Control: no-store`.

## Storage and deletion

- `PRIVATE_ITEM_IMAGE_ROOT` defaults to the ignored `backend/private/item-images` directory. In deployment set it to a private durable directory outside static files, proxy aliases, and any public server root. Preserve the application's guarded reads and cache headers when configuring a proxy.
- Owner and assigned-staff deletion commands commit a deletion flag before attempting storage cleanup. Subsequent reads fail once that request commits. A trusted operator can run `python backend/manage.py purge_requested_item_images --limit 100`. It treats an already-missing file as success and keeps failed requests available for retry. Apply retention and dispute-hold policy before initiating removals in production.
- Upload commands own their database transaction and compensate ordinary failures by deleting any new files. A process crash or failed compensation can leave private orphaned bytes. Reconcile the private volume with the database under authorized maintenance. Apply a request body limit when adding an upload endpoint. Preserve the image tables' data and private storage together before a future downgrade.

## Files and verification

| Files | Purpose |
| --- | --- |
| [Inventory models](../../backend/inventory/models.py), [image table migration](../../backend/inventory/migrations/0005_item_images.py), [image guard migration](../../backend/inventory/migrations/0006_protect_item_image_links.py) | Define images, approval and deletion state, unique positions and immutable parents. |
| [Image service](../../backend/inventory/image_services.py), [content validation](../../backend/inventory/image_content.py), [read scopes](../../backend/inventory/image_access.py), [read views](../../backend/inventory/image_views.py) | Store bounded original bytes, prepare and moderate previews, stream authorized images, and revoke or queue deletion. |
| [Cleanup command](../../backend/inventory/management/commands/purge_requested_item_images.py), [tests](../../backend/inventory/test_item_images.py) | Retry removals and verify media access, moderation, concurrency and failure recovery. |

**Verification:** 129 backend tests passed on disposable PostgreSQL 16.16. Django checks, migration consistency, upgrade from Phase 3.5, image-guard reversal and full Phase 3.6 rollback and reapplication passed using synthetic images.
