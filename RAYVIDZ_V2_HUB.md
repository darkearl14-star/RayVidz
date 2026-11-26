# RAYVIDZ V2 production hub

RayVidz is the project cockpit and review hub. Codex, Claude, or another trusted producer creates the scenes with native Blender and other local tools. RayVidz stores the source and rendered files, tracks versions and feedback, and keeps its existing project, job, narration, and export services available.

## Native Blender handoff

1. Create a project in the dashboard or use an existing project. The API returns its `project_id`.
2. A trusted agent creates and renders a scene with Blender's native Python API or Blender UI. RayVidz does not generate or execute the uploaded scene script.
3. Upload each `.blend`, `.py`, `.json`, `.md`, `.txt`, `.zip`, `.srt`, `.obj`, `.fbx`, `.glb`, `.gltf`, USD, STL, PLY, Alembic, Collada, texture, video, or audio file to `POST /api/agent/projects/{project_id}/assets` as multipart field `file`. Uploads are limited to 300 MB per file. Supported extensions are checked; source packages remain opaque files and are never unpacked or run.
4. Register one version with `POST /api/agent/projects/{project_id}/deliverables` after upload:

```json
{
  "format": "rayvidz-deliverable",
  "schema_version": "1.0",
  "scene_id": null,
  "agent": "Codex",
  "tool": "Blender 5.2",
  "status": "ready_for_review",
  "description": "Orchard shot with falling apple and narration.",
  "source_asset_ids": ["<uploaded blend or script asset id>"],
  "output_asset_ids": ["<uploaded preview or MP4 asset id>"],
  "audio_asset_ids": ["<uploaded narration or mix asset id>"],
  "metadata": {
    "tags": ["Newton", "orchard", "falling apple"],
    "fps": 30,
    "resolution": "1920x1080",
    "duration_seconds": 4,
    "dependencies": ["<optional asset ids or notes>"]
  }
}
```

The endpoint validates project, scene, and asset ownership, media categories, schema version, and metadata size. `version` and `created_at` are assigned by the server. Versions are immutable records; use another deliverable upload to create the next version. Allowed review states are `draft`, `ready_for_review`, `revision_requested`, and `approved`.

The agent API requires `X-RayVidz-Agent-Token`. When the host is configured for LAN access, API calls also require the normal host access token. `GET /api/agent/tools` lists the endpoints. New native-Blender work uses the upload and deliverable endpoints; manifest compiler endpoints remain available for older projects and are labeled as legacy.

## Review and revisions

- The project workspace previews uploaded images and videos. MP4 previews use the browser's native video player.
- Scene cards can reference project image/video assets and retain editable timing and narration fields.
- Production versions list source, video/image output, and audio files with downloads and status controls. Two versions with video outputs can be played side by side.
- Feedback is saved at `POST /api/agent/projects/{project_id}/reviews` and can point to a project, scene, exact deliverable version, and exact uploaded file. `GET` on the same route returns up to 200 newest notes for the agent to retrieve.
- Change the version state with `PATCH /api/agent/projects/{project_id}/deliverables/{deliverable_id}`. The API will not allow a review note to point to a file outside the selected version.

## Workspaces

- **Dashboard & projects:** recent projects, pending reviews, active jobs, and storage total.
- **Projects:** agent files, previews, scene cards, deliverable versions, feedback, and version comparison.
- **Asset library:** cross-project discovery and filters for file type and project. Search checks file name, project name, and `metadata.tags` on a deliverable that references the asset. Choose a destination project and use **Link file** to reference an existing asset without copying it.
- **Production monitor:** existing queue status, progress, saved job message/error, completed output downloads, and links to the project.
- **Storage & exports:** read-only usage by category/project/job, exact cleanup dry-run file lists, duplicate asset matches, and the existing project export/download tools.
- **GPU sharing:** existing enrollment and approval screen.

## Storage safety

`GET /api/storage/analysis` walks the configured data directory read-only, skips symlinks, reports bytes and file counts by category, project, and job, hashes managed uploaded assets for exact duplicate comparisons, and lists candidate paths. Shared bytes are attributed to their owning project so physical usage is not double-counted. Candidate rules require a matching terminal job: failed/cancelled production render PNG frames directly in its job render folder, or files in that job's temporary workspace. Active jobs are excluded. The dry-run UI only selects and previews candidate groups; there is no deletion endpoint, delete action, or cleanup history in this version.

The scanner does not classify files as disposable from an extension alone. It currently does not know every external Blender cache/dependency convention. Shared project references do not duplicate bytes; deleting an owner project/file is blocked while another project references it, and unlinking is blocked while a scene, retained version, or review note uses it. Do not treat the duplicate-byte estimate as safe cleanup authorization.

## Current boundaries

- RayVidz never automatically executes uploaded `.py`, `.blend`, or `.zip` files. Native Blender rendering is performed explicitly by the trusted agent/operator; the existing worker queue continues to serve its existing supported jobs and is not a general arbitrary Blender-script executor.
- Monitor details come from the existing job database fields. A streaming per-job Blender stdout/stderr log viewer is not yet available.
- Browser previews use the source video directly; RayVidz does not yet create persistent thumbnail files or a per-frame scene scrubber.
- The file library supports cross-project discovery and non-copying references. Tag search is available when a deliverable's `metadata.tags` is supplied by the producer; the UI does not currently edit tags.
- Storage cleanup remains dry-run only, as required. No existing files or projects are modified by the analysis endpoint.
- Existing Kokoro narration, PyAV assembly, project storage, legacy compiler, and job queue remain in the application. The legacy manifest compiler is compatibility functionality, not the new creative direction.

## Verification

The backend API tests use temporary data directories. The frontend build is `npm run build` from `frontend`. The existing full test suite can also run with `python -m pytest -q`; tests that render exports may require the configured FFmpeg/FFprobe executables. Do not point tests or storage scanning at a production data folder unless the intended operation is explicitly read-only.
