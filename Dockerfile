FROM python:3.12-slim

WORKDIR /app

RUN apt-get -o Acquire::Retries=5 update && apt-get -o Acquire::Retries=5 install -y --no-install-recommends \
    ca-certificates curl git bash bubblewrap \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

ARG INSTALL_HERMES=false
RUN if [ "$INSTALL_HERMES" = "true" ]; then \
        git clone --depth 1 https://github.com/NousResearch/hermes-agent.git /opt/hermes-agent \
        && pip install --no-cache-dir -e '/opt/hermes-agent[acp]' \
        && hermes --help >/dev/null \
        && python -c 'import acp_adapter'; \
    fi

COPY . .

RUN mkdir -p /data/agent-workspaces /root/.hermes

EXPOSE 8010

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8010"]
