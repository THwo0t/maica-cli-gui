# -*- coding: utf-8 -*-
"""A serialized turn uses a fixed config and its own cancellable API client."""
import copy
from functools import wraps

from client import OpenAICompatibleClient
from runtime_events import TurnCancelled


def isolated_turn(method):
    @wraps(method)
    def run(self, *args, **kwargs):
        with self._turn_lock:
            if self._closing.is_set():
                raise TurnCancelled('Engine is closed')
            turn = copy.copy(self)
            turn.config = copy.deepcopy(self.config)
            turn._owner = self
            turn._pending_usage = []
            turn._data_identity = self.store.database_state()
            if isinstance(self.client, OpenAICompatibleClient):
                turn.client = OpenAICompatibleClient(turn.config)
                turn.client._usage_callback = lambda result: turn._record_usage('context_translation', result)
            def check():
                if self._closing.is_set():
                    raise TurnCancelled('Engine is closing')
                if getattr(turn, '_runtime', None):
                    turn._runtime.check()
            with self.store.mutation_guard(check):
                return method(turn, *args, **kwargs)
    return run
