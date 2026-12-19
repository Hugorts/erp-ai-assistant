FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /opt/assistant
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.txt
COPY --chown=10001:10001 app app
COPY --chown=10001:10001 core core
COPY --chown=10001:10001 database database
COPY --chown=10001:10001 rag rag
COPY --chown=10001:10001 knowledge_base knowledge_base
COPY --chown=10001:10001 knowledge_v3 knowledge_v3
COPY --chown=10001:10001 frontend frontend
RUN mkdir run && chown 10001:10001 run
USER 10001:10001
HEALTHCHECK --interval=5s --timeout=5s --start-period=10s --retries=5 CMD ["python","-c","import json,http.client,socket; c=http.client.HTTPConnection('localhost'); c.sock=socket.socket(socket.AF_UNIX); c.sock.settimeout(4); c.sock.connect('run/api.sock'); c.request('GET','/health'); assert json.load(c.getresponse())['status']=='ok'"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--uds", "/opt/assistant/run/api.sock", "--no-access-log", "--no-proxy-headers", "--limit-concurrency", "32"]
