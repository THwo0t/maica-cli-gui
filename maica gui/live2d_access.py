"""Exact resource allowlist for the local avatar renderer, not a file browser."""

import json
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInterceptor
from live2d_model import _collect_references, _resolve_reference


class Live2DResourcePolicy:
    def __init__(self, web_root, entry, core=None):
        root = Path(web_root).resolve()
        model = Path(entry).resolve()
        self.files = {model}
        self.scripts = set()
        for item in root.rglob('*'):
            if item.is_file() and not item.is_symlink() and item.resolve().is_relative_to(root):
                resolved = item.resolve()
                self.files.add(resolved)
                if item.suffix == '.js':
                    self.scripts.add(resolved)
        if model.suffix.lower() == '.p2lrt':
            return
        if not core:
            raise ValueError('Cubism Core path is required for .model3.json models')
        core_path = Path(core).expanduser().resolve()
        self.files.add(core_path)
        self.scripts.add(core_path)
        settings = json.loads(model.read_text(encoding='utf-8-sig'))
        for _kind, ref in _collect_references(settings.get('FileReferences')):
            self.files.add(_resolve_reference(model.parent, model.parent, ref))

    def allows(self, url, *, script=False):
        if url.toString() == 'qrc:///qtwebchannel/qwebchannel.js':
            return True
        if not url.isLocalFile() or url.host() or url.hasQuery():
            return False
        path = Path(url.toLocalFile()).absolute()
        # A link replaced after registration must not expand the allowlist.
        if path not in self.files or path.resolve() != path or not path.is_file():
            return False
        return not script or path in self.scripts


class Live2DRequestInterceptor(QWebEngineUrlRequestInterceptor):
    def __init__(self, policy, parent=None):
        super().__init__(parent)
        self.policy = policy

    def interceptRequest(self, info):
        script = info.resourceType().name == 'ResourceTypeScript'
        info.block(not self.policy.allows(info.requestUrl(), script=script))
