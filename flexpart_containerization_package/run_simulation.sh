#!/bin/bash
# FLEXPART Simulation Runner Script
# Wrapper script for run_flexpart.py with common configurations

set -e

# Default values
CDS_API_PATH="${FLEXEXTRACT_CDSAPI_PATH:-$HOME/.cdsapirc}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_SCRIPT="${SCRIPT_DIR}/run_flexpart.py"

# Check if CDS API credentials exist
if [ ! -f "$CDS_API_PATH" ]; then
    echo "Error: CDS API credentials not found at $CDS_API_PATH"
    echo "Please set FLEXEXTRACT_CDSAPI_PATH or create $HOME/.cdsapirc"
    echo ""
    echo "Format:"
    echo "  url: https://cds.climate.copernicus.eu/api"
    echo "  key: YOUR_API_KEY"
    exit 1
fi

# Check if Python script exists
if [ ! -f "$PYTHON_SCRIPT" ]; then
    echo "Error: run_flexpart.py not found at $PYTHON_SCRIPT"
    exit 1
fi

# Check if Docker is running
if ! docker info > /dev/null 2>&1; then
    echo "Error: Docker is not running"
    exit 1
fi

# Run the Python script with all arguments passed through
export FLEXEXTRACT_CDSAPI_PATH="$CDS_API_PATH"
python3 "$PYTHON_SCRIPT" "$@"

