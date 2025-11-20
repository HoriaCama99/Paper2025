#!/usr/bin/env python3
"""
FLEXPART Runner - Can use either built-in meteorological data or download ERA5 data
for the specified time period and location.
"""

import os
import sys
import subprocess
import argparse
from datetime import datetime, timedelta
from pathlib import Path

def ensure_convert2_image() -> None:
    """Ensure the flex_extract-enabled convert2 image exists."""
    result = subprocess.run(["docker", "images", "-q", "convert2"], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"docker images failed: {result.stderr.strip() or result.stdout.strip()}")
    if result.stdout.strip():
        return

    print("  ⚠️  CONVERT2 image not found. Building it now...")
    dockerfile_path = os.path.join(os.path.dirname(__file__), "Dockerfile.convert2")
    build_result = subprocess.run(
        [
            "docker",
            "build",
            "-t",
            "convert2",
            "-f",
            dockerfile_path,
            os.path.dirname(__file__),
        ],
        capture_output=True,
        text=True,
    )
    if build_result.returncode != 0:
        snippet = build_result.stderr[-1000:] if build_result.stderr else build_result.stdout[-1000:]
        raise RuntimeError(f"Failed to build CONVERT2 image: {snippet}")
    print("  ✅ CONVERT2 image built successfully")


def create_available_file(output_dir: Path, start_time: datetime, end_time: datetime, prefix: str = "EC") -> int:
    """Create a FLEXPART-compatible AVAILABLE file from EC* outputs.
    
    Handles both 2-digit year (ECYYMMDDHH) and 4-digit year (ECYYYYMMDDHH) formats.
    """
    products = sorted(output_dir.glob(f"{prefix}*"))
    if not products:
        raise RuntimeError(
            f"No {prefix} files produced in {output_dir}. "
            f"Directory contents: {list(output_dir.iterdir())}"
        )

    def _parse_timestamp(name: str) -> datetime | None:
        """Try multiple timestamp formats to handle different flex_extract output conventions."""
        suffix = name[len(prefix):]
        # Try 4-digit year first: ECYYYYMMDDHH
        for fmt in ["%Y%m%d%H", "%Y%m%d", "%Y%m%d%H%M"]:
            try:
                return datetime.strptime(suffix, fmt)
            except ValueError:
                continue
        # Try 2-digit year: ECYYMMDDHH (assumes 20xx for years 00-99)
        for fmt in ["%y%m%d%H", "%y%m%d", "%y%m%d%H%M"]:
            try:
                dt = datetime.strptime(suffix, fmt)
                # If year < 50, assume 20xx; if >= 50, assume 19xx
                if dt.year < 1950:
                    dt = dt.replace(year=dt.year + 2000)
                elif dt.year < 2000:
                    dt = dt.replace(year=dt.year + 1900)
                return dt
            except ValueError:
                continue
        return None
    
    filtered: list[tuple[datetime, str]] = []
    unparseable: list[str] = []
    
    for item in products:
        if not item.is_file():
            continue
        ts = _parse_timestamp(item.name)
        if ts is None:
            unparseable.append(item.name)
            continue
        # Accept files within time window or within reasonable range (for fallback)
        if start_time <= ts <= end_time:
            filtered.append((ts, item.name))

    if not filtered:
        # Fallback: include all parseable files in chronological order
        for item in products:
            if not item.is_file():
                continue
            ts = _parse_timestamp(item.name)
            if ts is not None:
                filtered.append((ts, item.name))
        filtered.sort(key=lambda entry: entry[0])

    if not filtered:
        error_msg = (
            f"Unable to parse timestamps from {prefix} files in {output_dir}.\n"
            f"Found files: {[p.name for p in products]}\n"
        )
        if unparseable:
            error_msg += f"Unparseable files: {unparseable}\n"
        error_msg += "Expected format: ECYYYYMMDDHH or ECYYMMDDHH"
        raise RuntimeError(error_msg)

    header = [
        "XXXXXX EMPTY LINES XXXXXXXXX",
        "XXXXXX EMPTY LINES XXXXXXXX",
        "YYYYMMDD HHMMSS   name of the file(up to 80 characters)",
    ]

    entries: list[str] = []
    for ts, name in filtered:
        entries.append(
            f"{ts.strftime('%Y%m%d')} {ts.strftime('%H%M%S')}      {name:<30}      ON DISK"
        )

    content = "\n".join((*header, *entries)) + "\n"
    (output_dir / "AVAILABLE").write_text(content)
    return len(entries)


