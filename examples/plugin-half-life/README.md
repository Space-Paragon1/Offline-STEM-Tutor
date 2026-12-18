# stem-tutor-half-life

An example plugin for [Offline STEM Tutor](../../README.md), and a template for
your own. It adds a `half_life` tool for radioactive decay,
N = N₀ · (½)^(t / t½), which answers questions like *"Carbon-14 has a half-life
of 5730 years. How much of 100 g is left after 17190 years?"*.

```bash
pip install -e examples/plugin-half-life
stem-tutor tools --check                     # half_life is listed and passes the checks
stem-tutor tools --call half_life --args '{"initial": 100, "half_life": 5730, "time": 17190}'
stem-tutor ask -s chem "half-life of 8 days, 80 g, after 24 days?"
pytest examples/plugin-half-life
```

Once installed, the tool is available everywhere the tutor's own tools are: in
chat, at `POST /v1/tools/half_life/call`, and to MCP clients through
`stem-tutor mcp`.

## Make your own

1. Copy this folder and rename the package (`src/stem_tutor_half_life`).
2. Write your tool: `name`, `description`, `subjects`, `matches()` and `run()`
   for free-text questions, plus an `args_model` and `invoke()` for typed calls.
3. Register it under the `stem_tutor.tools` entry point group in `pyproject.toml`.
4. Keep `assert_valid_tool()` in your tests.

The full guide is [docs/PLUGINS.md](../../docs/PLUGINS.md).
