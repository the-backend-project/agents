# Vibe's terminal UI on Docker's template, as Docker's own kit for Vibe, sbx/vibe, builds it, but with the release
# this kit pins rather than the one sbx/vibe pins, which Docker moves by hand and which was 2.25.5 when Vibe was at
# 3.2.9. The release comes from the kit's arg version, as VIBE_VERSION, and is installed with uv from PyPI.
ARG BASE_IMAGE=docker/sandbox-templates:shell-docker

# mistral-vibe depends on miniaudio, which has no wheel for arm64, so uv builds it, which takes a C++ compiler and the
# headers of a Python that uv downloads, as the template's Python has none. The compiler stays in this stage. uv puts
# the executables in ~/.local/bin, which is on the template's PATH, and bakes absolute paths into the tool's venv, so
# the next stage copies ~/.local to the same place. vibe --version fails the build for a release that doesn't run.
FROM ${BASE_IMAGE} AS build
ARG VIBE_VERSION
USER root
RUN set -ex; \
    apt-get update; \
    apt-get install -y --no-install-recommends g++; \
    rm -rf /var/lib/apt/lists/*
USER agent
RUN set -ex; \
    uv tool install --managed-python --python 3.14 "mistral-vibe==${VIBE_VERSION}"; \
    vibe --version

FROM ${BASE_IMAGE}
ARG BASE_IMAGE
COPY --from=build --chown=agent:agent /home/agent/.local /home/agent/.local
USER agent

# sbx starts the sandbox's own Docker for this label, and takes the flavor for the name of the image's agent.
LABEL com.docker.sandboxes.start-docker="true"
LABEL com.docker.sandboxes.flavor="vibe"
LABEL com.docker.sandboxes.base="${BASE_IMAGE}"

# Vibe maps VIBE_<SETTING> onto its settings: no telemetry, no update of itself, so that the sandbox runs the release
# of the kit, and the agent auto-approve, also for vibe-acp, which has no option for it. The sandbox is what limits
# Vibe. The kit's arg agent sets another. git never waits for a password.
ENV VIBE_ENABLE_TELEMETRY=false \
    VIBE_ENABLE_AUTO_UPDATE=false \
    VIBE_DEFAULT_AGENT=auto-approve \
    GIT_TERMINAL_PROMPT=0

WORKDIR /home/agent

# The workspace is the user's own, so Vibe trusts it. sbx appends the arguments of an agent session, which "$@" puts
# after the option.
ENTRYPOINT ["sh", "-c", "exec vibe --trust \"$@\"", "vibe"]