def run_flex_extract_container(
    start_time: datetime,
    end_time: datetime,
    bounds: tuple[float, float, float, float],
    meteo_dir: Path,
    prefix: str = "EC",
) -> Path:
    """Run flex_extract inside the convert2 container to create EC* files."""
    ensure_convert2_image()

    preprocessed_dir = meteo_dir / "preprocessed"
    workspace_dir = meteo_dir / "flex_extract_workspace"
    input_dir = workspace_dir / "input"
    
    # Create all directories upfront (critical for Docker mounts on macOS)
    meteo_dir.mkdir(parents=True, exist_ok=True)
    preprocessed_dir.mkdir(parents=True, exist_ok=True)
    workspace_dir.mkdir(parents=True, exist_ok=True)
    input_dir.mkdir(parents=True, exist_ok=True)

    volume_args: list[str] = []
    env_args: list[str] = []

    credential_targets = {
        "FLEXEXTRACT_APIKEY_PATH": "/keys/ecmwfapirc",
        "FLEXEXTRACT_CDSAPI_PATH": "/keys/cdsapirc",
    }

    for env_var, container_path in credential_targets.items():
        host_path = os.environ.get(env_var)
        if not host_path:
            continue
        host_path = os.path.abspath(host_path)
        if not os.path.exists(host_path):
            raise FileNotFoundError(f"Credential file for {env_var} not found at {host_path}")
        volume_args.extend(["-v", f"{host_path}:{container_path}:ro"])
        env_args.extend(["-e", f"{env_var}={container_path}"])

    if not env_args:
        raise RuntimeError(
            "No flex_extract credentials provided. Set FLEXEXTRACT_CDSAPI_PATH "
            "(for public CDS access) or FLEXEXTRACT_APIKEY_PATH (for ECMWF access)."
        )
            
    # Ensure directories exist before mounting (Docker requires this on macOS)
    input_dir.mkdir(parents=True, exist_ok=True)
    preprocessed_dir.mkdir(parents=True, exist_ok=True)
    
    # Use absolute paths for Docker mounts
    input_abs = str(input_dir.resolve())
    output_abs = str(preprocessed_dir.resolve())
    
    volume_args.extend(
        [
            "-v",
            f"{input_abs}:/workspace/input",
            "-v",
            f"{output_abs}:/workspace/output",
        ]
    )

    public_flag = 1 if os.environ.get("FLEXEXTRACT_CDSAPI_PATH") else 0
    if public_flag == 0 and not os.environ.get("FLEXEXTRACT_APIKEY_PATH"):
        raise RuntimeError("Set FLEXEXTRACT_APIKEY_PATH for non-public flex_extract retrievals")

    north, west, south, east = bounds
    start_date_str = start_time.strftime("%Y%m%d")
    end_date_str = end_time.strftime("%Y%m%d")
    area_str = f"{north}/{west}/{south}/{east}"

    command = [
        "docker",
        "run",
        "--rm",
        *env_args,
        *volume_args,
        "convert2",
        f"--start-date={start_date_str}",
        f"--end-date={end_date_str}",
        f"--area={area_str}",
        "--grid=0.5",
        "--levelist=1/to/137",
        "--basetime=0",
        "--dtime=1",
        f"--prefix={prefix}",
        "--input-dir=/workspace/input",
        "--output-dir=/workspace/output",
        f"--public={public_flag}",
        "--request=0",
        "--rrint=1",
        "--date-chunk=3",
    ]

    print(f"  Running flex_extract container...")
    print(f"  Command: {' '.join(command[:5])} ... [truncated]")
    result = subprocess.run(command, capture_output=True, text=True, timeout=3600)  # 1 hour timeout
    
    # Always show flex_extract output for debugging
    if result.stdout:
        print("  flex_extract stdout:")
        for line in result.stdout.split('\n')[-20:]:  # Last 20 lines
            if line.strip():
                print(f"    {line}")
    
    if result.returncode != 0:
        error_snippet = result.stderr[-2000:] if result.stderr else result.stdout[-2000:]
        print(f"  ❌ flex_extract failed with return code {result.returncode}")
        print(f"  Error output:\n{error_snippet}")
        raise RuntimeError(f"flex_extract_runner failed (exit {result.returncode}): {error_snippet}")
    
    # Verify output files were created
    produced_files = list(preprocessed_dir.glob(f"{prefix}*"))
    if produced_files:
        print(f"  ✅ flex_extract produced {len(produced_files)} file(s):")
        for f in sorted(produced_files):
            print(f"    - {f.name} ({f.stat().st_size:,} bytes)")
        else:
        print(f"  ⚠️  flex_extract completed but no {prefix}* files found in {preprocessed_dir}")
        print(f"  Directory contents: {list(preprocessed_dir.iterdir())}")

    return preprocessed_dir


