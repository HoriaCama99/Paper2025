# FLEXPART Containerization Package

Complete package for running FLEXPART simulations with ERA5 meteorological data using Docker containers.

## Overview

This package provides:
- Automated ERA5 data download and preprocessing via flex_extract
- FLEXPART container with numpf=3 support for flex_extract data
- Python script for end-to-end simulation execution
- Robust error handling and file format compatibility

## Prerequisites

1. **Docker** installed and running
2. **Python 3.8+** with standard libraries
3. **CDS API credentials** (for ERA5 data download)

## Setup

### 1. CDS API Credentials

Create a `.cdsapirc` file in your home directory or set the path via environment variable:

```bash
# Format: .cdsapirc
url: https://cds.climate.copernicus.eu/api
key: YOUR_API_KEY_HERE
```

Get your API key from: https://cds.climate.copernicus.eu/api-how-to

### 2. Build Docker Images

#### Build FLEXPART Container (ARM64)

```bash
cd flexpart_containerization_package
chmod +x build_arm64.sh
./build_arm64.sh
```

This builds `flexpart-v10.4-arm64:latest` with `numpf=3` for flex_extract compatibility.

#### Build flex_extract Container (convert2)

The `convert2` image will be built automatically on first run, or build manually:

```bash
docker build -t convert2 -f Dockerfile.convert2 .
```

## Usage

### Basic Command

```bash
FLEXEXTRACT_CDSAPI_PATH=/path/to/.cdsapirc \
python3 run_flexpart.py \
  --start-date 2020-01-01 \
  --end-date 2020-01-05 \
  --release-lon 10.0 \
  --release-lat 45.0 \
  --release-mass 5.0 \
  --use-era5 \
  --output-dir ./simulation_output
```

### Full Parameter List

```bash
python3 run_flexpart.py \
  --start-date YYYY-MM-DD \
  --end-date YYYY-MM-DD \
  [--start-time HH:MM:SS] \
  [--end-time HH:MM:SS] \
  --release-lon LONGITUDE \
  --release-lat LATITUDE \
  [--release-height-bottom METERS] \
  [--release-height-top METERS] \
  [--release-mass KILOGRAMS] \
  [--release-duration-hours HOURS] \
  [--num-particles COUNT] \
  [--species-name NAME] \
  [--molecular-weight WEIGHT] \
  --use-era5 \
  --output-dir PATH
```

### Parameters

**Time Parameters:**
- `--start-date`: Simulation start date (YYYY-MM-DD)
- `--end-date`: Simulation end date (YYYY-MM-DD)
- `--start-time`: Start time (default: 00:00:00)
- `--end-time`: End time (default: 00:00:00)

**Release Parameters:**
- `--release-lon`: Release longitude in degrees (required)
- `--release-lat`: Release latitude in degrees (required)
- `--release-height-bottom`: Bottom release height in meters (default: 0.0)
- `--release-height-top`: Top release height in meters (default: 100.0)
- `--release-mass`: Total release mass in kg (default: 1.0)
- `--release-duration-hours`: Release duration in hours (default: 6.0)
- `--num-particles`: Number of particles (default: 10000)

**Species Parameters:**
- `--species-name`: Species name (default: DUST)
- `--molecular-weight`: Molecular weight (default: 100.0)

**Data Parameters:**
- `--use-era5`: Download ERA5 data (required for custom dates)
- `--output-dir`: Output directory path (required)

### Environment Variables

- `FLEXEXTRACT_CDSAPI_PATH`: Path to `.cdsapirc` file for CDS API access
- `FLEXEXTRACT_APIKEY_PATH`: Path to `.ecmwfapirc` file for ECMWF MARS access (alternative)

## Output Structure

```
output_dir/
├── meteo/
│   ├── preprocessed/
│   │   ├── AVAILABLE
│   │   └── EC*.grib files
│   └── flex_extract_workspace/
├── output/
│   ├── totals.nc
│   ├── grid_*.nc (if configured)
│   └── *.namelist files
├── COMMAND
├── RELEASES
├── SPECIES/
├── OUTGRID
├── AGECLASSES
└── pathnames
```

## Technical Details

### FLEXPART Container Configuration

The FLEXPART container is built with `numpf=3` to support flex_extract's 3 precipitation fields:
- Large-scale precipitation
- Convective precipitation  
- Additional precipitation field

This is configured via build argument in `Dockerfile.arm64`:

```dockerfile
ARG NUMPF=3
```

### flex_extract Integration

The `convert2` container includes:
- flex_extract v7.1+ with CDS API support
- Python 3.10+ with required dependencies
- Automatic credential mounting from host

### File Format Handling

The package handles both timestamp formats:
- 2-digit year: `ECYYMMDDHH` (e.g., `EC20010500`)
- 4-digit year: `ECYYYYMMDDHH` (e.g., `EC2020010500`)

## Troubleshooting

### "No flex_extract credentials provided"

Set the environment variable:
```bash
export FLEXEXTRACT_CDSAPI_PATH=/path/to/.cdsapirc
```

### "Unable to parse timestamps from EC files"

Check that flex_extract produced files in the expected format. The parser supports both 2-digit and 4-digit year formats.

### "numpf=3 and recompile" error

Ensure you're using the rebuilt FLEXPART container:
```bash
docker images | grep flexpart-v10.4-arm64
```

If missing, rebuild:
```bash
./build_arm64.sh
```

### Docker mount errors on macOS

The script automatically creates all required directories before mounting. If issues persist, ensure Docker Desktop has proper file sharing permissions.

## File Structure

```
flexpart_containerization_package/
├── README.md
├── run_flexpart.py
├── Dockerfile.convert2
├── Dockerfile.arm64
├── build_arm64.sh
└── entrypoint.sh
```

## Examples

### Single Day Simulation

```bash
FLEXEXTRACT_CDSAPI_PATH=$HOME/.cdsapirc \
python3 run_flexpart.py \
  --start-date 2020-01-01 \
  --end-date 2020-01-01 \
  --release-lon 10.0 \
  --release-lat 45.0 \
  --release-mass 5.0 \
  --use-era5 \
  --output-dir ./test_run
```

### Extended Simulation with Custom Parameters

```bash
FLEXEXTRACT_CDSAPI_PATH=$HOME/.cdsapirc \
python3 run_flexpart.py \
  --start-date 2020-01-01 \
  --end-date 2020-01-05 \
  --release-lon 10.0 \
  --release-lat 45.0 \
  --release-height-bottom 0 \
  --release-height-top 1000 \
  --release-mass 5.0 \
  --release-duration-hours 24 \
  --num-particles 20000 \
  --use-era5 \
  --output-dir ./extended_run
```

## License

See individual component licenses:
- FLEXPART: GNU General Public License
- flex_extract: See flex_extract repository
- This package: See repository license

## References

- FLEXPART: https://www.flexpart.eu/
- flex_extract: https://gitlab.phaidra.org/flexpart/flex_extract
- CDS API: https://cds.climate.copernicus.eu/api-how-to

