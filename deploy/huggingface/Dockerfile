# Hugging Face Space (Docker SDK) for "Ask the audit": serves the built report and the chat API.
# It runs one exact commit of github.com/sjakubiaksvj/MacGregor-AI; deploy.py writes that commit below.
# Secrets (GROQ_API_KEY, LANGFUSE_*) are Space secrets, never part of the image.
FROM python:3.13-slim

ARG GIT_REF=__GIT_REF__
ARG REPO=https://github.com/sjakubiaksvj/MacGregor-AI

RUN useradd -m -u 1000 user
WORKDIR /home/user/app

# Only the server's packages: the statistics are already in outputs/findings.json and the page is already built.
RUN pip install --no-cache-dir "pydantic==2.14.4" "fastapi==0.165.2" "uvicorn==0.55.0" "openai==3.65.0" "langfuse==5.3.0"

ADD --chown=user ${REPO}/archive/${GIT_REF}.tar.gz /tmp/app.tar.gz
RUN tar -xzf /tmp/app.tar.gz --strip-components=1 -C /home/user/app \
    && rm -rf /tmp/app.tar.gz data/csv \
    && chown -R user:user /home/user/app

USER user
ENV PYTHONUTF8=1 \
    PYTHONUNBUFFERED=1 \
    QA_CHAT_HOST=0.0.0.0 \
    QA_CHAT_PORT=7860 \
    QA_CHAT_PROVIDER=auto \
    QA_PROVIDER_ORDER=local-first \
    QA_TRUST_FORWARDED_FOR=1 \
    QA_FRAME_ANCESTORS=https://huggingface.co \
    QA_LANGFUSE_PUBLIC_TRACES=1 \
    QA_CHAT_DAILY_TOKENS=60000

EXPOSE 7860
CMD ["python", "-m", "src.chat.server"]
