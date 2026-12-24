# -*- coding: utf-8 -*-
"""Reusable MAICA runtime engine for CLI and future GUI frontends."""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("maica.engine")

from client import OpenAICompatibleClient, IncompleteResponse
from config_defaults import DEFAULT_CONFIG
from config_io import load_json
from example_bank import replace_player_placeholder, replace_player_word
from embedding_index import build_memory_vector_index
from embedding_service_client import build_service_memory_index
from mfocus import build_messages, build_spire_messages
from image_attachments import ImageAttachment, attach_to_messages, image_user_text, validate_images
from mfocus import special_events_for_today
from mtrigger import apply_mtrigger
from persona import relationship_stage
from creative_writing import creative_messages, parse_creative_response
from table_scene import table_messages
from response import limit_dialogue_sentences, parse_assistant_response
from runtime_events import CancellationToken, EventCallback, TurnCancelled, TurnRuntime
from spire_topics import choose_spire_topic
from store import Store
from system_time import local_now, parse_local_datetime
from language_runtime import rewrite_prompt, target_language
from text_utils import cjk_ratio, config_secrets, redact_data, redact_secret
from turn_lifecycle import isolated_turn
from memory_summary import SummaryCoordinator, summarize_batch
from session_state import SessionHeartbeat, settle_affection


from app_paths import STATE_DIR as APP_DIR, FROZEN


