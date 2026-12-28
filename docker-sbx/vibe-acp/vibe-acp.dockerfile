# Adds Vibe's ACP server in the release that JetBrains Air uses, so that an editor can talk to Vibe in the sandbox with
# the same version as outside it. The Vibe kit's release has a vibe-acp of its own in ~/.local/bin, which comes first on
# the PATH, so this one is started by its full path, /opt/vibe-acp/vibe-acp. The release is unpacked in a build stage
# and copied into an empty stage, so the kit adds only it.
FROM debian:trixie-slim AS build
ARG TARGETARCH
ARG VIBE_VERSION=3.1.4
ARG VIBE_SHA256_ARM64=3db34e9f64920ddc819687e848ac3ebb730112538a56b0b64633bce6beccaf74
ARG VIBE_SHA256_AMD64=934a79356755821a31e6ce1aee7f7f1eacb6b1e6c78901acf1eb7fc4650aece7
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates
RUN case "$TARGETARCH" in \
      arm64) arch=aarch64 sha256=$VIBE_SHA256_ARM64 ;; \
      amd64) arch=x86_64 sha256=$VIBE_SHA256_AMD64 ;; \
      *) echo "unsupported TARGETARCH: $TARGETARCH" >&2; exit 1 ;; \
    esac \
    && curl -fsSL -o vibe-acp.tar.gz \
       "https://github.com/mistralai/mistral-vibe/releases/download/v$VIBE_VERSION/vibe-acp-linux-$arch-$VIBE_VERSION.tar.gz" \
    && echo "$sha256  vibe-acp.tar.gz" | sha256sum -c - \
    && mkdir -p /out/opt/vibe-acp \
    && tar -xzf vibe-acp.tar.gz -C /out/opt/vibe-acp

FROM scratch
COPY --from=build /out/ /
