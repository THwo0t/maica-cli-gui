"""The second-cup target of the shared, explicitly started draft recognizer."""
from draft_dictation import DraftDictationController


class TableDictationController(DraftDictationController):
    def attach(self, desk):
        super().attach(desk, desk.thought,
                       identity=lambda: (desk.generation, desk.phase),
                       ready=lambda: desk.phase == 'together', noun='thought', limit=800,
                       discard_signal=desk.discard_dictation_requested)
        desk.changed.connect(self.target_changed)
