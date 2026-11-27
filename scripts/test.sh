#!/bin/sh
# Runs the tests against one Home Assistant version, in a Linux container, since Home Assistant's test
# harness runs on Linux only:
#
#   sh scripts/test.sh 2026.10 [pytest arguments]
#
# The container keeps a venv per version in a Docker volume, so later runs start in seconds.
set -e
version="${1:-2026.10}"
shift || true
here="$(cd "$(dirname "$0")/.." && pwd)"
case "$(uname -s)" in MINGW* | MSYS* | CYGWIN*) here="$(cygpath -m "$here")" ;; esac
MSYS_NO_PATHCONV=1 docker run --rm \
  -v "$here:/work" -w /work \
  -v "cheerlights-ha-venv-$version:/venv" \
  -e UV_PROJECT_ENVIRONMENT=/venv -e UV_LINK_MODE=copy \
  ghcr.io/astral-sh/uv:python3.14-bookworm \
  sh -c "[ -x /venv/bin/pytest ] && cmp -s /venv/requirements.txt tests/requirements-$version.txt || \
           { uv venv --allow-existing -q /venv && VIRTUAL_ENV=/venv uv pip install -q -r tests/requirements-$version.txt && \
             cp tests/requirements-$version.txt /venv/requirements.txt; } && \
         /venv/bin/pytest -p no:cacheprovider $*"
