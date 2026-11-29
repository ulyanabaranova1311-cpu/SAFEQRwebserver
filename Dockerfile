FROM python:3.12-slim
WORKDIR /app
COPY web/requirements.txt web/requirements.txt
RUN pip install --no-cache-dir -r web/requirements.txt
COPY core ./core
COPY web ./web
ENV PORT=8000
CMD ["python", "-m", "web.server"]
