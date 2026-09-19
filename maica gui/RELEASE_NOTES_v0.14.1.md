# v0.14.1 - Image messages

## Added
- A compact Image picker with local removable thumbnails; Send submits text and
  images together, including image-only messages. Preparation does not block Qt.
- DeepSeek Flash native vision through OpenAI-compatible Chat Completions inline
  `image_url` parts. No extra SDK or dependency, and no remote file creation.
- Four-image limit with content/dimension/size checks, metadata stripping,
  orientation correction and 2048-pixel JPEG preparation.
- Images go to the configured chat model, including image turns with agent tools;
  text-only turns keep the existing provider routing.
- Current-turn-only image bytes: no originals, paths or Base64 in the database,
  debug, JSONL logs, exports or source repository. Normal response text remains
  subject to existing memory/logging policy. Reattach for later visual follow-ups.
- Provider image-error bodies are never displayed or logged, protecting against
  echoed image bytes or credentials. Existing tool permissions remain unchanged.
- Preserve DeepSeek's returned reasoning protocol field during tool continuations,
  without adding it to user-visible replies, logs or stored chat history.
- Avoid nested Qt shadow/fade effects when displaying the expanding history.

## Compatibility
- No database migration, private configuration edit, or new dependency.
- Supports text and streaming replies, Chinese/English reply-language settings,
  cancellation, PNG/VTS/Live2D avatars and the current Rose Atelier layout.
- JPEG/PNG/GIF/WebP sources; animation is limited to the first frame and transparent
  pixels become white. Maximum source size is 10 MiB, 8192 pixels/side, 24 MP.
- Images are not retained for subsequent turns or after restarting the GUI.
- Non-vision models/providers may reject images; the error is surfaced, not hidden.

## Validation
128 regressions (12 new image tests) and all existing smoke checks passed in a
clean isolated source copy. Packaging validates 188 hash-pinned public resources;
UTF-8/syntax and `git diff --check` pass. Offscreen screenshots at 980x640 and
1280x800 were inspected with four synthetic attachments. GUI tests cover two
successive turns, image-only send, reply language, stream completion, cancellation,
local previews/removal, late preparation, size/format rejection and privacy.
Native Wayland isolated GUI initialization/shutdown passed. The changed-file
sensitive-data audit reported no findings. Physical file-picker/IME, Windows
packaging and real audio/Live2D checks are not claimed by the local results.

Automated coverage uses only generated test images, fake credentials, temporary
databases and mocked providers. Two live calls to the configured official
`deepseek-flash` API correctly identified a synthetic red square, blue circle and
the number 4827: English non-streaming, Chinese streaming (spoken Chinese digits).
No private photos, memories or conversation history were sent in that check.
A third live request confirmed that fabricated previous text history plus a
read-only tool declaration and an image are accepted. It returned a normal image
description, not a tool call; tool-continuation replay is covered by a mock test.
Real audio/Live2D acceptance remains separate
from this image-input feature; Rose Atelier is still in preview.

Official protocol: https://api-docs.deepseek.com/guides/vision/
