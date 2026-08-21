#!/bin/bash
# Download Essentia pre-trained models
#
# Usage:
#   bash download_models.sh           # standard model set (~87MB)
#   bash download_models.sh --maest   # + MAEST high-accuracy 519-genre model (+332MB)
#   bash download_models.sh --all     # everything

set -e

MODEL_DIR="${HOME}/essentia_models"
BASE_URL="https://essentia.upf.edu/models"

WITH_MAEST=0
for arg in "$@"; do
    case "$arg" in
        --maest|--all) WITH_MAEST=1 ;;
        -h|--help)
            grep '^#' "$0" | head -6 | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *) echo "Unknown option: $arg (try --maest, --all or --help)"; exit 1 ;;
    esac
done

echo "🎵 Essentia Model Downloader"
echo "================================"
echo ""
echo "Downloading models to: ${MODEL_DIR}"
if [ "$WITH_MAEST" = "1" ]; then
    echo "Selection: standard set (~87MB) + MAEST 519-genre model (~332MB)"
else
    echo "Selection: standard set (~87MB)"
    echo "Tip: add --maest for the newer high-accuracy 519-genre model (+332MB)"
fi
echo ""

# Create directory
mkdir -p "${MODEL_DIR}"
cd "${MODEL_DIR}"

# Skip files that are already present (delete a file to re-download it)
fetch() {
    local url="$1"
    local file
    file="$(basename "$url")"
    if [ -s "$file" ]; then
        echo "   ✓ $file already present, skipping"
    else
        wget -q --show-progress "$url"
    fi
}

# Download embedding model (required)
echo "📦 Embedding model (Discogs-EffNet)..."
fetch "${BASE_URL}/music-style-classification/discogs-effnet/discogs-effnet-bs64-1.pb"

# Download genre classifier (standard backend)
echo "📦 Genre classifier (Discogs-400)..."
fetch "${BASE_URL}/classification-heads/genre_discogs400/genre_discogs400-discogs-effnet-1.pb"
fetch "${BASE_URL}/classification-heads/genre_discogs400/genre_discogs400-discogs-effnet-1.json"

# Download mood classifier
echo "📦 Mood classifier (MTG-Jamendo)..."
fetch "${BASE_URL}/classification-heads/mtg_jamendo_moodtheme/mtg_jamendo_moodtheme-discogs-effnet-1.pb"
fetch "${BASE_URL}/classification-heads/mtg_jamendo_moodtheme/mtg_jamendo_moodtheme-discogs-effnet-1.json"

# Optional: MAEST-30s transformer trained on Discogs23 (519 genres)
if [ "$WITH_MAEST" = "1" ]; then
    echo "📦 MAEST 519-genre model (~332MB, this can take a while)..."
    fetch "${BASE_URL}/feature-extractors/maest/discogs-maest-30s-pw-519l-2.pb"
    fetch "${BASE_URL}/feature-extractors/maest/discogs-maest-30s-pw-519l-2.json"
fi

echo ""
echo "✅ Download complete!"
echo ""
echo "Models installed:"
ls -lh "${MODEL_DIR}"

echo ""
echo "🎸 Ready to run: python tag_music.py"
if [ "$WITH_MAEST" = "1" ]; then
    echo "   Use the MAEST model with: python tag_music.py /path --auto --model maest"
fi
