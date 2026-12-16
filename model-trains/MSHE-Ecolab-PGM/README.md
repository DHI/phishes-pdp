# MSHE-Ecolab-PGM — MIKE SHE + MIKE ECO Lab Plant Growth Module

> [!IMPORTANT]
> **Disclaimer:** This tool consumes land use, soil profile, and forcing data from third-party and
> partner sources, and is provided "as is" for research purposes with no warranty on its outputs.
> Read the full [DISCLAIMER.md](DISCLAIMER.md) before relying on its outputs.

## A note on names

Three names refer to the same thing — all three are correct and none is stale:

| Name                            | What it is                                                                                |
| ------------------------------- | ----------------------------------------------------------------------------------------- |
| `model-trains/MSHE-Ecolab-PGM/` | The **folder** (this project), named after the model train it feeds                       |
| `plant_growth_module`           | The **Python package** in `src/`, and the `plant-growth-module` distribution name         |
| PGM                             | The **abbreviation** used in notebook filenames (`pgm_*.ipynb`) and throughout these docs |

So `from plant_growth_module import ...` is the import path, regardless of the folder name. See
[model-trains/README.md](../README.md) for the other model trains.

The **MSHE-Ecolab-PGM** model train couples DHI's MIKE SHE to the MIKE ECO Lab **Plant Growth Module
(PGM)**. Python is used at three stages:

| Part | What it covers | Where it runs |
| ---- | -------------- | ------------- |
| [**Part 1: Python plugin in MIKE SHE**](#part-1-python-plugin-in-mike-she) | Setting up the plugin that exchanges data between MIKE SHE and the PGM | Inside MIKE SHE, during the simulation |
| [**Part 2: Input preparation**](#part-2-input-preparation-for-mike-she-eco-lab-pgm) | Generating parameter maps, soil properties, forcings and initial conditions with the notebooks in this folder | Outside MIKE SHE, before the simulation |
| [**Part 3: Result inspection**](#result-inspection) | Comparing results with field observations (notebook) and plotting them at a chosen grid cell (script) | Outside MIKE SHE, after the simulation |

A coupled simulation needs both Part 1 and Part 2: enable the plugin and prepare the inputs. Result
inspection is optional.

For the full walkthrough — background, workflows and usage in one document — see the
[PGM User Guide (PDF)](PGM%20User%20Guide_v1.0.pdf).

## Table of Contents

- [Part 1: Python Plugin in MIKE SHE](#part-1-python-plugin-in-mike-she)
  - [What the Plugin Does](#what-the-plugin-does)
  - [Plugin Prerequisites](#plugin-prerequisites)
  - [Enable the Plugin](#enable-the-plugin)
- [Part 2: Input Preparation for MIKE SHE ECO Lab PGM](#part-2-input-preparation-for-mike-she-eco-lab-pgm)
  - [What Does This Tool Do?](#-what-does-this-tool-do)
  - [Installation](#-installation)
  - [How to Execute the Notebook](#-how-to-execute-the-notebook)
  - [Project Structure](#-project-structure)
  - [Notebook Workflows](#-notebook-workflows)
  - [Configuration](#-configuration)
  - [Troubleshooting](#-troubleshooting)
- [Part 3: Result Inspection](#result-inspection)
  - [Compare Results with Observations](#compare-results-with-observations)
  - [Plot Results at One Location](#plot-results-at-one-location)
- [License](#-license)

## Part 1: Python Plugin in MIKE SHE

### What the Plugin Does

The plugin is a Python script that MIKE SHE loads and runs during the simulation. It provides the
two-way coupling between MIKE SHE and the PGM

### Plugin Prerequisites

- MIKE 2026, with MIKE SHE and MIKE ECO Lab
- A MIKE SHE model that already runs
- [Python 3.13 or newer](https://www.python.org/downloads/), installed on the machine that runs MIKE SHE,
  with `numpy` (`python -m pip install numpy`)
- The three scripts in [PythonPlugins/](PythonPlugins/), kept together in the same folder:
  - [`plugin.py`](PythonPlugins/plugin.py): the plugin itself, and the only file you select in MIKE SHE
  - [`wm_wrapper.py`](PythonPlugins/wm_wrapper.py): gives the plugin access to the MIKE SHE water
    movement (WM) engine
  - [`wq_wrapper.py`](PythonPlugins/wq_wrapper.py): gives the plugin access to the MIKE SHE water
    quality (WQ) engine, which runs the PGM

### Enable the Plugin

1. In **Simulation specification**, tick **Enable Plugins**. Under water quality, also enable
   **MIKE ECO Lab**.
2. In **Python Plugins**, under **Python Library**, select **Specify** and browse to the Python DLL,
   for example `C:\Program Files\Python313\python313.dll`. You only need to do this once.
3. In the **Plugin file** table, add the path to the plugin script and tick **Enable**.

The plugin script can be adapted to a project, but do so with caution: it controls what is exchanged
between the two models.

---

## Part 2: Input Preparation for MIKE SHE ECO Lab PGM

The Python package and notebooks in this folder prepare the input files for the PGM. They run outside
MIKE SHE, before the simulation.

### 🌱 What Does This Tool Do?

The input preparation tool processes:

- **Land use spatial data** (DFS2 format) containing numeric codes for different land cover types
- **Soil profile spatial data** (DFS2 format) and soil profile classification
- **Parameter templates** (CSV files) defining species-specific constants and initial conditions
- **Time series** (CSV files or DFS0 format) to generate gridded forcings files
- **MIKE SHE results** (`.dfs3`) and **MIKE SHE setup** (`.she`) to generate MIKE SHE setup with hotstart initial conditions

And generates:

- **Spatially distributed DFS2 maps** for each parameter
- **Per-cell wilting point / field capacity DFS2 stacks** from PreProcessor text files
- **Forcing DFS2 grids** from DFS0/CSV time series or from the shared `data-download-tool`

#### Key Features

- ✅ Automatic column detection with user confirmation
- ✅ Validation of all input files before processing
- ✅ Batch processing mode for automation
- ✅ Support for multiple parameter templates
- ✅ Spatial mapping based on land use and soil profile classification
- ✅ Land use and soil profile scopes are **independent** — supply either or both
- ✅ `Apply=0/1` supports to select which landuse would be applied without and with PGM.

---

### 📦 Installation

#### 1. Install `uv` (Python Package Manager)

`uv` is a fast Python package installer and environment manager. Install it following the instructions here: [https://docs.astral.sh/uv/getting-started/installation/](https://docs.astral.sh/uv/getting-started/installation/)

#### 2. Set Up the Environment

Navigate to the project directory and create the virtual environment with all dependencies:

```bash
cd "model-trains/MSHE-Ecolab-PGM"
uv sync --link-mode copy
```

**Note:** The `--link-mode copy` flag is required when working with OneDrive or other cloud-synced directories.

This command will:

- Create a virtual environment in `.venv/`
- Install all required packages (pandas, numpy, mikeio, jupyter, etc.)
- Set up the development dependencies

**Python version:** this project supports Python 3.10–3.13 and pins `3.11` in `.python-version` to
match CI. `uv` downloads that interpreter for you. Do not override it — several geospatial
dependencies publish no wheels for the newest Python and would be built from source against a
system GDAL.

**Shared dependency:** `pyproject.toml` installs the forcing repository helper from the sibling
`data-download-tool` folder in this repository (`../../data-download-tool`, editable), so Git is
not required — a ZIP download of the repository works, as long as the folder layout is kept.
Edits to `data-download-tool` take effect immediately; re-run `uv sync --link-mode copy` only if
its dependencies change.

---

### 🚀 How to Execute the Notebook

#### Notebook Selection

Choose the notebook based on your task:

| Notebook                                                   | Workflow                                                                            |
| ---------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| `notebooks/pgm_initial_condition_dfs2_map_generator.ipynb` | **A** — template-driven land use and soil profile map generation                    |
| `notebooks/pgm_soil_profile_setup.ipynb`                   | **B** — soil profile text files → per-cell wilting point / field capacity DFS2      |
| `notebooks/pgm_forcing_generator.ipynb`                    | **C** — DFS0/CSV time series → forcing DFS2 grids                                   |
| `notebooks/pgm_initial_condition_updater.ipynb`            | **D** — 3D UZ water-quality `.dfs3` → per-layer initial conditions in a `.she` file |

Each workflow is described under [Notebook Workflows](#-notebook-workflows) below.

#### Option 1: Using VS Code (Recommended)

0. **Install VS Code (free):**
   - Download and install from [https://code.visualstudio.com/](https://code.visualstudio.com/)

1. **Open the correct folder in VS Code:**

   > ⚠️ **Critical:** You must open the `model-trains/MSHE-Ecolab-PGM` folder itself as the workspace root in VS Code. If you open a higher-level parent folder (e.g., the repository root or `model-trains/`), VS Code **will not detect** the `.venv` Python environment and the Jupyter kernel will not appear in the kernel picker.

   **How to open the correct folder:**
   - Launch VS Code
   - Go to **File → Open Folder…** (or press `Ctrl + K`, `Ctrl + O`)
   - Browse to and select the `model-trains/MSHE-Ecolab-PGM` folder, then click **Select Folder**
   - Verify the VS Code Explorer sidebar shows `MSHE-Ecolab-PGM` as the top-level folder

   **Why this matters:**
   - VS Code discovers Python environments (`.venv/`) relative to the opened workspace root
   - The `.venv` created by `uv sync` lives inside `model-trains/MSHE-Ecolab-PGM/.venv/`
   - If your workspace root is a parent folder, VS Code won't look inside nested subdirectories for virtual environments, so the kernel won't be found

2. **Open the notebook:**
   - In the VS Code Explorer, navigate to `notebooks/` and click the notebook for your workflow (see [Notebook Selection](#notebook-selection))

3. **Select the Python kernel:**
   - Click on the kernel selector in the top-right corner of the notebook
   - Choose the `.venv` environment (e.g., `Python 3.11 (.venv)`) created by `uv sync`
   - If it does not appear, confirm you opened the correct folder (see step 1) and that you ran `uv sync` successfully

4. **Run the notebook:**

   **To run a single cell:**
   - Click the **▶️ Play button** on the left side of the cell, OR
   - Select the cell and press **`Shift + Enter`**
   - The cell will execute and move to the next cell

   **To run all cells:**
   - Click **Run All** in the toolbar at the top of the notebook, OR
   - Press **`Ctrl + Shift + P`** → Type "Run All Cells" → Press Enter

5. **Workflow:**
   - For `notebooks/pgm_initial_condition_dfs2_map_generator.ipynb`:
     - **Step 0**: Edit file paths in the configuration cell
     - **Step 0.1**: Run setup and validation
     - **Step 1**: Load land use + soil profile data and create mappings
     - **Step 2**: Process templates and generate DFS2 maps
     - **Step 3**: Verify output files

   - For `notebooks/pgm_soil_profile_setup.ipynb`:
     - **Step 1**: Set source folder/file names and output naming
     - **Step 2**: Build derived paths and optional parsing overrides
     - **Step 3**: Parse soil profile text files and save `profile_table.csv`
     - **Step 4**: Generate `grid_codes.dfs2` and per-cell FC/WP DFS2 outputs
     - **Step 5**: Save `summary.csv` and run diagnostics

#### Option 2: Using Jupyter Lab/Notebook

##### Method A: Using `uv run` (Recommended - No activation needed)

```powershell
# Windows PowerShell
uv run jupyter notebook notebooks/pgm_initial_condition_dfs2_map_generator.ipynb
```

```bash
# macOS/Linux
uv run jupyter notebook notebooks/pgm_initial_condition_dfs2_map_generator.ipynb
```

##### Method B: Activate environment first

**Windows PowerShell:**

```powershell
.venv\Scripts\Activate.ps1
jupyter notebook notebooks/pgm_initial_condition_dfs2_map_generator.ipynb
```

**macOS/Linux:**

```bash
source .venv/bin/activate
jupyter notebook notebooks/pgm_initial_condition_dfs2_map_generator.ipynb
```

**To run cells in Jupyter:**

- Click the **Run** button in the toolbar for each cell
- Or use keyboard shortcuts: **`Shift + Enter`** to run and advance

---

### 📁 Project Structure

```
model-trains/MSHE-Ecolab-PGM/
├── PythonPlugins/                          # Part 1: scripts loaded by MIKE SHE
│   ├── plugin.py                           # The plugin, selected in the MIKE SHE GUI
│   ├── wm_wrapper.py                       # Access to the water movement (WM) engine
│   └── wq_wrapper.py                       # Access to the water quality (WQ) engine
├── src/                                    # Part 2: input preparation package
│   └── plant_growth_module/
│       ├── __init__.py                     # Package entry point
│       ├── pgm_helper.py                   # Backward-compatible helper facade
│       ├── template_maps.py                # Workflow A: template-based mapping
│       ├── soil_profile_setup.py           # Workflow B: soil profile parsing, Task 4 outputs
│       ├── forcing_generator_native.py     # Workflow C: local DFS0/CSV -> forcing DFS2
│       ├── forcing_repository.py           # Workflow C: forcing pulled via data-download-tool
│       ├── initial_condition_updater.py    # Workflow D: 3D UZ WQ -> MIKE SHE .she initial conditions
│       └── common_utils.py                 # Shared DFS2 and utility helpers
├── notebooks/
│   ├── pgm_initial_condition_dfs2_map_generator.ipynb  # Workflow A
│   ├── pgm_soil_profile_setup.ipynb                    # Workflow B
│   ├── pgm_forcing_generator.ipynb                     # Workflow C
│   ├── pgm_initial_condition_updater.ipynb             # Workflow D
│   └── result-inspection/                              # See Result Inspection
│       ├── obs_res_compare_cernici.ipynb               # Results vs. field observations
│       └── plot_mikeshe_veg_cernizi_sz.py              # Depth profiles and time series at one cell
├── tests/                                  # pytest suite (also reads sample_data/)
├── sample_data/
│   ├── plant_growth_module/                # Templates, land use / soil profile DFS2, example model
│   ├── soil-profile-setup/                 # PreProcessor .txt + .DFS2 for Workflow B
│   └── pgm_forcing_generator/              # Example DFS0/CSV + multi-forcing timeseries_inputs.yaml
├── docs/
│   └── initial_condition_updater.md         # Workflow D design & usage
├── DISCLAIMER.md                            # Terms of use for the tool and its outputs
├── PGM User Guide_v1.0.pdf                  # Full user guide (background, workflows, usage)
├── .python-version                          # Pinned interpreter (3.11), matches CI
├── pyproject.toml                           # Project dependencies and ruff config
└── README.md                                # This file
```

> **Sample data is load-bearing:** the test suite reads from `sample_data/`. Do not rename or move
> those files without updating the fixtures in `tests/`.

---

### 📓 Notebook Workflows

#### A. Main Template Workflow

- Notebook: `notebooks/pgm_initial_condition_dfs2_map_generator.ipynb`
- Source: `template_maps.py`
- Use this when generating variable maps from template CSV files and land use/soil profile classification inputs.
- Each variable is routed to the land use grid or the soil profile grid by `STATE_VARIABLE_SCOPE`
  in `template_maps.py`; a template row's `TEMPLATE` column overrides that per row.
- The two scopes are independent — provide land use inputs only, soil profile inputs only, or both.
  A scope you leave blank is skipped, and maps that need it are reported as skipped rather than failing.
- Typical outputs: one DFS2 map per variable/species mapping rule.

#### B. Soil Profile Setup Workflow

- Notebook: `notebooks/pgm_soil_profile_setup.ipynb`
- Source: `soil_profile_setup.py`
- Use this when preparing Task 4 soil profile outputs from preprocessed soil profile text files and profile grid codes.
- Typical outputs:
  - `output_data/task4_pgm_soil_profile_setup/<run_name>/grid_codes.dfs2`
  - `output_data/task4_pgm_soil_profile_setup/<run_name>/wilting_point/*.dfs2`
  - `output_data/task4_pgm_soil_profile_setup/<run_name>/field_capacity/*.dfs2`
  - `profile_table.csv` and `summary.csv`

#### C. Forcing Generation Workflow

- Notebook: `notebooks/pgm_forcing_generator.ipynb`
- Sources: `forcing_generator_native.py` (local time series) and `forcing_repository.py` (downloaded)
- Two paths:
  - **Native** — convert local DFS0/CSV time series into DFS2 forcing grids. **One YAML file
    declares any number of forcings** (see `sample_data/pgm_forcing_generator/timeseries_inputs.yaml`):
    each named entry under `timeseries_inputs:` carries its own output DFS2, item name, EUM
    type/unit and per-grid-code series, and inherits anything it does not set from a `defaults:`
    block. The notebook loops over them and writes one DFS2 per forcing, so adding a forcing is a
    YAML edit, not a notebook edit — the notebook holds no per-forcing settings at all.
    Grid codes present in the grid DFS2 but absent from a forcing are **zero-filled**, not an
    error; only an entirely empty input set raises.
  - **Repository** — pull forcing (precipitation, temperature, PET, solar radiation) through the
    shared [data-download-tool](../../data-download-tool/README.md) at runtime.
    ⚠️ **Not yet usable:** this path needs a top-level `pgm_forcings:` section in the download tool's
    `dataset_catalog.yaml` mapping each forcing key to a `(category, subcategory, source_variable)`
    and an output filename. That section does not exist yet, so `load_pgm_forcing_library()` raises.
    Use the native path until it is added.
- Sub-daily series are snapped to midnight when at least 80% of intervals are 23–25 h apart.

#### D. Initial Condition Updater Workflow

- Notebook: `notebooks/pgm_initial_condition_updater.ipynb`
- Source: `initial_condition_updater.py`
- Use this to build MIKE SHE hotstart inputs: split a 3D UZ water-quality result (`.dfs3`) into
  per-layer DFS2 files and inject them into a `.she` (PFS) file as per-layer initial conditions for
  every matched WQ species.
- Inputs: a `.dfs3` result and the matching `.she` model file.
- Outputs: `Layer_<k>.dfs2` files in `<dfs3-stem>_splitted/`, a timestamped backup of the original
  `.she`, and an updated `.she`.
- Details and design rationale: [docs/initial_condition_updater.md](docs/initial_condition_updater.md).

---

### ⚙️ Configuration

#### Input Files Required

**Important Notes:**

- ✅ All file paths must be **absolute paths** (full paths)
- ✅ Column names are **case-insensitive** (uppercase and lowercase letters don't matter)
- ✅ Land use and soil profile are independent scopes — supply either or both, but each scope needs
  **both** its DFS2 grid and its classification template

##### 1. Land Use Spatial Data

**`LandUse.DFS2`**

- Binary spatial grid file containing numeric land use codes
- Each cell value represents a specific land cover/vegetation type

##### 2. Land Use Classification Mapping

**`LU_template.csv`** (or similar name)

- Maps numeric codes from the DFS2 file to plant species names
- **Required columns** (case-insensitive, one of each type):
  - **Code column**: `CODE`, `VALUE`
  - **Class/Species column**: `CLASS`, `SPECIESID`
- **Optional column**:
  - **Apply column**: `APPLY`, `USE`, `ACTIVE` (set `0`, `false`, `no` or `n` to force all
    landuse-based variables to zero for that class — use it for water and urban classes)

- **Example:**

  | CODE | CLASS       |
  | ---- | ----------- |
  | 1    | Oak_Forest  |
  | 2    | Pine_Forest |
  | 3    | Grassland   |

##### 3. Soil Profile Spatial Data + Classification

**`SoilProfile_gridcodes.dfs2`** and **`SP_template.csv`**

- Soil profile grid used for soilprofile-based initial conditions
- `SP_template.csv` maps soil profile codes to soil profile IDs/classes
- **Required columns** (case-insensitive):
  - **Code column**: `CODE`, `VALUE`
  - **Profile column**: `CLASS`, `SPECIESID`
- Profile lookup is deliberately forgiving: `SP1`, `1` and `1.0` all match the same profile, so you
  can mix styles between the template and the grid. The flip side is that renaming a profile in only
  one place mis-matches silently rather than erroring.

##### 4. Parameter Templates

**`Constants_template.csv`**, **`InitConditions_template.csv`** (one or more files)

- Define species-specific parameter values for each plant type
- **Required columns** (case-insensitive, one of each type):
  - **ID column**: `SPECIESID`, `SPECIES`, `ID`, `CLASS`
  - **Parameter/Variable column**: `CONSTANT`, `VARIABLE`, `KEY`, `NAME`, `PARAM`, `PARAMETER`
  - **Value column**: `VALUE`, `VAL`, `AMOUNT`
- **Optional columns**:
  - **Template/scope column**: `TEMPLATE`, `SCOPE`, `SOURCE` (values such as `landuse` or `soilprofile`)
  - **Type column**: `TYPE`, `MAPTYPE`, `MAP` (`1` = generate map, `0` = skip)

- **Example:**

  | SPECIESID   | CONSTANT | VALUE |
  | ----------- | -------- | ----- |
  | Oak_Forest  | LAI_max  | 5.5   |
  | Oak_Forest  | RD_max   | 2.0   |
  | Pine_Forest | LAI_max  | 4.8   |
  | Pine_Forest | RD_max   | 1.8   |

Working examples of all four input types live in `sample_data/plant_growth_module/`.

#### Processing Options

Configure these settings in the notebook's configuration cell (Step 0):

- **`AUTO_CONFIRM`**: Set to `True` for batch processing mode
  - Skips interactive confirmation prompts
  - Useful for automated workflows and repeated runs

- **`OUTPUT_DIR`**: Specify the output directory path
  - All generated DFS2 files will be saved here
  - Use absolute paths for reliability

---

### 🔧 Troubleshooting

#### Common Issues

**Import errors (e.g., `ModuleNotFoundError: No module named 'mikeio'`):**

- Ensure you've run `uv sync`
- Verify the correct kernel is selected in VS Code

**File not found errors:**

- Check that all paths in Step 0 use absolute paths
- Verify file names and extensions match exactly

**DFS2 reading errors:**

- Ensure `mikeio` is compatible with your MIKE Zero version
- Check that DFS2 files are not corrupted

**`Time step is 0.0 seconds` warning when writing DFS2:**

- Expected and harmless. Static maps have no time dimension, but `mikeio` requires a time axis, so
  the writers add a single zero-length step. The helpers suppress this specific warning.

**OneDrive sync issues:**

- Always use `uv sync --link-mode copy` when working in OneDrive folders

**Forcing repository import errors:**

- `forcing_repository.py` loads the `data-download-tool` source at runtime and probes for
  `core/downloader.py` and `analysis/catchment.py`. If those moved, re-run
  `uv sync --link-mode copy` to reinstall the sibling `data-download-tool` folder.

**Column names not recognized in template files:**

- The tool automatically detects columns but only supports specific names (see Configuration section)
- If your CSV files use different column names, you have two options:

  **Option 1: Rename columns in your CSV files** (Recommended)
  - Open the CSV file in Excel or a text editor
  - Rename the columns to one of the supported names listed in the Configuration section
  - For example, if you have a column named `PlantType`, rename it to `SPECIESID` or `CLASS`

  **Option 2: Add support for new column names in the code**
  - Open [src/plant_growth_module/template_maps.py](src/plant_growth_module/template_maps.py)
  - Find the column name lists at the top of the file (`VAL_COLS`, `CLASS_COLS`, `APPLY_COLS`,
    `ID_COLS`, `VALUE_COLS`, `KEY_COLS`, `TEMPLATE_COLS`, `TYPE_COLS`)
  - Add your custom column name to the appropriate list
  - Example: if your file uses `PlantType` for the species, add it to `ID_COLS`

---

## Result Inspection

After a coupled simulation, users can use the two scripts in `notebooks/result-inspection/` to check the
results. They use the same Python environment as Part 2 (see [Installation](#-installation)).

| Script | Use it to |
| ------ | --------- |
| [`obs_res_compare_cernici.ipynb`](notebooks/result-inspection/obs_res_compare_cernici.ipynb) | Compare PGM results with field observations |
| [`plot_mikeshe_veg_cernizi_sz.py`](notebooks/result-inspection/plot_mikeshe_veg_cernizi_sz.py) | Plot every result variable through depth and time at one grid cell |

Both were written for the Cernici model and are starting points, not a general tool: edit the
settings in the script before running it on another model. 

### Compare Results with Observations

Currently, `obs_res_compare_cernici.ipynb` reads the `*_WQ_3DUZ.dfs3` result file and compares it with processed
observations for:

- Harvested biomass (annual values per crop)
- Actual and reference evapotranspiration
- LAI and root depth
- NH4 and NO3 in porewater (suction cups and lysimeters)

Depending on the study site, users can create their own observations and change the Jupyter notebook where necessary.

1. In the **User-defined arguments** cell, set `Obs_dir` (observations), `Res_dir` and `Res_filepath`
   (results).
2. Choose the comparisons to run in `obs2compare`.
3. If needed, change which result variable is matched to which observation in `crops2compare`,
   `ET2compare`, `eo2compare` and `porewater2compare`. For porewater, also set `lysimeter_layer` and
   `suctioncup_layer` to the model layers at the sampling depths.
4. Run all cells. Plots (`.png`) and compared series (`.dfs0`, plus `.dfs2` for LAI and root depth)
   are saved in `ObsResCompare/` next to the result file.

> [!WARNING]
> Each run **deletes the existing `ObsResCompare/` folder** before writing new results. Copy anything
> you want to keep, and never point `Output_dir` at a folder that holds other files.

### Plot Results at One Location

`plot_mikeshe_veg_cernizi_sz.py` reads all `.dfs3` files in a MIKE SHE result folder, both water
movement and water quality, for the unsaturated and saturated zones.

1. At the top of the script, set:
   - `i_data`: the MIKE SHE result folder (`<model>.she - Result Files`)
   - `loc_x`, `loc_y`: the grid indices of the cell to plot, counted from 0
   - `no_uz_layer`: the number of unsaturated zone layers in the model
2. Set `depth` (unsaturated zone) and `depth_sz` (saturated zone) to the model's depth range. They only
   label the depth axis and default to 0–5 m and 0–10 m.
3. Run the script from `model-trains/MSHE-Ecolab-PGM`:

   ```bash
   uv run python notebooks/result-inspection/plot_mikeshe_veg_cernizi_sz.py
   ```

Output is saved in a `png/` folder inside the result folder:

| Folder | Content |
| ------ | ------- |
| `png/profile/` | Contour plots of each variable over depth and time |
| `png/TS/` | Time series for the top layers: four in the unsaturated zone, two in the saturated zone |
| `png/dfs0/` | The extracted time series, one `.dfs0` file per layer |

---

## 📝 License

This project is part of the PHISHES research initiative. See [LICENSE](../../LICENSE).
