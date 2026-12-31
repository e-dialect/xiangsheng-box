FROM python:3.12-bookworm

WORKDIR /usr/src/guantou-backend

ARG BOX_BUILD_MIRROR=official
# Keep Debian suites and archive signing keys intact for both repositories.
RUN set -eu; \
    case "$BOX_BUILD_MIRROR" in \
      official) host=deb.debian.org ;; \
      cn) host=repo.huaweicloud.com ;; \
      *) echo 'BOX_BUILD_MIRROR must be official or cn' >&2; exit 2 ;; \
    esac; \
    sources=/etc/apt/sources.list.d/debian.sources; \
    sed -i "s|^URIs: https\?://deb\.debian\.org/|URIs: https://$host/|" "$sources"; \
    test "$(grep -c '^URIs:' "$sources")" = 2; \
    grep -Fx "URIs: https://$host/debian" "$sources"; \
    grep -Fx "URIs: https://$host/debian-security" "$sources"; \
    apt-get update --error-on=any && \
    apt-get install -y ffmpeg fonts-wqy-zenhei && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

RUN ffmpeg -version >/dev/null
RUN ffprobe -version >/dev/null

# Copy and install Python dependencies
COPY requirements.txt .
RUN set -eu; \
    index=https://pypi.org/simple/; \
    if [ "$BOX_BUILD_MIRROR" = cn ]; then index=https://mirrors.aliyun.com/pypi/simple/; fi; \
    python -m pip install --no-cache-dir -i "$index" --upgrade pip && \
    python -m pip install --no-cache-dir -i "$index" -r requirements.txt

# Copy application code
COPY . .

RUN python manage.py collectstatic --noinput

# Standalone images must render basic word cards without a site font mount.
RUN python - <<'PYTHON'
import os
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()
from lexicon.word_cards import Card, available_fonts, readable, render_card

fonts = available_fonts()
sample = Card("乡声集盒", "", "测试", (), "词卡", "")
if not fonts or readable(sample.headword, fonts) != sample.headword:
    raise SystemExit("No CJK font coverage for word cards")
if not render_card(sample, fonts).startswith(b"\x89PNG\r\n\x1a\n"):
    raise SystemExit("Word card PNG rendering failed")
PYTHON

RUN groupadd --gid 10001 app && useradd --uid 10001 --gid 10001 --no-create-home app && \
    mkdir -p /data/logs /data/media && chown -R 10001:10001 /data && \
    chmod -R a+rX /usr/src/guantou-backend

EXPOSE 8000

CMD ["sh", "docker/entrypoint.sh"]
