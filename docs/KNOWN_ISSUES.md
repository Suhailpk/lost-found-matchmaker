# Known Issues & Constraints

## KI-001: Port 6380 Occupied on Development Host
- **Status:** Open (informational)
- **Details:** Port `6380` is currently bound by an existing `fumus_redis` container.
- **Workaround:** Use port `6381` (verified available) when Redis is introduced in a later phase.

## KI-002: Tight Root Disk Space (~12 GB Free)
- **Status:** Monitoring
- **Details:** Root partition (`/`) has ~12 GB free after Phase 2.1 cleanup. Installing heavy ML packages (PyTorch/CLIP) later will require careful disk management or clearing additional caches.

## KI-003: Starter Dependencies Not Yet Installed
- **Status:** Expected in Phase 2.2
- **Details:** `setup.sh` has not been executed yet (`.venv/` and `node_modules/` are intentionally absent prior to initial Git publication).
