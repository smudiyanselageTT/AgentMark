#!/bin/sh
# Download a small GGUF embedding model for optional use with llama.cpp.
# The RAG embedding benchmark uses mock embeddings by default.
# To use a real model: build llama.cpp, run:
#   llama-server -m <path-to-downloaded.gguf> --embedding --pooling cls -ub 8192
# Then use the /v1/embeddings endpoint, or set AGENTMARK_EMBED_MODEL to the .gguf path
# and use a compatible embedding CLI (e.g. llama-cli from llama.cpp with embedding support).
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
OUT_DIR="${SCRIPT_DIR}/downloaded"
mkdir -p "$OUT_DIR"
cd "$OUT_DIR"

# Default: download nomic-embed-text-v1.5 Q4_K_S (~75 MiB) from Hugging Face
REPO="${AGENTMARK_EMBED_REPO:-nomic-ai/nomic-embed-text-v1.5-GGUF}"
FILE="${AGENTMARK_EMBED_FILE:-nomic-embed-text-v1.5.Q4_K_S.gguf}"

if command -v huggingface-cli >/dev/null 2>&1; then
  echo "Downloading ${FILE} from ${REPO} via huggingface-cli ..."
  huggingface-cli download "$REPO" "$FILE" --local-dir . --local-dir-use-symlinks False
  echo "Downloaded: $(pwd)/${FILE}"
elif command -v curl >/dev/null 2>&1; then
  # Fallback: direct URL (HF allows this for public repos)
  URL="https://huggingface.co/${REPO}/resolve/main/${FILE}"
  echo "Downloading ${FILE} via curl ..."
  curl -L -o "$FILE" "$URL" || true
  if [ -f "$FILE" ] && [ -s "$FILE" ]; then
    echo "Downloaded: $(pwd)/${FILE}"
  else
    echo "curl download failed or empty. Install huggingface-cli and run:"
    echo "  pip install huggingface_hub && huggingface-cli download ${REPO} ${FILE} --local-dir ${OUT_DIR}"
    exit 1
  fi
else
  echo "Need either huggingface-cli or curl. Install with:"
  echo "  pip install huggingface_hub"
  echo "Then run this script again, or:"
  echo "  huggingface-cli download ${REPO} ${FILE} --local-dir ${OUT_DIR}"
  exit 1
fi

echo "Set AGENTMARK_EMBED_MODEL=$(pwd)/${FILE} to use this model with llama-server (--embedding)."
exit 0
