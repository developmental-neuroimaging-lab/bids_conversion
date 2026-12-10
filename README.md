# Lebel Lab Bids Conversion Tools

These scripts aim to facilitate reproducible, comprehensive conversion of MRI data from Lebel Lab studies across Calgary and other sites. The tools are developed to track and manage the differences introduced by changes in protocol and acquisition of data across multiple sites and scanners. Due to such differences some images from the same modality are given different labels depending on the details of the acquisition (i.e. acq-b900_dwi.nii.gz vs. acq-multishell_dwi.nii.gz).

These tools were developed by Bryce with the expectation he'll be the primary user. Any feedback or use by other users is greatly appreciated to improve the applicability of these tools across the lab.

**Contact:** Any questions should be directed to blgeerae@ucalgary.ca.

## Installation

Download and unzip the toolset somewhere on your local computer.

**Dependencies**
- python 3.10+
- pydicom (python library)
- openpyxl (python library)
- dcm2bids v3.2.0+
- dcm2niix

## Expected File Structure + Resources

1. Connection to Skoki/BIDS, Rundle/Studies, & Rundle/PFiles volumes.
    - *Possibly: Connection to SFMRRC/Datasets for find_exam_ids.py*

2. BIDS directory containing the following key files + folders
    ```text*
    <CL_PDP>/
    ├── code/
    │   └── <study_config>.json             🅰️ required                 
    │   └── conversion/processing logs output here
    ├── sourcedata/
    │   └── study-code_sub-ses_mapping.csv  🅱️ required
    │   └── synthetic_subjects              🚀 (optional, for testing)
    └── sub-##/
        └── ses-##/
            └── anat/
            └── dwi/
            └── fmap/
            └── func/
            └── mrs/
            └── perf/
    ```
    * *Stuff in < > means this is a placeholder name*
3. 🅰️ Config file entry example with some explanations
    ```text
        "id": "3m5y_ihmt_rage_raw", <- for internal use
        "datatype": "anat",         <- modality folder label
        "suffix": "T1w",            <- suffix given to .nii.gz and .json
        "custom_entities": "acq-ihmtraw", <- extra label if more info is needed in filename
        "criteria": {
            "SeriesDescription": {
            "any": [                <- can catch multiple SeriesDescriptions
                "IHMT RAGE 2*m",
                "IHMT RAGE*optional"
            ]
        }
    ```
4. 🅱️ Study-code_sub-ses_mapping.csv (a.k.a the "mapping csv")
    * ‼️ This resource must be manually constructed and updated.
    * ‼️ This is our permanent reference for which dicom folder belongs to which subject/session so be sure it's correct.
    * Column names and contents must match the intended format, as this mapping csv is referenced and modified by many of the scripts here
    * Order of contents is not important, so long as each dataset that you would like to convert is documented.
    * Note: ExamID is automatically filled in by ...find_exam_ids.py
    * Example Contents:
        | ExamID | Source Directory | Original Folder Name | Site | Subject Folder | Session Folder | Notes |
        |--------|------------------|----------------------|------|----------------|----------------|-------|
        | 16772 | /Volumes/Studies/CL_ACH_PDC19P | 1002-A-PDCP22_109-20220123 | site-Calgary | sub-1002a | ses-02y | ... |
        | 11707 | /Volumes/Studies/CL_ACH_PDC19P | 10069-A-PDCP21_066-2021021 | site-Calgary | sub-10069a | ses-01y | ... |
        | 13216 | /Volumes/Studies/CL_ACH_PDC19P | 10192-A-PDCP23_020-20230204 | site-Calgary | sub-10192a | ses-03y | ... |

## Usage

Note scripts are currently developed for PdP Calgary data only, to be expanded later on. The intended flow of these scripts is:

- #### Manual: complete your 🅱️ study-code_sub-ses_mapping.csv file (see above)
- #### Gather study dicom filenames and metadata to set up config file
    - create_raw_dicom_filenames_inventory.py
    - create_synthetic_subjects.py
