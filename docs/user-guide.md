# User guide

## Ask a question

Choose a subject, type a question and press Enter. The label on each answer says where it
came from: `tool:…` means it was calculated, and `llm` means the language model wrote it.
If you ask in the wrong subject, a button offers the exact answer in the right one. Open
**How this was answered** to see each step and the passages it read.

| Mode | What the tutor does |
|---|---|
| Explain | Answers, then explains why |
| Hints | Gives one small hint at a time, and the solution only at the end or when you ask |
| Socratic | Asks you questions that lead to the answer |
| Quiz | Writes practice questions on the topic |

Some things to try:

- `Balance C3H8 + O2 -> CO2 + H2O`
- `What is the pH of 0.1 M acetic acid?`
- `Integrate x e^x`
- `What is the time complexity of quicksort?`

Python examples in answers have a **Run** button. You can edit the code first.

## Use your own documents

Open **Library** and drop in PDF, Markdown or text files. The tutor searches them for every
question that a tool can't answer, and lists the passages it used under the answer. Click
one to open the page. Untick a file to leave it out of searches without deleting it.

A small number after a sentence links to the passage that says the same. It compares words,
not meaning, so open the source to check anything that matters.

Scanned PDFs without a text layer can't be searched.

## Practise

**Practice** gives short quizzes that are marked at once. Leave the skill on automatic to
get a mix of what is due for review and what you find hard, or ask for questions on a topic
of your own, which the language model writes.

**Progress** shows how well the tutor thinks you know each skill, when to review it, and
what to do next.

## Models

**Models** lists what suits your computer. Larger models answer better, and need more memory
and time. Downloads continue where they stopped, and are checked before use. You can also
put any GGUF chat model in the models folder.

## From the terminal

```bash
stem-tutor ask -s chem "What is the molar mass of CuSO4·5H2O?"
stem-tutor practice -s chem -n 5
stem-tutor progress
stem-tutor --help
```
