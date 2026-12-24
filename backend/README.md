# stem-tutor

The backend of [Offline STEM Tutor](https://github.com/Space-Paragon1/Offline-STEM-Tutor):
an AI tutor for Computer Science, Chemistry, Math and Physics that runs on your own computer.

```bash
pip install "stem-tutor[llm]"
stem-tutor models                          # list models you can download
stem-tutor ask "What is the molar mass of CuSO4·5H2O?"
stem-tutor serve                           # HTTP API on http://127.0.0.1:8123
stem-tutor mcp                             # tools for MCP clients
```

Exact tools (equation balancing, pH, calculus and more) work without a model. Optional extras:
`llm` (llama.cpp), `vector` (semantic search), `structures` (drawing molecules with RDKit).

Documents, models and chats are kept in `~/.stem-tutor`. Change that with
`STEM_TUTOR_DATA_DIR` and `STEM_TUTOR_MODEL_PATH`.

To add a tool as a plugin, see the
[plugin guide](https://github.com/Space-Paragon1/Offline-STEM-Tutor/blob/NASA/docs/PLUGINS.md).