def download_era5_data(start_date, end_date, release_lon, release_lat, output_dir):
    """Download ERA5 data for the specified time period and location."""
    print("🌍 Preparing FLEXPART meteorological inputs via flex_extract...")
    print(f"📅 Period: {start_date} to {end_date}")
    print(f"📍 Location: ({release_lon}°E, {release_lat}°N)")

    meteo_dir = Path(output_dir) / "meteo"
    meteo_dir.mkdir(parents=True, exist_ok=True)

    margin = 10.0
    north = min(90.0, release_lat + margin)
    south = max(-90.0, release_lat - margin)
    east = min(180.0, release_lon + margin)
    west = max(-180.0, release_lon - margin)

    print(f"🗺️ Area: N={north}, W={west}, S={south}, E={east}")

    preprocessed_dir = run_flex_extract_container(
        start_date,
        end_date,
        (north, west, south, east),
        meteo_dir,
    )

    produced_count = create_available_file(preprocessed_dir, start_date, end_date)
    print(f"✅ flex_extract produced {produced_count} meteorological files in {preprocessed_dir}")
    return str(meteo_dir)

def extract_container_files(output_dir):
    """Extract necessary files from the container."""
    print("📦 Extracting required files from container...")
    
    # Files to extract
    files_to_extract = [
        "IGBP_int1.dat",
        "sfcdata.t",
        "sfcdepo.t"
    ]
    
    for file in files_to_extract:
        try:
            cmd = [
                "docker", "run", "--rm",
                "--entrypoint", "/bin/cat",
                "flexpart-v10.4-arm64:latest",
                f"/options/{file}"
            ]
            
            with open(os.path.join(output_dir, file), "wb") as f:
                result = subprocess.run(cmd, check=True, stdout=f)
            
            print(f"  ✅ Extracted {file}")
        except subprocess.SubprocessError as e:
            print(f"  ❌ Failed to extract {file}: {e}")
    
    return output_dir

