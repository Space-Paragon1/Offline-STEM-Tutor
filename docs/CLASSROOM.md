# Classroom server

Run the tutor on one computer, and students use it from a browser on the same network.
Nothing is installed on their devices, and after setup it needs no internet.

## Set it up

You need [Docker](https://docs.docker.com/get-started/get-docker/) and a copy of the
[repository](https://github.com/Space-Paragon1/Offline-STEM-Tutor).

1. Build and start it. The first time takes several minutes:

    ```bash
    docker compose up -d --build
    ```

2. Download a model. `docker compose exec tutor stem-tutor models` lists them:

    ```bash
    docker compose exec tutor stem-tutor models --download qwen2.5-1.5b --use qwen2.5-1.5b-instruct-q4_k_m.gguf
    ```

3. Put textbooks and notes (PDF, Markdown or text) in `classroom-documents`, then index
   them. Repeat this whenever the files change:

    ```bash
    docker compose exec tutor stem-tutor ingest
    ```

4. Restart, so that the server uses the new model and documents:

    ```bash
    docker compose restart
    ```

Students open `http://<this computer's address>:8123`. Find the address with
`ipconfig` on Windows, `ipconfig getifaddr en0` on a Mac or `hostname -I` on Linux. If it
doesn't open, allow port 8123 in the computer's firewall.

Without Docker, `STEM_TUTOR_CLASSROOM=true stem-tutor serve --host 0.0.0.0` does the same.

## What students can do

| | |
|---|---|
| Ask, practise and see their own progress | Yes |
| Open the teacher's documents | Yes |
| See another student's chats or progress | No |
| Add or remove documents, or change the model | No, only the teacher, from the terminal |
| Run Python, or see how an answer was made | No, both are switched off |

## Before you use it with a class

- **There are no accounts.** A student is a browser, remembered with a cookie. On a shared
  device, the next person sees the last one's chats unless each uses their own profile.
  Clearing cookies starts again from nothing.
- **Use a network you trust, and never the open internet.** Anyone on the network can open
  the site. Traffic isn't encrypted, so someone who controls the network could read it.
- **Whoever runs the server can read everything.** Chats are stored unencrypted in the
  `tutor-data` volume. Tell students, and follow your school's rules about their data.
- **The model answers one question at a time.** Others wait their turn, so expect queues
  with a full class. Exact tools and practice don't wait for it.
- **The model can be wrong.** See its [scores](EVALUATION.md).

## Look after it

```bash
docker compose logs --tail 50        # what went wrong
docker compose down                  # stop, and keep everything
docker compose down --volumes        # stop, and permanently delete the model and all student data
```
