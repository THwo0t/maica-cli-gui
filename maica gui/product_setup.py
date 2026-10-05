"""Local configuration guidance; never probe providers or open user state."""
from urllib.parse import urlsplit


def connection_hint(config):
    base = str(config.get('api_base') or '').strip()
    try:
        url = urlsplit(base)
    except ValueError:
        return 'Choose a valid chat endpoint in Settings > Model.'
    if url.scheme not in ('http', 'https') or not url.hostname:
        return 'Choose a chat endpoint in Settings > Model.'
    if not str(config.get('model') or '').strip():
        return 'Choose a chat model in Settings > Model.'
    local = url.hostname.lower() in {'localhost', '127.0.0.1', '::1'}
    if not local and not str(config.get('api_key') or '').strip():
        return 'Add your provider key in Settings > Model. It stays out of exports.'
    return ''