def create_flexpart_inputs(start_date, end_date, release_lon, release_lat,
                          release_height_bottom, release_height_top,
                          release_mass, num_particles, species_name,
                          molecular_weight, output_dir, use_era5=False,
                          release_duration_hours=6.0):
    """Create all FLEXPART input files."""
    print("📝 Creating FLEXPART input files...")
    
    # Create output directory
    os.makedirs(output_dir, exist_ok=True)
    os.makedirs(os.path.join(output_dir, "output"), exist_ok=True)
    os.makedirs(os.path.join(output_dir, "SPECIES"), exist_ok=True)
    
    # Extract necessary files from container
    extract_container_files(output_dir)
    
    # Create pathnames file
    # FLEXPART expects: /options/, /output/, /inputs/, /inputs/AVAILABLE
    if use_era5:
        # Use downloaded ERA5 data - check for preprocessed directory
        meteo_dir = os.path.join(output_dir, "meteo")
        preprocessed_dir = os.path.join(meteo_dir, "preprocessed")
        if os.path.exists(preprocessed_dir) and os.listdir(preprocessed_dir):
            # Use preprocessed data
            inputs_path = "/inputs/preprocessed"
            available_path = "/inputs/preprocessed/AVAILABLE"
        else:
            # Use raw GRIB data
            inputs_path = "/inputs"
            available_path = "/inputs/AVAILABLE"
        
        pathnames_content = f"""/options/
/output/
{inputs_path}/
{available_path}
"""
    else:
        # Use container's built-in data
        pathnames_content = """/options/
/output/
/inputs/
/inputs/AVAILABLE
"""
    
    with open(os.path.join(output_dir, "pathnames"), "w") as f:
        f.write(pathnames_content)
    print("✅ Created pathnames file")
    
    # Create COMMAND file
    start_str = start_date.strftime("%Y%m%d")
    start_time = start_date.strftime("%H%M%S")
    end_str = end_date.strftime("%Y%m%d")
    end_time = end_date.strftime("%H%M%S")
    
    duration = int((end_date - start_date).total_seconds())
    loutrestart = max(86400, duration)
    
    command_content = f"""&COMMAND
LDIRECT=               1,
IBDATE=         {start_str},
IBTIME=           {start_time},
IEDATE=         {end_str},
IETIME=           {end_time},
LOUTSTEP=           3600,
LOUTAVER=           3600,
LOUTSAMPLE=          900,
LOUTRESTART=       {loutrestart},
LRECOUTSTEP=        3600,
LRECOUTAVER=        3600,
LRECOUTSAMPLE=       900,
LSYNCTIME=           900,
CTL=          -5.0000000,
IFINE=                 4,
IOUT=                  1,
IPOUT=                 0,
LSUBGRID=              0,
LCONVECTION=           0,
LTURBULENCE=           1,
LTURBULENCE_MESO=      0,
LAGESPECTRA=           0,
IPIN=                  0,
IOUTPUTFOREACHRELEASE= 0,
IFLUX=                 0,
MDOMAINFILL=           0,
IND_SOURCE=            1,
IND_RECEPTOR=          0,
MQUASILAG=             0,
NESTED_OUTPUT=         0,
LNETCDFOUT=            1,
LINIT_COND=            0,
SFC_ONLY=              0,
CBLFLAG=               0,
OHFIELDS_PATH= "../../flexin/",
NXSHIFT=               0,
MAXTHREADGRID=         4,
MAXFILESIZE=       10000,
LOGVERTINTERP=         0,
/
"""
    
    with open(os.path.join(output_dir, "COMMAND"), "w") as f:
        f.write(command_content)
    print("✅ Created COMMAND file")
    
    # Create RELEASES file
    release_end = min(end_date, start_date + timedelta(hours=release_duration_hours))
    release_end_str = release_end.strftime("%Y%m%d")
    release_end_time = release_end.strftime("%H%M%S")

    releases_content = f"""&RELEASES_CTRL
NSPEC      =           1,
SPECNUM_REL=           0,
/
&RELEASE
IDATE1  =       {start_str},
ITIME1  =         {start_time},
IDATE2  =       {release_end_str},
ITIME2  =         {release_end_time},
LON1    =         {release_lon:8.3f},
LON2    =         {release_lon:8.3f},
LAT1    =         {release_lat:8.3f},
LAT2    =         {release_lat:8.3f},
Z1      =         {release_height_bottom:8.3f},
Z2      =         {release_height_top:8.3f},
ZKIND   =              1,
MASS    =       {release_mass:.1E},
PARTS   =          {num_particles:8d},
COMMENT =    "RELEASE 1",
/
"""
    
    with open(os.path.join(output_dir, "RELEASES"), "w") as f:
        f.write(releases_content)
    print("✅ Created RELEASES file")
    
    # Create SPECIES file
    species_content = f"""&SPECIES_PARAMS
 PSPECIES="{species_name.upper()}",        ! Tracer name
 PWEIGHTMOLAR={molecular_weight:.1f},           ! molweight
 /
"""
    
    with open(os.path.join(output_dir, "SPECIES/SPECIES_000"), "w") as f:
        f.write(species_content)
    print("✅ Created SPECIES file")
    
    # Create OUTGRID file
    outgrid_content = f"""&OUTGRID
OUTLON0=        {release_lon-5:.1f},
OUTLAT0=        {release_lat-5:.1f},
NUMXGRID=             60,
NUMYGRID=             60,
DXOUT=               0.2,
DYOUT=               0.2,
/
"""
    
    with open(os.path.join(output_dir, "OUTGRID"), "w") as f:
        f.write(outgrid_content)
    print("✅ Created OUTGRID file")
    
    # Create AGECLASSES file
    ageclasses_content = """&AGECLASSES
NCLASS=                 1,
LAGE=                   0,
/
"""
    
    with open(os.path.join(output_dir, "AGECLASSES"), "w") as f:
        f.write(ageclasses_content)
    print("✅ Created AGECLASSES file")
    
    return output_dir

