# Separate small image for the Ragas evaluation, so its packages never clash with the app image.
# These versions were tested together.
FROM python:3.11-slim
RUN pip install --no-cache-dir "ragas==0.2.15" "langchain==0.3.25" "langchain-core==0.3.63" \
    "langchain-community==0.3.24" "langchain-openai==0.3.18" "openai==1.109.1" httpx pandas
ENV PYTHONUNBUFFERED=1 RAGAS_DO_NOT_TRACK=true
WORKDIR /app
