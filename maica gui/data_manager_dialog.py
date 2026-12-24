"""Extracted GUI component; shared window API remains compatible."""
from __future__ import annotations
from pathlib import Path
from typing import Any
from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from gui_options import PROFILE_FIELDS

class DataManagerDialog(QDialog):
    def __init__(self, owner: 'MainWindow') -> None:
        super().__init__(owner)
        self.owner = owner
        self.snapshot: dict[str, Any] = {}
        self.setWindowTitle('MAICA Data Manager')
        self.resize(760, 620)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        self._build_profile_tab()
        self._build_memory_tab()
        self._build_fact_tab()
        self._build_debug_tab()

        button_row = QHBoxLayout()
        refresh = QPushButton('Refresh')
        close = QPushButton('Close')
        refresh.clicked.connect(self.owner.request_data_snapshot)
        close.clicked.connect(self.close)
        button_row.addStretch(1)
        button_row.addWidget(refresh)
        button_row.addWidget(close)
        layout.addLayout(button_row)

    def _build_profile_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        form = QFormLayout()
        self.profile_inputs: dict[str, QLineEdit] = {}
        placeholders = {
            'player_name': 'player',
            'birthday': 'YYYY-MM-DD',
            'location': 'City or region',
            'nicknames': 'comma,separated,names',
            'affection': '200',
        }
        for key in PROFILE_FIELDS:
            field = QLineEdit()
            field.setPlaceholderText(placeholders.get(key, ''))
            self.profile_inputs[key] = field
            form.addRow(key, field)
        layout.addLayout(form)
        save = QPushButton('Save profile')
        save.clicked.connect(self.save_profile)
        layout.addWidget(save)
        layout.addStretch(1)
        self.tabs.addTab(tab, 'Profile')

    def _build_memory_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.memory_list = QListWidget()
        layout.addWidget(self.memory_list, 1)
        self.memory_text = QPlainTextEdit()
        self.memory_text.setPlaceholderText('New memory text')
        self.memory_text.setMaximumHeight(90)
        layout.addWidget(self.memory_text)
        row = QHBoxLayout()
        self.memory_tags = QLineEdit()
        self.memory_tags.setPlaceholderText('tags')
        self.memory_importance = QSpinBox()
        self.memory_importance.setRange(1, 5)
        self.memory_importance.setValue(2)
        add = QPushButton('Add memory')
        delete = QPushButton('Delete selected')
        add.clicked.connect(self.add_memory)
        delete.clicked.connect(self.delete_memory)
        row.addWidget(QLabel('Tags'))
        row.addWidget(self.memory_tags, 1)
        row.addWidget(QLabel('Importance'))
        row.addWidget(self.memory_importance)
        row.addWidget(add)
        row.addWidget(delete)
        layout.addLayout(row)
        self.tabs.addTab(tab, 'Memories')

    def _build_fact_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.fact_list = QListWidget()
        layout.addWidget(self.fact_list, 1)
        self.fact_text = QPlainTextEdit()
        self.fact_text.setPlaceholderText('New fact text')
        self.fact_text.setMaximumHeight(90)
        layout.addWidget(self.fact_text)
        row = QHBoxLayout()
        self.fact_category = QLineEdit()
        self.fact_category.setPlaceholderText('custom')
        self.fact_importance = QSpinBox()
        self.fact_importance.setRange(1, 5)
        self.fact_importance.setValue(2)
        add = QPushButton('Add fact')
        delete = QPushButton('Delete selected')
        add.clicked.connect(self.add_fact)
        delete.clicked.connect(self.delete_fact)
        row.addWidget(QLabel('Category'))
        row.addWidget(self.fact_category, 1)
        row.addWidget(QLabel('Importance'))
        row.addWidget(self.fact_importance)
        row.addWidget(add)
        row.addWidget(delete)
        layout.addLayout(row)
        self.tabs.addTab(tab, 'Facts')

    def _build_debug_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.debug_view = QPlainTextEdit()
        self.debug_view.setReadOnly(True)
        layout.addWidget(self.debug_view, 1)
        export = QPushButton('Export debug JSON')
        export.clicked.connect(self.export_debug)
        layout.addWidget(export)
        summarize = QPushButton('Summarize recent memory')
        summarize.clicked.connect(self.owner.summarize_memory_requested.emit)
        layout.addWidget(summarize)
        data_row = QHBoxLayout()
        export_data = QPushButton('Export user data')
        import_data = QPushButton('Import user data')
        export_data.clicked.connect(self.export_user_data)
        import_data.clicked.connect(self.import_user_data)
        data_row.addWidget(export_data)
        data_row.addWidget(import_data)
        layout.addLayout(data_row)
        self.tabs.addTab(tab, 'Debug')

    def render(self, snapshot: dict[str, Any]) -> None:
        self.snapshot = snapshot
        self._rendered_profile: dict[str, str] = {}
        profile = snapshot.get('profile') if isinstance(snapshot.get('profile'), dict) else {}
        nicknames = snapshot.get('nicknames') if isinstance(snapshot.get('nicknames'), list) else []
        for key, field in self.profile_inputs.items():
            if key == 'nicknames':
                value = ', '.join(str(item) for item in nicknames)
            else:
                value = str(profile.get(key, ''))
            field.setText(value)
            self._rendered_profile[key] = value.strip()
        self._render_memories(snapshot.get('memories') if isinstance(snapshot.get('memories'), list) else [])
        self._render_facts(snapshot.get('facts') if isinstance(snapshot.get('facts'), list) else [])
        self._render_debug(snapshot)

    def _render_memories(self, memories: list[dict[str, Any]]) -> None:
        self.memory_list.clear()
        for memory in memories:
            item = QListWidgetItem(
                f"#{memory.get('id')} [{memory.get('importance')}] {memory.get('text')}  ({memory.get('tags', '')})"
            )
            item.setData(Qt.ItemDataRole.UserRole, int(memory.get('id') or 0))
            self.memory_list.addItem(item)

    def _render_facts(self, facts: list[dict[str, Any]]) -> None:
        self.fact_list.clear()
        for fact in facts:
            item = QListWidgetItem(
                f"#{fact.get('id')} [{fact.get('importance')}] {fact.get('category')}: {fact.get('text')}"
            )
            item.setData(Qt.ItemDataRole.UserRole, int(fact.get('id') or 0))
            self.fact_list.addItem(item)

    def _render_debug(self, snapshot: dict[str, Any]) -> None:
        import json

        public_snapshot = {
            'status': snapshot.get('status', {}),
            'config': snapshot.get('config', {}),
            'counts': {
                'memories': len(snapshot.get('memories') or []),
                'facts': len(snapshot.get('facts') or []),
                'summaries': len(snapshot.get('summaries') or []),
                'events': len(snapshot.get('events') or []),
            },
            'token_usage': snapshot.get('token_usage', {}),
            'recent_events': snapshot.get('events', [])[:8],
            'recent_summaries': snapshot.get('summaries', [])[:5],
        }
        self.debug_view.setPlainText(json.dumps(public_snapshot, ensure_ascii=False, indent=2, default=str))

    def save_profile(self) -> None:
        rendered = getattr(self, '_rendered_profile', {})
        changed = []
        for key, field in self.profile_inputs.items():
            value = field.text().strip()
            if key == 'affection' and not value:
                continue
            if value == rendered.get(key, ''):
                continue
            self.owner.profile_set_requested.emit(key, value)
            rendered[key] = value
            changed.append(key)
        self._rendered_profile = rendered
        if changed:
            self.owner.add_system_message(f'Profile update requested ({", ".join(changed)}).')
        else:
            self.owner.add_system_message('No profile changes to save.')

    def add_memory(self) -> None:
        text = self.memory_text.toPlainText().strip()
        if not text:
            return
        self.owner.memory_add_requested.emit(text, self.memory_tags.text().strip(), self.memory_importance.value())
        self.memory_text.clear()

    def delete_memory(self) -> None:
        item = self.memory_list.currentItem()
        if item is None:
            return
        memory_id = int(item.data(Qt.ItemDataRole.UserRole) or 0)
        if memory_id:
            self.owner.memory_delete_requested.emit(memory_id)

    def add_fact(self) -> None:
        text = self.fact_text.toPlainText().strip()
        if not text:
            return
        category = self.fact_category.text().strip() or 'custom'
        self.owner.fact_add_requested.emit(text, category, self.fact_importance.value())
        self.fact_text.clear()

    def delete_fact(self) -> None:
        item = self.fact_list.currentItem()
        if item is None:
            return
        fact_id = int(item.data(Qt.ItemDataRole.UserRole) or 0)
        if fact_id:
            self.owner.fact_delete_requested.emit(fact_id)

    def export_debug(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, 'Export debug JSON', 'maica_gui_debug.json', 'JSON (*.json)')
        if path:
            self.owner.debug_export_requested.emit(path)

    def export_user_data(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, 'Export user data', 'maica_user_data.zip', 'ZIP (*.zip)')
        if path:
            self.owner.user_data_export_requested.emit(path)

    def import_user_data(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, 'Import user data', '', 'ZIP (*.zip)')
        if not path:
            return
        self.owner.user_data_preview_requested.emit(path)
