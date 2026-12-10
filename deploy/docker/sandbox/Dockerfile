# IMPORTANT NOTE: after editing requirements.in regenerate requirements.txt with pip-compile --generate-hashes --allow-unsafe --strip-extras --no-header --no-annotate.
FROM python:3.12-slim AS build
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir --require-hashes --prefix=/install -r /requirements.txt

FROM python:3.12-slim
COPY --from=build /install /usr/local
RUN groupadd --gid 10001 sandbox && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin sandbox \
 && groupadd --gid 10002 keeper && useradd --uid 10002 --gid 10002 --no-create-home --shell /usr/sbin/nologin keeper \
 && pip uninstall -y setuptools wheel 2>/dev/null || true \
 && find / -xdev \( -perm -4000 -o -perm -2000 \) -type f -exec chmod a-s {} + 2>/dev/null || true
ENV PYTHONDONTWRITEBYTECODE=1 MPLBACKEND=Agg MPLCONFIGDIR=/tmp/mpl HOME=/tmp
WORKDIR /workspace
USER 10001:10001
CMD ["sleep", "infinity"]
