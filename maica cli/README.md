# MAICA engine and debugger

The desktop GUI is the primary application. This directory holds the shared
engine, persona, MFocus, MTrigger, language handling, SQLite store and optional
vector service. The CLI is a maintenance/debugging frontend to the same engine.

## Start

From the repository root with the configured project environment:

~~~bash
python "maica cli/maica_cli.py"
~~~

For general setup and private-state paths, read the [product guide](../README.md).
Use config.example.json as the public template. The real config.json and database
are private. A populated database migration requires explicit approval and a
verified backup.

## Dialogue and state

MFocus builds context from the profile, session, time, facts, summaries, memories
and optional examples. English and Chinese reply contexts use separate banks.
The engine validates the final reply before one transactional state commit.

MTrigger uses deterministic rules over the user's own words. Activity source
excerpts remain model context; they do not trigger affection or explicit memory
commands. Negation and complete English words are checked, with a bounded rule
for direct Chinese dismissals. It does not perform general semantic analysis.

## Commands

This list is generated from the CLI's current help text.

~~~text
Commands:
  /help                         Show this help.
  /exit                         Exit.
  /config                       Show current model config.
  /config set <key> <value>     Update config.json.
  /mode                         Show MFocus/MTrigger modes.
  /mode mfocus rule|off         Set MFocus mode.
  /mode mtrigger rule|off       Set MTrigger mode.
  /debug on|off                 Toggle debug output.
  /logs on|off                  Toggle JSONL logs.
  /db reset <password>          Clear local user database after password check.
  /db clear <part> <password>   Clear one part: profile, messages, memories, facts, events.
  /events [limit]               Show recent internal events.
  /dataset import [source_dir]   Import MAICA_ds_basis into style.db.
  /dataset stats                 Show style dataset stats.
  /dataset export [output_dir]   Export logs into reviewable dialogue dataset files.
  /style                         Show style settings.
  /style on|off                  Toggle dataset style retrieval.
  /style stats                   Show style.db stats.
  /style examples <query>        Preview style examples.
  /vector check                  Check optional vector/RAG dependencies and files.
  /vector build                  Build FAISS index for dialogue examples.
  /vector search <text>          Preview vector example retrieval.
  /vector debug <text>           Show response-plan and vector candidate debug.
  /vector on|off                 Toggle vector retrieval in chat.
  /status                       Show MAS-like session status.
  /profile                      Show profile and relationship state.
  /profile setup                Interactive profile initialization.
  /profile fields               Show SFE profile fields.
  /profile unset <key>          Clear one profile field.
  /profile set <key> <value>    Set profile item. Common keys: player_name, birthday, location.
  /nickname                     Show nickname list.
  /nickname add <name>          Add a nickname Monika may use for you.
  /nickname remove <name>       Remove a nickname.
  /nickname clear               Clear nickname list.
  /affection                    Show affection.
  /affection <value|+delta>     Set or adjust affection. Example: /affection 500, /affection +3.
  /remember <text>              Save a long-term memory.
  /memories [query]             List or search memories.
  /facts [query]                List or search stable SFE facts.
  /fact add <text>              Add one stable fact for MFocus.
  /fact edit <id> <text>        Edit one stable fact.
  /fact delete <id>             Delete one stable fact.
  /memory edit <id> <text>      Edit one memory.
  /memory tag <id> <tags>       Set comma-separated memory tags.
  /memory importance <id> <1-5> Set memory importance.
  /memory summarize [turns]     Summarize recent chat into memories.
  /memory vector check          Check memory vector dependencies and files.
  /memory vector build          Build FAISS index for memories.
  /memory vector search <text>  Preview memory vector retrieval.
  /memory vector on|off         Toggle future memory vector retrieval.
  /forget <id>                  Delete one memory by id.
  /forget all --yes             Delete all memories.
  /spire [hint]                 Let Monika proactively start a topic.
                                Without hint, daily and reflective topics are 50/50.
  /reset                        Clear chat history only.

Anything else will be sent as chat input.
~~~

## Optional vector retrieval

Install requirements.txt in the project environment and provide the local
embedding model before building an index. The GUI uses a separate embedding
service process; SQLite remains authoritative for current memory content.

The earlier detailed Chinese reference is preserved in
[historical documentation](../maica%20gui/docs/history/CLI_README_legacy_zh.md).
The [roadmap](../maica%20gui/PRODUCT_ROADMAP.md) lists current work.