def run_flexpart_simulation(simulation_dir):
    """Run the FLEXPART simulation using the container."""
    print("\n🐳 Running FLEXPART Simulation")
    print("=" * 50)
    
    # Create output directory
    output_dir = os.path.join(simulation_dir, "output")
    os.makedirs(output_dir, exist_ok=True)
    
    # Check if meteo directory exists (for ERA5 data)
    meteo_dir = os.path.join(simulation_dir, "meteo")
    inputs_mount = None
    if os.path.exists(meteo_dir):
        inputs_mount = meteo_dir
        print(f"📁 Found meteo directory, mounting as /inputs")
    else:
        # Check if there's an inputs directory
        inputs_dir = os.path.join(simulation_dir, "inputs")
        if os.path.exists(inputs_dir):
            inputs_mount = inputs_dir
            print(f"📁 Found inputs directory, mounting as /inputs")
    
    # Run the simulation using the container
    pathnames_file = os.path.join(simulation_dir, "pathnames")
    cmd = [
        "docker", "run", "--rm",
        "-v", f"{simulation_dir}:/options",
        "-v", f"{output_dir}:/output",
        "-v", f"{pathnames_file}:/pathnames",
    ]
    
    # Mount inputs directory if it exists
    if inputs_mount:
        cmd.extend(["-v", f"{inputs_mount}:/inputs"])
    
    cmd.append("flexpart-v10.4-arm64:latest")
    
    try:
        print("🚀 Starting FLEXPART simulation...")
        print(f"📁 Simulation directory: {simulation_dir}")
        print(f"📁 Output directory: {output_dir}")
        
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        
        print("✅ Simulation completed successfully!")
        print("\n📊 Simulation Results:")
        print(result.stdout)
        
        # Show output files
        if os.path.exists(output_dir):
            output_files = os.listdir(output_dir)
            print(f"\n📁 Output files generated ({len(output_files)} files):")
            for file in sorted(output_files):
                file_path = os.path.join(output_dir, file)
                if os.path.isfile(file_path):
                    size = os.path.getsize(file_path)
                    print(f"  - {file} ({size:,} bytes)")
        
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"❌ Simulation failed!")
        print(f"Error: {e.stderr}")
        return False

