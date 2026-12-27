# PKG Signer (PS3 HEN Toolkit V17)

An **experimental** tool for signing development PKG files (fSELF) exported from your own Unity projects so they can be installed on a PS3 running HEN.

Not intended for commercial games.

## Requirements

- Windows
- Python 3 (`py` launcher)
- `make_npdata` and `scetool` (TrueAncestor), obtained separately. See [tools/LEEME.md](tools/LEEME.md).

## Usage

1. Copy the original PKG file into `input/`.
2. Run `CONVERTIR.bat`.
3. Install `exports/<game>/<version>/*_SIGNED.pkg` on your PS3.

## Command-line options

| Option | Description |
|---|---|
| `-all` | Converts all PKG files in `input/`. |
| `-file PATH` | Converts a specific PKG file. |
| `-extract PATH` | Extracts the package contents only. |
| `-check` | Checks whether the required tools are available. |
| `-clean` | Removes temporary files. |
| `-ftp` | Also creates a folder for FTP transfers. |

## What's new in V17

- Batch conversion of multiple PKG files.
- Automatically skips `_SIGNED` packages in the input folder.
- Warns if the PKG is not the original package.
- Displays a summary after conversion.
- Creates the FTP folder only when `-ftp` is specified.

## Compatibility and testing

The method has only been tested on PS3 with Unity 5.4.0b3. The Windows toolkit has not been tested yet.
