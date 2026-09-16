# -*- coding: utf-8 -*-
"""Own one embedding subprocess, bootstrap over pipes, never discover by port."""
import json
import os
from pathlib import Path
import queue
import secrets
import subprocess
import threading

from embedding_service_client import forget_session, health, register_session
from memory_index import identity


def vector_config(config):
    prefixes = ('embedding_', 'memory_embedding_', 'example_bank_')
    result = {key: value for key, value in config.items() if key.startswith(prefixes)}
    result.update(language=config.get('language', 'en'), memory_vector_auto_rebuild=config.get('memory_vector_auto_rebuild', True))
    # Provider credentials never belong to the embedding service.
    return {key: value for key, value in result.items()
            if not any(part in key.lower() for part in ('key', 'token', 'password', 'secret'))}


class EmbeddingProcess:
    def __init__(self, command, store, config):
        self.config = config
        self.handle = None
        self.vector_config = vector_config(config)
        self.identity = identity(store, config)
        token = secrets.token_urlsafe(32)
        env = {key: value for key, value in os.environ.items()
               if key in {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'VIRTUAL_ENV'}}
        env.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1',
                   MAICA_STATE_DIR=str(store.path.parent),
                   HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', TOKENIZERS_PARALLELISM='false')
        self.process = subprocess.Popen([*command, '--bootstrap-stdin'], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), text=True, encoding='utf-8', close_fds=True)
        replies = queue.Queue(maxsize=1)
        def read_ready():
            line = self.process.stdout.readline(65537)
            replies.put(line)
            # Drain optional library progress output without exposing it to the GUI.
            while self.process.stdout.read(4096):
                pass
        self.reader = threading.Thread(target=read_ready, daemon=True)
        self.reader.start()
        stage = 'bootstrap'
        try:
            payload = {'token': token, 'identity': self.identity, 'config': self.vector_config,
                       'db_path': str(store.path)}
            self.process.stdin.write(json.dumps(payload, ensure_ascii=False) + '\n')
            self.process.stdin.close()
            stage = 'ready-message'
            ready = json.loads(replies.get(timeout=8))
            stage = 'identity'
            if ready.get('identity') != self.identity or not 1 <= ready.get('port', 0) <= 65535:
                raise RuntimeError('Invalid embedding bootstrap')
            self.handle = register_session(config, ready['port'], token, self.identity)
            stage = 'health'
            health(config)
        except Exception:
            self.close()
            raise RuntimeError('Embedding process failed at ' + stage
                               + '; database fallback remains available.') from None

    def matches(self, store, config):
        return (self.process.poll() is None and self.identity == identity(store, config)
                and self.vector_config == vector_config(config))

    def close(self):
        if self.handle is not None:
            forget_session(self.config, self.handle)
            self.handle = None
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
        self.reader.join(timeout=2)
        if self.process.stdin and not self.process.stdin.closed:
            self.process.stdin.close()
        if self.process.stdout and not self.process.stdout.closed:
            self.process.stdout.close()