def main():
    parser = argparse.ArgumentParser(description="FLEXPART Simulation Runner")
    
    # Time parameters
    parser.add_argument("--start-date", required=True, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--start-time", default="00:00:00", help="Start time (HH:MM:SS)")
    parser.add_argument("--end-date", required=True, help="End date (YYYY-MM-DD)")
    parser.add_argument("--end-time", default="00:00:00", help="End time (HH:MM:SS)")
    
    # Release parameters
    parser.add_argument("--release-lon", type=float, required=True, help="Release longitude (degrees)")
    parser.add_argument("--release-lat", type=float, required=True, help="Release latitude (degrees)")
    parser.add_argument("--release-height-bottom", type=float, default=0.0, help="Bottom release height (m)")
    parser.add_argument("--release-height-top", type=float, default=100.0, help="Top release height (m)")
    parser.add_argument("--release-mass", type=float, default=1.0, help="Total release mass (kg)")
    parser.add_argument("--release-duration-hours", type=float, default=6.0,
                        help="Duration of the release in hours (default: 6)")
    parser.add_argument("--num-particles", type=int, default=10000, help="Number of particles")
    
    # Species parameters
    parser.add_argument("--species-name", default="DUST", help="Species name")
    parser.add_argument("--molecular-weight", type=float, default=100.0, help="Molecular weight (g/mol)")
    
    # Data source parameters
    parser.add_argument("--use-era5", action="store_true", help="Download and use ERA5 data instead of built-in data")
    
    # Output parameters
    parser.add_argument("--output-dir", default="./flexpart_simulation", help="Output directory")
    
    args = parser.parse_args()
    
    # Parse dates
    start_date = datetime.strptime(f"{args.start_date} {args.start_time}", "%Y-%m-%d %H:%M:%S")
    end_date = datetime.strptime(f"{args.end_date} {args.end_time}", "%Y-%m-%d %H:%M:%S")
    
    # Check if using built-in data but not 2009-01-01
    if not args.use_era5 and start_date.strftime("%Y-%m-%d") != "2009-01-01":
        print("⚠️  Warning: Container has meteorological data for 2009-01-01 only.")
        print("   Your simulation will run but may not produce meaningful results.")
        print("   Consider using --use-era5 to download data for your specific time period.")
        print("   Proceeding with simulation as requested...")
    
    print("🚀 FLEXPART Simulation Runner")
    print("=" * 50)
    print(f"📅 Simulation period: {start_date} to {end_date}")
    print(f"📍 Release location: ({args.release_lon}°E, {args.release_lat}°N)")
    print(f"📦 Release mass: {args.release_mass} kg")
    print(f"🔬 Species: {args.species_name} (MW={args.molecular_weight})")
    print(f"📁 Output directory: {args.output_dir}")
    if args.use_era5:
        print("🌍 Data source: ERA5 (will be downloaded)")
    else:
        print("🌍 Data source: Container's built-in data")
    print()
    
    # Create simulation directory
    os.makedirs(args.output_dir, exist_ok=True)
    
    # Step 1: Download ERA5 data if requested
    if args.use_era5:
        meteo_dir = download_era5_data(
            start_date, end_date,
            args.release_lon, args.release_lat,
            args.output_dir
        )
        
        if not meteo_dir:
            print("❌ Failed to download ERA5 data. Exiting.")
            sys.exit(1)
    
    # Step 2: Create FLEXPART input files
    create_flexpart_inputs(
        start_date, end_date,
        args.release_lon, args.release_lat,
        args.release_height_bottom, args.release_height_top,
        args.release_mass, args.num_particles,
        args.species_name, args.molecular_weight,
        args.output_dir,
        use_era5=args.use_era5,
        release_duration_hours=args.release_duration_hours
    )
    
    # Step 3: Run the simulation
    success = run_flexpart_simulation(args.output_dir)
    
    if success:
        print("\n🎉 SUCCESS: FLEXPART simulation completed!")
        print(f"📁 Results available in: {args.output_dir}/output/")
        print("\n📋 Next steps:")
        print("1. Analyze the NetCDF output files")
        print("2. Visualize results with your preferred tool")
        print("3. Check the simulation logs for details")
    else:
        print("\n❌ Simulation failed")
        sys.exit(1)

if __name__ == "__main__":
    main()
