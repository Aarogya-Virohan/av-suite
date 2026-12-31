# Build stage: the Noto faces the patient PDFs need for every registry language
# (app/services/pdf_fonts.py lists them; tests/test_pdf_fonts.py checks this list
# against it). fonts-noto-core is about 42 MB installed; only the 22 files used
# (about 4 MB) are copied into the final image, which stays free of the package.
FROM python:3.12-slim AS noto-fonts

RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-core \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir /noto && for f in \
    NotoSans-Regular.ttf NotoSans-Bold.ttf \
    NotoSansDevanagari-Regular.ttf NotoSansDevanagari-Bold.ttf \
    NotoSansBengali-Regular.ttf NotoSansBengali-Bold.ttf \
    NotoSansGurmukhi-Regular.ttf NotoSansGurmukhi-Bold.ttf \
    NotoSansGujarati-Regular.ttf NotoSansGujarati-Bold.ttf \
    NotoSansOriya-Regular.ttf NotoSansOriya-Bold.ttf \
    NotoSansTamil-Regular.ttf NotoSansTamil-Bold.ttf \
    NotoSansTelugu-Regular.ttf NotoSansTelugu-Bold.ttf \
    NotoSansKannada-Regular.ttf NotoSansKannada-Bold.ttf \
    NotoSansMalayalam-Regular.ttf NotoSansMalayalam-Bold.ttf \
    NotoSansArabic-Regular.ttf NotoSansArabic-Bold.ttf; \
    do test -f "/usr/share/fonts/truetype/noto/$f" && cp "/usr/share/fonts/truetype/noto/$f" /noto/ \
       || { echo "missing font file $f" >&2; exit 1; }; done

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libgl1 \
    libglib2.0-0 \
    libpango-1.0-0 \
    libpangocairo-1.0-0 \
    libcairo2 \
    libgdk-pixbuf-xlib-2.0-0 \
    libffi-dev \
    shared-mime-info \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# Fonts for the patient PDFs (WeasyPrint finds them through fontconfig).
COPY --from=noto-fonts /noto/ /usr/share/fonts/truetype/av-noto/
# Debian's Noto Sans Oriya 2.000 puts the vowel sign after a joined letter in the
# wrong place. These 2.007 files have the same names, so they replace it (EL-D-025).
COPY fonts/noto/ /usr/share/fonts/truetype/av-noto/

# Copy dependency manifests and README.md (required by hatchling build backend)
COPY requirements.txt pyproject.toml README.md ./

# Install all dependencies
RUN pip install --upgrade pip && \
    pip install -r requirements.txt

# Copy application source code
COPY . .

# Install the application package
RUN pip install --no-deps -e .

# Two worker processes (Railway Hobby, 8 GB; one worker is about 620 MB). uvicorn
# reads the count from WEB_CONCURRENCY, so a Railway variable can change it
# without a rebuild. Nothing correctness-relevant lives in process memory: the
# login, platform login and public screener limiters count in the database.
ENV WEB_CONCURRENCY=2

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
