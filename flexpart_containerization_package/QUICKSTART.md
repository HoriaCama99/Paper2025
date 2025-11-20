# Quick Start Guide

## Prerequisites

1. Docker installed and running
2. Python 3.8+
3. CDS API credentials (`.cdsapirc` file)

## Setup (One Time)

### 1. Get CDS API Credentials

Create `~/.cdsapirc`:
```
url: https://cds.climate.copernicus.eu/api
key: YOUR_API_KEY
```

Get your key from: https://cds.climate.copernicus.eu/api-how-to

### 2. Build Docker Images

```bash
cd flexpart_containerization_package
./build_arm64.sh
```

The `convert2` image builds automatically on first run.

## Run Simulation

### Using the wrapper script:

```bash
./run_simulation.sh \
  --start-date 2020-01-01 \
  --end-date 2020-01-05 \
  --release-lon 10.0 \
  --release-lat 45.0 \
  --release-mass 5.0 \
  --use-era5 \
  --output-dir ./output
```

### Using Python directly:

```bash
FLEXEXTRACT_CDSAPI_PATH=$HOME/.cdsapirc \
python3 run_flexpart.py \
  --start-date 2020-01-01 \
  --end-date 2020-01-05 \
  --release-lon 10.0 \
  --release-lat 45.0 \
  --release-mass 5.0 \
  --use-era5 \
  --output-dir ./output
```

## Output

Results are in `./output/output/`:
- `totals.nc` - Total mass and flux data
- `grid_*.nc` - Gridded concentration fields (if configured)
- `*.namelist` - Configuration snapshots

## Full Documentation

See `README.md` for complete documentation.

