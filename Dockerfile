# The whole tutor in one image: the web app, the API and llama.cpp.
#   docker compose up --build        see docs/CLASSROOM.md

FROM node:22-slim AS ui
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html tsconfig.json tsconfig.node.json vite.config.ts ./
COPY public public
COPY src src
RUN npm run build

FROM python:3.12-slim AS build
# llama.cpp is compiled if there is no ready-made build for this processor.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake git
RUN python -m venv /opt/tutor
COPY backend /src
COPY --from=ui /app/dist /src/stem_tutor/ui
# A portable build: the image may run on an older processor than the one that built it.
RUN CMAKE_ARGS="-DGGML_NATIVE=OFF" /opt/tutor/bin/pip install --no-cache-dir "/src[llm,structures]"

FROM python:3.12-slim
# libgomp: llama.cpp's threads. The others: RDKit's drawings.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 libxrender1 libxext6 libexpat1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 tutor \
    && cd /home/tutor \
    && install -d -o tutor -g tutor .stem-tutor .stem-tutor/models .stem-tutor/data .stem-tutor/data/docs
COPY --from=build /opt/tutor /opt/tutor
ENV PATH=/opt/tutor/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    STEM_TUTOR_HOST=0.0.0.0
# Models and data stay in the default folder, ~/.stem-tutor: setting STEM_TUTOR_MODEL_PATH
# here would override the model chosen with `stem-tutor models --use`.
USER tutor
WORKDIR /home/tutor
VOLUME /home/tutor/.stem-tutor
EXPOSE 8123
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD \
    ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8123/v1/health', timeout=4)"]
ENTRYPOINT ["stem-tutor"]
CMD ["serve"]