- #### Manual: Review dicom inventory, set up config rules, test conversion on synthetic subject(s)
- #### Run BIDS conversion once config file is established
    - **pdp_bids_conversion.py** <-- the main conversion script
    - Spectroscopy tools:
        - pdp_find_exam_ids.py
        - pdp_copy_pfiles_raw_to_sourcedata.py
        - pdp_copy_pfiles_sourcedata_to_bids.py
    - pdp_bids_conversion_audit.py

**General Usage:** run in terminal with
```python
python <script name>.py [optional input arguments] [--dry-run]
```

## Script Details + Logic

<details>
<summary>create_raw_dicom_filenames_inventory.py</summary>

```text 
python create_raw_dicom_filenames_inventory.py --mapping <csv filepath> --studies-root <Rundle filepath> --enrich-in-place --sessions <ses-01y ses-02y etc> --output <xlsx filepath>
```

- Description: Reviews all dicom datasets in a given study directory to generate a full inventory of dicom filenames and some useful metadata. This inventory is a key reference to set up a BIDS config.json file that will convert all image modalities of interest, and helps ensure images aren't missed if there are multiple naming patterns, changes in metadata or protocol over time.

- Inputs:
    - --mapping: filepath to study-code_sub-ses_mapping.csv
    - --studies-root: filepath to PACS archive (eg. Rundle/Studies/CL_ACH_PDC19P)
    - --enrich-in-place: flag to read DICOM headers for each filename type, and add key metadata to output inventory to help distinguish filetypes within the config file.
    - --sessions: list of time points to add enriched metadata to
    - --output: path to where you would like inventory to be saved, include filename in the input
    - *--enrich-sessions: meant to copy sample data for each filename, this is obsolete*

- Outputs: calgary_raw_pacs_dicom_inventory.xlsx

- Script Logic:
    1. Read the mapping CSV to pull BIDS subject and session labels, and the name of the dicom directory in Rundle/Studies (PACS archive)
    2. Pull dicom zip archive names (excluding sequence order counter and .zip suffix to get a regular filename) and fill out inventory of all archive names, separated by BIDS session (separate list for ses-01y, ses-02y, etc)
    3. Write the output inventory. The output includes one sheet per BIDS session identified in the mapping csv and a list of all filenames contained within any subject folder for that time point. Examples of which subject had each filename contained within are included.
    4. *If --enrich-session: copy example dicom zip for each file type to a folder for testing. **Don't do this**, I'm logging here for reference but this has been replaced by create_synthetic_subjects.py.*
    5. If --enrich-in-place: For each session argument included, read PACS dicom headers in place and add key metadata (SeriesDescription and others) to each filename row. Also report how many unique entries are present for each field (hopefully 1).
    6. Validate inventory and report where it has been saved.
</details>
<details>
<summary>create_synthetic_subjects.py</summary>

```text 
python create_synthetic_subjects.py --workbook <dicom filename inventory> --output-root <output directory>
```

- Description: Gathers all dicom image filenames from a study time point into a single folder to facilitate dcm2bids conversion testing. Includes a reference of which subject the dicoms came from.
- Inputs: 
    - --workbook: path to the raw_pacs_dicom_inventory.xlsx produced by create_raw_dicom_filenames_inventory.py.
    - --studies-root: Rundle PACS study archive path
    - --output-root: Directory where per-session synthetic subjects are created
    - --dry-run: Report planned copies without writing any files.
- Outputs: One copied PACS zip archive for each filename found, saved into folders for each separate session included in the mapping csv, along with source_inventory.csv logging where each archive came from.
- Script Logic:
    1. Open the inventory sheet (see --workbook), check that each session hard-coded into the SESSION tuple has a tab in the inventory sheet with filename and PACS source folder columns.
    2. Copy one of each archive from the first PACS source folder entry to the output folder, record any failed matches as missing in source_inventory.csv.

</details>
<details>
<summary>pdp_find_exam_ids.py</summary>

```text 
python pdp_find_exam_ids.py --mapping-csv --dataset-root [--apply]
```

