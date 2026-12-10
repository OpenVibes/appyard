FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 APPYARD_DATA=/data
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
RUN pip install --no-cache-dir "fastapi>=0.115" "uvicorn[standard]>=0.30" "pydantic>=2.7" "python-multipart>=0.0.9" \
      "pillow>=10" "androguard>=4.1" "resvg-py>=0.1" "segno>=1.6" "mcp<2" "pytest>=8" "httpx>=0.27"
COPY appyard ./appyard
COPY tests ./tests
RUN pip install --no-cache-dir --no-deps . \
 && useradd --uid 1000 --create-home appyard \
 && mkdir -p /data && chown appyard /data
USER appyard
EXPOSE 8860
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/api/v1/health' % os.environ.get('APPYARD_PORT','8860'))"
CMD ["appyard", "serve"]
