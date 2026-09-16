"""Extracted GUI component; shared window API remains compatible."""

PROFILE_FIELDS = ('player_name', 'birthday', 'location', 'nicknames', 'affection')
LANGUAGE_OPTIONS = ('en', 'zh')
LLM_CALL_MODES = ('split', 'unified')
MODE_OPTIONS = ('rule', 'off')
PLANNER_MODES = ('lite', 'example_only')
RESPONSE_OUTPUT_MODES = ('dual', 'json', 'legacy_marker')
TTS_PROVIDERS = ('auto', 'bailian_cosyvoice', 'windows_sapi', 'system_say', 'off')
TTS_PLAYBACK_BACKENDS = ('auto', 'ffplay', 'mpv', 'paplay', 'aplay', 'afplay', 'powershell', 'pwsh', 'off')
STT_PROVIDERS = ('auto', 'windows_speech', 'bailian_paraformer', 'off')
BACKGROUND_MODES = ('auto', 'day', 'night', 'rain')
AVATAR_BACKENDS = ('png', 'embedded_live2d', 'vtube_studio', 'auto')
EVAL_CATEGORIES = ('greeting', 'return', 'farewell', 'love', 'hug', 'comfort', 'daily', 'memory', 'playful')
