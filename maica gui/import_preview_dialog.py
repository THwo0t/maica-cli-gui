# -*- coding: utf-8 -*-
"""Explicit import review without making the main window more crowded."""
import json
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                              QLabel, QLineEdit, QPlainTextEdit, QVBoxLayout)


class ImportPreviewDialog(QDialog):
    def __init__(self, preview: dict, parent=None):
        super().__init__(parent)
        self.preview = preview
        self.setWindowTitle('Import preview')
        self.resize(540, 480)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Validated user data. A verified database backup is required before import.'))
        report = QPlainTextEdit()
        report.setReadOnly(True)
        report.setPlainText(json.dumps({'version': preview.get('version'), 'records': preview.get('tables'),
                                       'merge_preview': preview.get('changes')}, indent=2))
        layout.addWidget(report)
        self.mode = QComboBox()
        self.mode.addItem('Merge: keep existing records and profile values', False)
        self.mode.addItem('Replace: clear current user data and chat history', True)
        layout.addWidget(self.mode)
        self.overwrite_profile = QCheckBox('Allow imported profile values to overwrite current values')
        layout.addWidget(self.overwrite_profile)
        warning = QLabel('Replace clears profile, memories, facts, summaries, events, translations, chat history and maintenance progress. Merge counts above do not apply to replacement.')
        warning.setWordWrap(True)
        layout.addWidget(warning)
        threads = QLabel('Saved return threads merge by identity, keeping local edits. Profile overwrite permits '
                         'imported edits to matching threads; replacement restores only the incoming shelf.')
        threads.setWordWrap(True)
        layout.addWidget(threads)
        self.confirm_replace = QCheckBox('I understand that replacement removes these existing records')
        layout.addWidget(self.confirm_replace)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText('Database reset password (replacement only)')
        layout.addWidget(self.password)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.mode.currentIndexChanged.connect(self._update)
        self.confirm_replace.toggled.connect(self._update)
        self.password.textChanged.connect(self._update)
        self._update()

    def _update(self, *args):
        replace = bool(self.mode.currentData())
        self.password.setEnabled(replace)
        self.confirm_replace.setEnabled(replace)
        self.overwrite_profile.setEnabled(not replace)
        self.ok.setEnabled(not replace or (self.confirm_replace.isChecked() and bool(self.password.text())))

    def options(self) -> dict:
        result = {'fingerprint': self.preview['fingerprint'], 'replace': bool(self.mode.currentData()),
                  'overwrite_profile': self.overwrite_profile.isChecked(),
                  'replacement_confirmed': self.confirm_replace.isChecked(), 'password': self.password.text()}
        self.password.clear()
        return result