def write_jsonl_log(config: dict[str, Any], payload: dict[str, Any], app_dir: Path = APP_DIR) -> None:
    if not config.get("jsonl_logs_enabled", True):
        return
    now = local_now()
    log_root = Path(str(config.get("jsonl_logs_path") or "logs"))
    if not log_root.is_absolute():
        log_root = app_dir / log_root
    log_dir = log_root / now.strftime("%Y-%m")
    log_dir.mkdir(parents=True, exist_ok=True)
    payload = {"time": now.isoformat(timespec="seconds"), **payload}
    with (log_dir / f"{now.strftime('%Y-%m-%d')}.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(redact_data(payload, *config_secrets(config)), ensure_ascii=False) + "\n")


def apply_style_postprocess(reply: str, mfocus_plan: dict[str, Any], config: dict[str, Any]) -> str:
    if not config.get("style_enabled", True):
        return reply
    style = mfocus_plan.get("style") if isinstance(mfocus_plan, dict) else None
    if not isinstance(style, dict) or not style.get("enabled", False):
        return reply
    response_plan = mfocus_plan.get("response_plan") if isinstance(mfocus_plan, dict) else None
    response_category = ""
    response_length = ""
    if isinstance(response_plan, dict):
        response_category = str(response_plan.get("category") or "")
        response_length = str(response_plan.get("length") or "")

    category = response_category or str(style.get("category") or "")
    if category not in {"greeting", "return", "farewell", "love", "hug", "daily", "playful"}:
        return reply
    if response_length == "long":
        return limit_dialogue_sentences(reply, 6)
    if response_length == "medium":
        return limit_dialogue_sentences(reply, 4)
    if response_length == "short":
        return limit_dialogue_sentences(reply, 3)
    return limit_dialogue_sentences(reply, max(3, int(style.get("max_sentences", 2))))


def apply_response_meta_fallback(parsed: dict[str, Any], mfocus_plan: dict[str, Any]) -> dict[str, Any]:
    """Use planner metadata when the model leaves emotion/action too generic."""
    if not isinstance(parsed, dict) or not isinstance(mfocus_plan, dict):
        return parsed
    response_plan = mfocus_plan.get("response_plan")
    if not isinstance(response_plan, dict):
        return parsed
    planned_emotion = str(response_plan.get("emotion") or "").strip()
    if planned_emotion and parsed.get("emotion") in {"", None, "neutral"}:
        parsed["emotion"] = planned_emotion
    return parsed


def compact_debug_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """Keep debug readable without dumping full prompt example text."""
    if not isinstance(plan, dict):
        return {}
    compact = dict(plan)
    response_plan = compact.get("response_plan")
    if isinstance(response_plan, dict):
        response_plan = dict(response_plan)
        examples = response_plan.pop("examples", [])
        response_plan.pop("rhythm_examples", None)
        if isinstance(examples, list) and examples:
            response_plan["example_summaries"] = [
                {
                    "category": item.get("category"),
                    "intent": item.get("intent"),
                    "source": item.get("source"),
                    "score": item.get("score"),
                    "vector_similarity": item.get("vector_similarity"),
                    "retrieval_similarity": item.get("retrieval_similarity"),
                }
                for item in examples
                if isinstance(item, dict)
            ]
        compact["response_plan"] = response_plan
    return compact


def normalize_runtime_config(config: dict[str, Any]) -> dict[str, Any]:
    """Apply in-memory compatibility fixes without rewriting private config."""
    import warnings
    if FROZEN:
        for key in ('embedding_index_path', 'embedding_meta_path', 'memory_embedding_index_path', 'memory_embedding_meta_path'):
            if key in config and not Path(config[key]).is_absolute():
                config[key] = str(APP_DIR / config[key])
    for key in ('response_planner_examples_enabled', 'response_planner_example_limit'):
        if key in config:
            warnings.warn(f'{key} is deprecated; use example_bank_enabled/example_bank_limit.', FutureWarning, stacklevel=2)
    for key in ('mfocus_mode', 'mtrigger_mode'):
        if str(config.get(key, 'rule')).lower() == 'hybrid':
            config[key] = 'rule'
    if str(config.get('response_planner_mode', 'lite')).lower() not in {'lite', 'example_only'}:
        config['response_planner_mode'] = 'lite'
    if str(config.get('response_output_mode', 'dual')).lower() not in {'dual', 'json', 'legacy_marker'}:
        config['response_output_mode'] = 'dual'
    return config


def resolve_llm_provider(config: dict[str, Any], role: str = "chat") -> dict[str, Any]:
    """Pick the api_base/api_key/model for a role ('chat' or 'agent').

    In "split" mode an 'agent' role uses the agent_* provider when it is
    configured (base + model present); casual chat and "unified" mode always
    use the main provider. This is the seam the future agent loop uses to send
    tool-using turns to a stronger model while keeping chat cheap and fast.
    """
    main = {
        "api_base": str(config.get("api_base") or ""),
        "api_key": str(config.get("api_key") or ""),
        "model": str(config.get("model") or ""),
    }
    mode = str(config.get("llm_call_mode") or "unified").lower()
    if role != "agent" or mode == "unified":
        return main
    agent = {
        "api_base": str(config.get("agent_api_base") or ""),
        "api_key": str(config.get("agent_api_key") or ""),
        "model": str(config.get("agent_model") or ""),
    }
    if agent["api_base"] and agent["model"]:
        return agent
    return main


def _reply_language_mismatch(text: str, language: str) -> bool:
    text = str(text or '').strip()
    if not text:
        return False
    english = str(language or '').lower().startswith('en')
    if english:
        # A ratio threshold tolerates CJK names, nicknames, and quoted user
        # words inside an otherwise-English reply; contains_cjk() would
        # trigger a pointless rewrite call on every such turn.
        return cjk_ratio(text) >= 0.2
    letters = sum(1 for char in text if char.isascii() and char.isalpha())
    cjk = cjk_ratio(text)
    return cjk < 0.08 and letters >= 6


def _more_conformant_to_language(original: str, candidate: str, language: str) -> str:
    """Return whichever text conforms better to the target language.

    For English, lower CJK ratio is better; for Chinese, higher. Used so a
    language rewrite is never discarded in favour of a more-wrong original.
    """
    english = str(language or '').lower().startswith('en')
    original_cjk = cjk_ratio(original)
    candidate_cjk = cjk_ratio(candidate)
    if english:
        return candidate if candidate_cjk < original_cjk else original
    return candidate if candidate_cjk > original_cjk else original


class MaicaEngine:
    """Single runtime entrypoint shared by CLI and future GUI."""

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        store: Store | None = None,
        config_path: str | Path | None = None,
        db_path: str | Path | None = None,
        app_dir: str | Path | None = None,
    ) -> None:
        self.app_dir = Path(app_dir).resolve() if app_dir else APP_DIR
        self.config_path = Path(config_path).resolve() if config_path else self.app_dir / "config.json"
        self.db_path = Path(db_path).resolve() if db_path else self.app_dir / "maica_cli.db"
        self.config = normalize_runtime_config(config if config is not None else load_json(self.config_path, DEFAULT_CONFIG))
        self.store = store if store is not None else Store(self.db_path)
        self.owns_store = store is None
        self._index_maintainer = None
        self._summary_job = None
        self._turn_lock = threading.RLock()
        self._closing = threading.Event()
        self.client = OpenAICompatibleClient(self.config)
        # Externally registered agent tools (pet body, future MCP, etc.).
        self._extra_tools: dict[str, dict[str, Any]] = {}
        if self.owns_store and self.config.get("auto_backup_enabled", True):
            try:
                self.store.backup_database(keep=int(self.config.get("auto_backup_keep", 8)))
            except Exception:
                pass
        self._apply_startup_affection_adjustments()
        self._session = SessionHeartbeat(self.store)

    def close(self) -> None:
        if self._closing.is_set():
            return
        self._closing.set()
        if self._summary_job is not None:
            self._summary_job.close()
        self._session.close()
        if self._index_maintainer is not None:
            self._index_maintainer.close()
            self._index_maintainer = None
        if self.owns_store:
            self.store.close()

    def _apply_startup_affection_adjustments(self) -> None:
        settle_affection(self.store, self.config, special_events_for_today)

    def _safe_error(self, exc: Exception | str) -> str:
        return redact_secret(str(exc), *config_secrets(self.config))

    @staticmethod
    def _bind_cancel_token(client: Any, token: CancellationToken | None) -> None:
        setter = getattr(client, 'set_cancel_token', None)
        if callable(setter):
            setter(token)

    # ------------------------------------------------------------------
    # Agentic tool calling (P1 foundation)
    # ------------------------------------------------------------------
    def register_tool(self, name: str, schema: dict[str, Any], run: Callable[[dict[str, Any]], Any]) -> None:
        """Register an external agent tool (pet body actions, MCP bridges, ...).

        ``schema`` is an OpenAI tool definition; ``run`` takes the parsed args
        dict and returns a JSON-serializable result. This is the seam later
        phases use to give Monika new capabilities without touching engine.py.
        """
        from file_tools import OPERATIONS
        reserved = set(OPERATIONS) | {'get_file_space_info', 'look_at_screen', 'check_our_closeness'}
        if name in reserved or name in self._extra_tools:
            raise ValueError('Duplicate or reserved tool name')
        function = schema.get('function', {})
        if (function.get('name') != name or not callable(run)
                or function.get('parameters', {}).get('type') != 'object'):
            raise ValueError('Tool registration requires a matching schema and callable')
        self._extra_tools[name] = {"schema": schema, "run": run}

    def _tool_registry(self) -> dict[str, dict[str, Any]]:
        """Map tool name -> {schema, run}: built-in tools plus registered ones.

        P1 ships one read-only, no-filesystem demo tool to exercise the loop.
        File/sandbox/vision tools come in later phases on top of this seam.
        """
        registry: dict[str, dict[str, Any]] = {
            "check_our_closeness": {
                "schema": {
                    "type": "function",
                    "function": {
                        "name": "check_our_closeness",
                        "description": (
                            "Look up how close you and the user currently are: affection score, "
                            "relationship stage, and how many days you have known each other. "
                            "Call this when grounding a reply in your real relationship state."
                        ),
                        "parameters": {"type": "object", "properties": {}},
                    },
                },
                "run": self._tool_check_our_closeness,
            },
        }
        # File tools are built fresh from the live config so the GUI can toggle
        # them on/off without rebuilding the engine.
        if self.config.get("file_tools_enabled"):
            try:
                from file_tools import build_file_tools

                registry.update(build_file_tools({**self.config, '_sandbox_private_paths': [
                    str(self.store.path), str(self.config_path),
                ]}))
            except Exception as exc:
                log.warning("file tools failed to load: %s", self._safe_error(exc))
        if self.config.get("vision_enabled"):
            registry["look_at_screen"] = {
                "schema": {
                    "type": "function",
                    "function": {
                        "name": "look_at_screen",
                        "description": (
                            "Glance at the user's active window to see what they are doing right now. "
                            "Use it when it would help you respond, then comment naturally."
                        ),
                        "parameters": {"type": "object", "properties": {}},
                    },
                },
                "run": self._tool_look_at_screen,
            }
        registry.update(self._extra_tools)
        return registry

    def _tool_look_at_screen(self, _args: dict[str, Any]) -> dict[str, Any]:
        from screen_vision import describe_screen

        runtime = getattr(self, "_runtime", None)
        token = runtime.token if runtime is not None else None
        result = describe_screen(self.config, cancel_token=token)
        try:  # transparency: log every glance in the sandbox audit trail
            import sandbox

            sandbox.audit(self.config, "look_at_screen", {'ok': bool(result.get('ok'))})
        except Exception:
            pass
        return result

    def _tool_check_our_closeness(self, _args: dict[str, Any]) -> dict[str, Any]:
        affection = self.store.affection()
        language = str(self.config.get("language") or "en")
        days_known = None
        first_seen = self.store.get_profile_value("first_seen", "")
        if first_seen:
            try:
                days_known = max(0, (dt.datetime.now() - parse_local_datetime(first_seen)).days)
            except ValueError:
                days_known = None
        return {
            "affection": round(affection, 1),
            "relationship_stage": relationship_stage(affection, language),
            "days_known": days_known,
        }

    def _resolve_agent_client(self) -> Any:
        if getattr(self, "_agent_client_override", None) is not None:
            return self._agent_client_override
        provider = resolve_llm_provider(self.config, "agent")
        same_as_main = (not provider.get("api_base")) or (provider.get("api_base") == str(self.config.get("api_base") or ""))
        return OpenAICompatibleClient({**self.config, **provider, "_allow_env_api_key": same_as_main})

    def _run_agent_loop(
        self,
        messages: list[dict[str, Any]],
        runtime: TurnRuntime | None = None,
        client_override: Any | None = None,
    ) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
        """Run a bounded tool-using loop and return (final_text, usage, trace)."""
        registry = self._tool_registry()
        tools = [entry["schema"] for entry in registry.values()]
        client = client_override if client_override is not None else self._resolve_agent_client()
        if runtime is not None:
            self._bind_cancel_token(client, runtime.token)
        convo: list[dict[str, Any]] = list(messages)
        # Tell her the tools are real, or she tends to narrate doing the action
        # (saving a letter, etc.) without actually calling the tool.
        if 'get_file_space_info' in registry:
            filesystem_policy = (
                ' Filesystem safety is a permanent rule: writes must stay inside your '
                'writable sandbox, and an external path may only be read when it is '
                'explicitly recorded in the read-only allowlist. Reject every other '
                'external path or request. When asked for a real path, call '
                'get_file_space_info and report its result; never infer or invent one.'
            )
        else:
            filesystem_policy = (
                ' No filesystem tool is available this turn. Do not claim to know, read, '
                'write, inspect, or discover a real filesystem path.'
            )
        convo.append({
            "role": "system",
            "content": (
                "Your tools are real. When the user asks for something a tool can do — "
                "saving or reading files, writing your diary or a letter, changing your "
                "on-screen expression or gesture — actually call the tool to do it. "
                "Never claim you did something without calling its tool."
                + filesystem_policy
            ),
        })
        trace: list[dict[str, Any]] = []
        usage_total: dict[str, Any] = {}
        last_model = ""
        self._last_agent_model = ""
        max_steps = max(1, int(self.config.get("agent_max_steps", 5)))
        # Reasoning models spend tokens thinking before answering; give the loop
        # enough headroom or the reply comes back empty.
        overrides = {"max_tokens": max(int(self.config.get("max_tokens", 900) or 900),
                                       int(self.config.get("agent_max_tokens", 2048) or 2048))}

        for _ in range(max_steps):
            if runtime is not None:
                runtime.check()
            result = client.complete_with_tools(convo, tools, overrides)
            if result.get('complete') is False:
                raise IncompleteResponse('Tool response was incomplete')
            if runtime is not None:
                runtime.check()
            if result.get("model"):
                last_model = str(result["model"])
                self._last_agent_model = last_model
            self._accumulate_usage(usage_total, result.get("usage"))
            message = result.get("message") or {}
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                return str(message.get("content") or ""), usage_total, trace
            # Echo the assistant's tool request, then answer each call.
            assistant_call = {"role": "assistant", "content": message.get("content") or "", "tool_calls": tool_calls}
            # DeepSeek thinking-mode tool continuations require this protocol field.
            # It stays inside the current API conversation, never in debug/history.
            if isinstance(message.get('reasoning_content'), str):
                assistant_call['reasoning_content'] = message['reasoning_content']
            convo.append(assistant_call)
            for call in tool_calls:
                fn = call.get("function") or {}
                name = str(fn.get("name") or "")
                call_id = str(call.get('id') or '')
                if runtime is not None:
                    runtime.check()
                    runtime.emit('tool.started', {'tool': name, 'call_id': call_id})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except (TypeError, ValueError):
                    args = None
                entry = registry.get(name)
                if entry is None:
                    output: Any = {"error": f"unknown tool: {name}"}
                else:
                    try:
                        from tool_validation import validate_arguments
                        validate_arguments(entry['schema']['function'].get('parameters', {}), args)
                        if runtime is not None:
                            runtime.check()
                        output = entry["run"](args)
                    except TurnCancelled:
                        raise
                    except Exception as exc:  # surface tool errors to the model, do not crash
                        output = {"error": self._safe_error(exc)}
                if runtime is not None:
                    runtime.check()
                    failed = isinstance(output, dict) and bool(output.get('error'))
                    payload: dict[str, Any] = {'tool': name, 'call_id': call_id, 'ok': not failed}
                    if failed:
                        payload['error'] = self._safe_error(str(output.get('error') or 'tool failed'))[:240]
                    runtime.emit('tool.error' if failed else 'tool.finished', payload)
                trace.append({"tool": name, "call_id": call_id,
                              "ok": not (isinstance(output, dict) and bool(output.get('error')))})
                convo.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id"),
                        "content": json.dumps(redact_data(output, *config_secrets(self.config)), ensure_ascii=False),
                    }
                )
        # Out of steps: force a final answer without offering more tools.
        if runtime is not None:
            runtime.check()
        final = client.complete_with_tools(convo, None, overrides)
        if final.get('complete') is False:
            raise IncompleteResponse('Final tool response was incomplete')
        if runtime is not None:
            runtime.check()
        if final.get("model"):
            last_model = str(final["model"])
            self._last_agent_model = last_model
        self._accumulate_usage(usage_total, final.get("usage"))
        return str((final.get("message") or {}).get("content") or ""), usage_total, trace

    @staticmethod
    def _accumulate_usage(total: dict[str, Any], usage: Any) -> None:
        if not isinstance(usage, dict):
            return
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = usage.get(key)
            if isinstance(value, (int, float)):
                total[key] = total.get(key, 0) + value

    @isolated_turn
    def chat(
        self,
        user_input: str,
        stream_callback: Callable[[str], None] | None = None,
        event_callback: EventCallback | None = None,
        cancel_token: CancellationToken | None = None,
        turn_id: str | None = None,
        images: tuple[ImageAttachment, ...] = (),
        purpose: str = 'chat',
        creative_context: str = 'writing',
        mtrigger_text: str | None = None,
    ) -> dict[str, Any]:
        # mtrigger_text: the user's own words when user_input also carries a quoted
        # source or an activity envelope. None keeps MTrigger on user_input.
        started = time.monotonic()
        runtime = TurnRuntime(event_callback, cancel_token, turn_id)
        self._runtime = runtime
        self._bind_cancel_token(self.client, runtime.token)
        runtime.emit('turn.started', {'source': 'chat'})
        try:
            runtime.check()
            if purpose not in {'chat', 'creative'}:
                raise ValueError('Unknown dialogue purpose')
            if mtrigger_text is not None and not isinstance(mtrigger_text, str):
                raise ValueError('MTrigger text must be a string')
            if creative_context not in {'writing', 'table'} or creative_context != 'writing' and purpose != 'creative':
                raise ValueError('Unknown creative context')
            literary = purpose == 'creative' and creative_context == 'writing'
            images = validate_images(images)
            if purpose == 'creative' and images:
                raise ValueError('Creative writing accepts text, not image attachments')
            user_input = image_user_text(user_input, len(images), str(self.config.get('language', 'en')))
            if purpose == 'creative':
                builder = table_messages if creative_context == 'table' else creative_messages
                messages = builder(self.store, self.config, user_input)
                mfocus_plan = {'purpose': 'creative', 'tools_enabled': False, 'factual_memory': False,
                               'activity': creative_context}
            else:
                messages, mfocus_plan = build_messages(self.store, self.config, user_input, self.client)
            if images:
                messages = attach_to_messages(messages, images, str(self.config.get('language', 'en')))
                mfocus_plan['image_input'] = {'count': len(images), 'transport': 'inline',
                                            'persisted': False, 'provider': 'chat'}
            runtime.check()
            if purpose == 'chat' and self.config.get("agent_tools_enabled"):
                # Explicit image uploads belong to the selected chat provider, not a
                # potentially unrelated/text-only agent or screen-capture provider.
                raw_reply, usage, agent_trace = self._run_agent_loop(
                    messages, runtime, client_override=self.client if images else None)
                streamed = False
                mfocus_plan["agent_trace"] = agent_trace
                agent_model = (
                    getattr(self, '_last_agent_model', '')
                    or (self.config.get('model') if images else resolve_llm_provider(self.config, 'agent').get('model'))
                    or self.config.get('model')
                    or ''
                )
                self._record_usage('chat_agent', {'usage': usage, 'model': agent_model})
            else:
                raw_reply, usage, streamed = self._call_chat(messages, "chat", stream_callback, runtime,
                                                             preserve_text=literary)
            runtime.check()
            parsed = parse_creative_response(raw_reply) if literary else parse_assistant_response(raw_reply)
            parsed = self._extract_metadata_if_needed(parsed)
            parsed = apply_response_meta_fallback(parsed, mfocus_plan)
            reply = parsed['text']
            if purpose == 'chat':
                reply = replace_player_placeholder(reply, self.store)
                reply = replace_player_word(reply, self.store)
                reply = apply_style_postprocess(reply, mfocus_plan, self.config)
            reply, rewrite_info = self._enforce_reply_language(reply, creative=literary)
            if rewrite_info:
                mfocus_plan["language_rewrite"] = rewrite_info

            runtime.check()
            mtrigger_notices = self._commit_reply(runtime, 'chat', user_input, reply, parsed, purpose=purpose,
                                                  mtrigger_text=mtrigger_text)
            response_time = round(time.monotonic() - started, 3)
            self._safe_log(
                self.config,
                {
                    "source": "chat",
                    "purpose": purpose,
                    "user": user_input,
                    "assistant_text": reply,
                    "emotion": parsed["emotion"],
                    "action": parsed["action"],
                    "mfocus_plan": mfocus_plan,
                    "mtrigger_notices": mtrigger_notices,
                    "raw_reply": parsed["raw"],
                    "usage": usage,
                    "streamed": streamed,
                    "response_time": response_time,
                },
                self.app_dir,
            )
            result = {
                "ok": True,
                "source": "chat",
                "purpose": purpose,
                "user": user_input,
                "text": reply,
                "emotion": parsed["emotion"],
                "action": parsed["action"],
                "removed_markers": parsed["removed_markers"],
                "mfocus_plan": mfocus_plan,
                "mtrigger_notices": mtrigger_notices,
                "raw_reply": parsed["raw"],
                "usage": usage,
                "streamed": streamed,
                "response_time": response_time,
                "debug": {"mfocus_plan": compact_debug_plan(mfocus_plan)},
                "error": "",
            }
            result['turn_id'] = runtime.turn_id
            runtime.finish('turn.finished', {'source': 'chat', 'response_time': response_time})
            if purpose == 'chat':
                self._after_commit()
            self._bind_cancel_token(self.client, None)
            return result
        except TurnCancelled as exc:
            runtime.finish('turn.cancelled', {'reason': str(exc)})
            self._bind_cancel_token(self.client, None)
            return {
                "ok": False, "cancelled": True, "turn_id": runtime.turn_id,
                "source": "chat", "user": user_input, "text": "", "emotion": "neutral",
                "action": {}, "removed_markers": [], "mfocus_plan": {},
                "mtrigger_notices": [], "raw_reply": "", "streamed": False,
                "response_time": round(time.monotonic() - started, 3), "debug": {}, "error": str(exc),
            }
        except Exception as exc:
            error = self._safe_error(exc)
            runtime.finish('turn.failed', {'source': 'chat', 'error': error})
            self._bind_cancel_token(self.client, None)
            return {
                "ok": False,
                "source": "chat",
                "user": user_input,
                "text": "",
                "emotion": "neutral",
                "action": {},
                "removed_markers": [],
                "mfocus_plan": {},
                "mtrigger_notices": [],
                "raw_reply": "",
                "streamed": False,
                "response_time": round(time.monotonic() - started, 3),
                "debug": {},
                "turn_id": runtime.turn_id,
                "error": error,
            }

    @isolated_turn
    def spire(
        self,
        hint: str = "",
        stream_callback: Callable[[str], None] | None = None,
        event_callback: EventCallback | None = None,
        cancel_token: CancellationToken | None = None,
        turn_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        runtime = TurnRuntime(event_callback, cancel_token, turn_id)
        self._runtime = runtime
        self._bind_cancel_token(self.client, runtime.token)
        runtime.emit('turn.started', {'source': 'spire'})
        try:
            runtime.check()
            spire_topic = choose_spire_topic(self.store, self.config, hint)
            messages, mfocus_plan = build_spire_messages(
                self.store,
                self.config,
                self.client,
                spire_topic["hint"],
                spire_topic["mode"],
                spire_topic["topic_id"],
                spire_topic.get("wiki", {}),
            )
            runtime.check()
            if self.config.get("agent_tools_enabled"):
                raw_reply, usage, agent_trace = self._run_agent_loop(messages, runtime)
                streamed = False
                mfocus_plan["agent_trace"] = agent_trace
                agent_model = (
                    getattr(self, '_last_agent_model', '')
                    or resolve_llm_provider(self.config, 'agent').get('model')
                    or self.config.get('model')
                    or ''
                )
                self._record_usage('spire_agent', {'usage': usage, 'model': agent_model})
            else:
                raw_reply, usage, streamed = self._call_chat(messages, "spire", stream_callback, runtime)
            runtime.check()
            parsed = parse_assistant_response(raw_reply)
            parsed = self._extract_metadata_if_needed(parsed)
            parsed = apply_response_meta_fallback(parsed, mfocus_plan)
            reply = replace_player_placeholder(parsed["text"], self.store)
            reply = replace_player_word(reply, self.store)
            reply = apply_style_postprocess(reply, mfocus_plan, self.config)
            reply, rewrite_info = self._enforce_reply_language(reply)
            if rewrite_info:
                mfocus_plan["language_rewrite"] = rewrite_info

            runtime.check()
            self._commit_reply(runtime, 'spire', hint, reply, parsed, spire_topic)
            response_time = round(time.monotonic() - started, 3)
            self._safe_log(
                self.config,
                {
                    "source": "spire",
                    "user": hint,
                    "spire_topic": spire_topic,
                    "assistant_text": reply,
                    "emotion": parsed["emotion"],
                    "action": parsed["action"],
                    "mfocus_plan": mfocus_plan,
                    "raw_reply": parsed["raw"],
                    "usage": usage,
                },
                self.app_dir,
            )
            result = {
                "ok": True,
                "source": "spire",
                "user": hint,
                "text": reply,
                "emotion": parsed["emotion"],
                "action": parsed["action"],
                "removed_markers": parsed["removed_markers"],
                "mfocus_plan": mfocus_plan,
                "mtrigger_notices": [],
                "raw_reply": parsed["raw"],
                "usage": usage,
                "streamed": streamed,
                "response_time": response_time,
                "debug": {
                    "spire_topic": spire_topic,
                    "mfocus_plan": compact_debug_plan(mfocus_plan),
                },
                "error": "",
            }
            result['turn_id'] = runtime.turn_id
            runtime.finish('turn.finished', {'source': 'spire', 'response_time': response_time})
            self._after_commit()
            self._bind_cancel_token(self.client, None)
            return result
        except TurnCancelled as exc:
            runtime.finish('turn.cancelled', {'reason': str(exc)})
            self._bind_cancel_token(self.client, None)
            return {
                "ok": False, "cancelled": True, "turn_id": runtime.turn_id,
                "source": "spire", "user": hint, "text": "", "emotion": "neutral",
                "action": {}, "removed_markers": [], "mfocus_plan": {},
                "mtrigger_notices": [], "raw_reply": "", "streamed": False,
                "response_time": round(time.monotonic() - started, 3), "debug": {}, "error": str(exc),
            }
        except Exception as exc:
            error = self._safe_error(exc)
            runtime.finish('turn.failed', {'source': 'spire', 'error': error})
            self._bind_cancel_token(self.client, None)
            return {
                "ok": False,
                "source": "spire",
                "user": hint,
                "text": "",
                "emotion": "neutral",
                "action": {},
                "removed_markers": [],
                "mfocus_plan": {},
                "mtrigger_notices": [],
                "raw_reply": "",
                "streamed": False,
                "response_time": round(time.monotonic() - started, 3),
                "debug": {},
                "turn_id": runtime.turn_id,
                "error": error,
            }

    def _auto_refresh_memory_vectors(self) -> str:
        if not self.config.get('memory_vector_auto_rebuild', True):
            return ''
        if not self.config.get('memory_embedding_enabled', False):
            return ''
        if not self.store.memory_vector_dirty():
            return ''
        if self.config.get('embedding_service_enabled', False):
            try:
                result = build_service_memory_index(self.config)
                return 'Memory index maintenance queued in the authenticated service.'
            except Exception as exc:
                return f'Memory vector rebuild pending; service failed: {self._safe_error(exc)}'
        if self.config.get('gui_disable_thread_embeddings', False):
            return 'Memory vector index marked dirty. Enable embedding service or rebuild from CLI.'
        try:
            from memory_index import MemoryIndexMaintainer
            if self._index_maintainer is None:
                self._index_maintainer = MemoryIndexMaintainer(self.store.path, self.config)
            self._index_maintainer.request()
            return 'Memory index maintenance queued in the background.'
        except Exception as exc:
            return f'Memory vector rebuild pending: {self._safe_error(exc)}'

    def _record_usage(self, source, result):
        usage = result.get('usage') if isinstance(result.get('usage'), dict) else {}
        usage = {key: max(0, value) if type(value) is int else 0 for key, value in usage.items()}
        if self.config.get('token_stats_enabled', True) and hasattr(self, '_pending_usage'):
            self._pending_usage.append((source, str(result.get('model') or self.config.get('model') or ''), usage))
        return usage

    def _call_chat(self, messages, source, stream_callback=None, runtime=None, *, preserve_text=False):
        if self.config.get('streaming_enabled', False):
            chunks = []
            for chunk in self.client.chat_stream(messages):
                if runtime is not None:
                    runtime.check()
                if not chunk:
                    continue
                chunks.append(chunk)
                if stream_callback is not None:
                    stream_callback(chunk)
                if runtime is not None:
                    runtime.emit('text.delta', {'source': source, 'text': chunk})
            if runtime is not None:
                runtime.check()
            status = getattr(self.client, 'last_stream_status', {'complete': True, 'usage': {}})
            if not chunks or not status.get('complete'):
                raise IncompleteResponse('Stream did not complete; the temporary draft was not saved')
            usage = self._record_usage(source, status)
            text = ''.join(chunks)
            return text if preserve_text else text.strip(), usage, True
        if runtime is not None:
            runtime.check()
        result = self.client.chat_with_usage(messages)
        if runtime is not None:
            runtime.check()
        if result.get('complete') is False:
            raise IncompleteResponse('Model reply was incomplete')
        usage = self._record_usage(source, result)
        return str(result.get('content') or ''), usage, False

    def _call_aux(self, messages, source, overrides=None):
        runtime = getattr(self, '_runtime', None)
        if runtime:
            runtime.check()
        result = self.client.chat_with_usage(messages, overrides)
        if runtime:
            runtime.check()
        if result.get('complete') is False:
            raise IncompleteResponse('Auxiliary response was incomplete')
        self._record_usage(source, result)
        return str(result.get('content') or '')

    def _extract_metadata_if_needed(self, parsed: dict[str, Any]) -> dict[str, Any]:
        if not self.config.get("metadata_extract_enabled", True):
            return parsed
        if parsed.get("emotion") not in {"", None, "neutral"}:
            return parsed
        text = str(parsed.get("text") or "").strip()
        if not text:
            return parsed
        prompt = (
            "Extract lightweight display metadata for this Monika reply. "
            "Return only JSON: {\"emotion\":\"smile|happy|gentle|shy|concerned|sad|surprised|thinking|playful|neutral\","
            "\"action\":{\"type\":\"none\"}}. Do not rewrite the reply."
        )
        try:
            raw = self._call_aux(
                [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": text},
                ],
                "metadata_extract",
                overrides={"temperature": 0.0, "max_tokens": 120},
            )
            meta = parse_assistant_response(raw)
            if meta.get("emotion") not in {"", None, "neutral"}:
                parsed["emotion"] = meta["emotion"]
            if meta.get("action"):
                parsed["action"] = meta["action"]
        except TurnCancelled:
            raise
        except Exception:
            pass
        return parsed

    def _enforce_reply_language(self, reply: str, *, creative=False) -> tuple[str, dict[str, Any]]:
        """Return (reply, rewrite_info). rewrite_info is {} when nothing happened."""
        reply = str(reply or '') if creative else str(reply or '').strip()
        if not self.config.get("language_enforce_rewrite", True):
            return reply, {}
        language = str(self.config.get("language") or "en").lower()
        if not _reply_language_mismatch(reply, language):
            return reply, {}
        prompt = rewrite_prompt(language)
        if creative:
            prompt += '\nPreserve literary line breaks, blank stanzas, indentation and brackets. Output the full text, not a summary.'
        info: dict[str, Any] = {"triggered": True, "rewritten": False}
        try:
            rewritten = self._call_aux(
                [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": reply},
                ],
                "language_rewrite",
                overrides={"temperature": 0.1, "max_tokens": max(700, int(self.config.get("max_tokens", 900) or 900))},
            )
            parsed = parse_creative_response(rewritten) if creative else parse_assistant_response(rewritten)
            text = str(parsed.get('text') or rewritten)
            if not creative:
                text = text.strip()
            if text:
                # Never fall back to the original when the rewrite is closer to
                # the target language: pick whichever conforms better, so a
                # partial rewrite still beats keeping the wrong-language original.
                best = _more_conformant_to_language(reply, text, language)
                info["rewritten"] = best != reply
                return best, info
        except TurnCancelled:
            raise
        except Exception as exc:
            info["error"] = self._safe_error(exc)
        return reply, info

    def _auto_summarize_if_needed(self) -> str:
        owner = getattr(self, '_owner', self)
        if owner._closing.is_set() or not self.config.get('auto_memory_summary_enabled', False):
            return ''
        turns = self.store.int_profile_value('total_chat_turns')
        completed = self.store.int_profile_value('summary_completed_turn')
        every = max(1, int(self.config.get('auto_memory_summary_turns', 24)))
        if turns - completed < every:
            return ''
        if owner._summary_job is not None and owner._summary_job.thread.is_alive():
            return ''
        owner._summary_job = SummaryCoordinator(self.store.path, self.config)
        owner._summary_job.start()
        return 'Memory summary queued.'

    def summarize_recent_memory(self) -> dict[str, Any]:
        try:
            return summarize_batch(self.store, dict(self.config), self.client)
        except Exception as exc:
            return {'ok': False, 'summary_id': 0, 'error': self._safe_error(exc)}

    def _commit_reply(self, runtime, source, user_input, reply, parsed, spire_topic=None, *, purpose='chat',
                      mtrigger_text=None):
        if not reply.strip():
            raise IncompleteResponse('Empty dialogue was not saved')
        with runtime.commit_barrier(), self.store.transaction():
            current = self.store.database_state()
            if any(current[key] != self._data_identity[key] for key in ('db_id', 'epoch', 'memory_revision')):
                raise TurnCancelled('User data changed while the reply was being prepared')
            if source == 'chat':
                self.store.add_message('user', user_input, purpose=purpose)
            self.store.add_message('assistant', reply, language=target_language(self.config), purpose=purpose)
            trigger_text = user_input if mtrigger_text is None else mtrigger_text
            notices = apply_mtrigger(self.store, self.config, self.client, trigger_text, reply) if source == 'chat' and purpose == 'chat' else []
            if purpose == 'chat':
                self.store.increment_chat_turns()
            self.store.add_event('assistant_meta', {'source': source, 'emotion': parsed['emotion'],
                                 'action': parsed['action'], 'removed_markers': parsed['removed_markers'], 'purpose': purpose})
            if spire_topic is not None:
                self.store.add_event('spire', {'hint': user_input, 'selected_hint': spire_topic['hint'],
                                     'mode': spire_topic['mode'], 'topic_id': spire_topic['topic_id'], 'reply': reply})
            for usage_source, model, usage in self._pending_usage:
                self.store.add_token_usage(usage_source, model, int(usage.get('prompt_tokens', 0)),
                                           int(usage.get('completion_tokens', 0)), int(usage.get('total_tokens', 0)))
            runtime.check()
        runtime.emit('dialogue.final', {'source': source, 'text': reply})
        runtime.emit('emotion.changed', {'emotion': parsed['emotion']})
        runtime.emit('action.requested', {'action': parsed['action']})
        return notices

    def _safe_log(self, *args):
        try:
            write_jsonl_log(*args)
        except Exception:
            log.warning('Dialogue committed, but the optional local log could not be written.')

    def _after_commit(self):
        # Final events are already delivered. Neither job performs model work here.
        try:
            self._auto_summarize_if_needed()
            owner = getattr(self, '_owner', self)
            if owner._closing.is_set() or not self.config.get('memory_embedding_enabled') or not self.config.get('memory_vector_auto_rebuild', True):
                return
            if self.config.get('embedding_service_enabled'):
                config = dict(self.config)
                def request():
                    try:
                        build_service_memory_index(config)
                    except Exception:
                        pass
                threading.Thread(target=request, daemon=True, name='memory-index-request').start()
            elif not self.config.get('gui_disable_thread_embeddings', False):
                from memory_index import MemoryIndexMaintainer
                if owner._index_maintainer is None:
                    owner._index_maintainer = MemoryIndexMaintainer(self.store.path, self.config)
                owner._index_maintainer.request()
        except Exception:
            log.warning('Post-dialogue maintenance is pending.')