- Description: Pulls dicom folder names from mapping csv, finds matching dicom dataset on SFMRRC/Datasets/"Study Folder", pulls the ExamID for that participant from the foldername on SFMRRC/...
- Inputs:
    - --mapping-csv: filepath to study-code_sub-ses_mapping.csv
    - **--apply**: enables writing ExamIDs to the mapping csv, should only used with a mapping csv backup and after a dry-run review
    --dataset-root: filepath to SFMRRC PACS folder for the study, repeat this flag if there are multiple folders (i.e. PDC19P and BEAM)
- Outputs: 
    1. Mapping CSV with ExamID column filled for unique matches, existing values are never changed.
    2. Mapping CSV.<timestamp>.bak: backup of the mapping CSV, created before any write. Written only when a cell is updated.
    3. <Study>_exam_id_lookup_log.csv: log of examID mapping results for review
- Script Logic:
    1. Confirm Skoki and SFMRRC volumes mounted
    2. Read mapping CSV, pull dicom folder name for each subject, identify scan date, study code (PDCP24_006), and participant ID (555-A) from dicom folder name.
    3. Find the best match for dicom folder in SFMRRC/Datasets/. Scan date must match, participant ID and study code both matched is rated higher than a folder with only study code or only participant ID. SFMRRC folders must end in exactly five digits (that's the ExamID, should always be there).
    4. Output per-row results and status counts to the log csv (new runs append new rows every time, messy).
    5. Write ExamIDs for each matched folder to mapping csv (only done when --apply flag is included in command)
</details>
<details>
<summary>pdp_copy_pfiles_raw_to_sourcedata.py</summary>

```text 
python pdp_copy_pfiles_raw_to_sourcedata.py --mapping-csv [--dry-run]
```

- Description: Finds PFiles from Rundle/PFiles for participants--as identified by their ExamID--and copy all contents to BIDS/sourcedata directory, into PFiles/sub-##/ses-##/. Also pulls Screen Saves associated with PROBE datasets to the same sourcedata folder, renaming them to BIDS compatible conventions along the way.
- Inputs:
    - --mapping-csv: Currently hard-coded in script.
    - --dry-run: show planned copies and conversions without executing anything.
- Outputs:
    - sourcedata/site-Calgary/PFiles/sub/ses/exam folder: copy of PFiles folder contents that we can safely manipulate
    - sourcedata/site-Calgary/PFiles/sub/ses/screen_save[.nii.gz/.json]
    - PDP_Pfiles_to_sourcedata_copy_log.csv: results of PFile and screen save search and copies.
    - ~/Desktop/PDP_screen_saves/"sub"_"ses"/: scratch copies from screen save dcm2niix conversion, not deleted after the run currently.
- Script Logic:
    1. Read the mapping CSV, validate ExamID contents, subject, session, and scan date info.
    2. Index SFMRRC PFiles to find folder whose name contains EXAM[ExamID] and the correct scan date.
    3. Copy PFiles to sourcedata (if only one ExamID match found on SFMRRC).
    4. Check Rundle PACS for original dicom folder, find all \*PROBE\*.zip archives, add 20000 to the sequence order counter to find the paired screen saves, copy them to sourcedata PFiles folder as well. It's hard coded to ignore Screen saves 20002 (always localizer) and "Stacked Screen Save" archives.
        - Copying screen saves = copy zip to Desktop, unzip and dcm2niix, copy .nii.gz and json to sourcedata.
    5. Output the log CSV.
</details>
<details>
<summary>pdp_copy_pfiles_sourcedata_to_bids.py</summary>

```text 
python pdp_copy_pfiles_sourcedata_to_bids.py --mapping-csv [--dry-run]
```

- Description: Copies PFiles staged by pdp_copy_pfiles_raw_to_sourcedata.py, and Screen Saves, from sourcedata/PFiles into each BIDS/sub-##/ses-##/mrs/ folder. Note that none of the contents of /mrs/ are BIDS-compatible. We put them there to have all raw study imaging in the same place.
- Inputs:
    - --mapping-csv: Currently hard-coded to PDP mapping CSV
    - --dry-run: Describe planned copy actions without writing the log.
    - Staged sourcedata: hard-coded, needs to adjust to be more universal.
- Outputs:
    - sub-##/ses-##/mrs/sub-##_ses-##_nuc-1H_voi-acc[_run-##]_svs.7: PFile! ACC is currently a hard-coded label, will need to figure out how to label for other studies with multiple voxel locations.
    - *_screensave.nii.gz and *_screensave.json: copied Screen Save pairs
    - PDP_Pfiles_to_BIDS_log.csv
- Script Logic:
    1. For each sub/ses in mapping-csv, check for PFiles in sourcedata/PFiles/sub/ses.
    2. Copy all .7 files (PFiles) in sourcedata to BIDS/sub/ses/mrs folder. If multiple PFiles exist, add run-## labels based on sequence order (this won't work for multiple voxel location datasets).
    3. Copy Screen Saves, names defined in the previous script, to the session mrs folder as well.
    4. Log results to PDP_Pfiles_to_BIDS_log.csv.
</details>
<details>
<summary>pdp_bids_conversion.py</summary>

```text 
python pdp_bids_conversion.py --mapping-csv [--dry-run]
```

- Description: Convert raw DICOM sessions listed in the mapping CSV into BIDS format with dcm2bids. Log conversion results, and skipped sessions logged as "converted" on successive runs.
- Inputs:
    - --mapping-csv: filepath to study-code_sub-ses_mapping.csv
    - dcm2bids config file (no input arg right now)
    - --report: reviews modalities which have failed conversion by copying .zip archives for modalities marked as missing from the BIDS destination to a local workspace, unzipping archives, and reading dicoms to look for incomplete images. Criteria used are: fewer slices than prescribed by ImagesInAcquisition, or missing InstanceNumber values. Results are printed to terminal only. Errors are added in the conversion log to the images_suspected_incomplete column.
    - --dry-run: report planned actions for review
    - --force SUB/SES: forces reconversion for a subject/session even if conversion is marked as successful in the conversion log output.
    - --limit N: only process the first N subjects
- Outputs:
    - BIDS .nii/.json pairs for all modalities that can be successfully parsed
    - Log file: bids_pdp-reconvert_2026_log.csv
- Script Logic:
    1. Read mapping CSV and check any previous logs for successful conversion logs (those sub/ses isntances will be skipped).
    2. Report configuration for the run: eligible count, PACS directories, workspace, config, BIDS destination, log path, and merge rule.
    3. Convert nii to BIDS:
        - Copy source folder in full to temporary workspace (Desktop/Projects/BIDS_workspace).
        - Extract ZIP archives recursively.
        - Parse raw modalities from dicom folder names.
        - Run dcm2bids with config file, pointed at the temporary directory.
        - Merge outputs into Skoki/BIDS destination, copy only files whose path or file size differs from destination contents.
    4. Log results!
</details>
<details>
<summary>pdp_bids_conversion_audit.py</summary>

```text 
python pdp_bids_conversion_audit.py --args
```

- Description: Compares PACS dicom datasets to BIDS outputs, validates whether each dicom image matches a dcm2bids config rule, and if so if the image exists in the corresponding BIDS directory. Writes an extensive Excel report, does not convert or modify any files.
- Inputs:
    - --mapping-csv: Currently hard coded
    - --config: dmc2bids config. Currently hard-coded
- Outputs:
    - Excel audit: bids_pdp-reconvert_2026_audit.xlsx (2 sheets, separating images that should be converted with those that are expected to be excluded).
- Script Logic:
    1. Pull info from mapping CSV.
    2. Read contents of a BIDS sub/ses, log all nifti/json pairs and .7 Pfiles
    3. Inventory every .zip archive in the dicom sourcedata, read dicome header metadata.
    4. For each series, check for match between SeriesDescription / other metadata with config file rules, then look for BIDS outputs with the correct SeriesNumber, data type, image suffix, and sidecar metadata rule.
    5. Assign a status and list other context in audit log.
    6. Output audit log.
</details>