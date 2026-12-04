# Secondary formats in the original PC Arcade Edition

## Level ZIPs on the disc

**High confidence:** the installed game’s level loader uses the DATs. The six ZIPs can be excluded from the editor’s asset inputs. **Unresolved:** the purpose of the DB members and any relationship to protection of the original pressed disc.

Wine’s `msidb` export of the MSI File table contains 246 rows, including common.dat, all six level DATs, CDCOPS.DLL, HyperBowl.exe and the QZ_ and W_X companions. No ZIP or DB appears. Media lists one loose-file medium (last sequence 246, empty cabinet). RemoveFile and the eight CustomAction entries contain no ZIP/DB reference. The installed game directory contains neither extension.

A case-insensitive ASCII and UTF-16LE search finds neither extension in the unpacked game, the supplied launcher, CDCOPS.DLL or HYPERBOW.QZ_. The unpacked game does contain level1.dat. Hyperbowl.W_X has a three-byte ASCII coincidence at offset 606266 surrounded by binary data, with no level name. The launcher references HYPERBOW.QZ_ and identifies itself as a CD-Cops emulator. Its 26,112 bytes match the copy inside the available ISO, while the MSI expects a 243,328-byte executable. This limits conclusions about the original retail launcher. Static filename searches also cannot detect sector reads or synthesized filenames.

CD-Cops’ vendor describes a physical disc fingerprint and an executable wrapper. It does not identify game-specific filler files. Disc padding is plausible given the volume and distribution below, but encrypted or already compressed data could look similar. No direct evidence ties these files to CD-Cops. [Link Data Security’s CD-Cops description](https://www.linkdatasecurity.com/protecti.htm)

Each ZIP holds one deflated, unencrypted ZIP member named levelN.db. Each length is a multiple of 1024 bytes. All six have distinct first bytes, hence zero shared prefix with level1. Compressed members are slightly larger than the originals. The following measurements use the complete decompressed member for frequency statistics and the first MiB for serial correlation and coincidence tests.

| Level | Bytes | Initial bytes | Entropy (bits/byte) | Chi-square (255 df) | Lag-1 correlation | Peak byte coincidence, lags 1–256 |
|---|---:|---|---:|---:|---:|---:|
| 1 | 57040896 | d89f8287628e072f | 7.99999663 | 266.11 | +0.00027 | 0.004047 |
| 2 | 93893632 | eae92e235644bc9c | 7.99999779 | 287.93 | −0.00107 | 0.004127 |
| 3 | 62430208 | c0a041346f9591fc | 7.99999692 | 266.66 | −0.00013 | 0.004107 |
| 4 | 62251008 | 5c2450a6be7d5853 | 7.99999740 | 224.82 | +0.00042 | 0.004129 |
| 5 | 102244352 | ef23b0ec4586d493 | 7.99999816 | 260.53 | −0.00049 | 0.004071 |
| 6 | 61037568 | f9d13b01c906506e | 7.99999717 | 239.64 | +0.00034 | 0.004031 |

Independent uniform bytes have a coincidence probability of 0.00390625. The peaks occur at different lags (183, 156, 88, 11, 198, 168). There is no convincing repeating-key XOR period over biased plaintext in that range. Testing every constant XOR and additive byte key, including inversion, against ZIP, RIFF, SQLite, big-endian TIFF, GX, PNG and ACAnimation prefixes found no matches. The tests characterize the distribution and cannot identify a cipher. Reproduce with `python tools/re/misc_db_stats.py "$HB_DATA"` (NumPy).

## BWL images

All 110 are ordinary TIFFs. **105 are little-endian and five big-endian**. Compression tag 259 is 5 (LZW) in 109 files. The 800×600 loading screen uses 1 (uncompressed). Pillow decodes the complete corpus. Modes include RGB, grayscale, palette and four-sample RGB. The two black shadow images have meaningful fourth channels and matching grayscale mattes. The color-change gradient has an untagged, entirely zero fourth sample; the PNG exporter keeps its visible RGB data.

The PNG export in the ignored research/png directory includes every source and 41 RGBA composites under paired/. Matching uses the same stem or a shared matte for numbered button frames. Convert the matte’s displayed color to grayscale, including palette lookup, then replace alpha (white opaque). Partial opacity matters for shadows and inactive buttons. Visual inspection of a contact sheet confirmed legible UI labels, correctly oriented lanes, textured balls, glyph atlases and clean button cutouts. The composites represent explicit filename matches; no inferred mask assignments were necessary for the raw exports.

## GX 2.02 text

All 57 GAFs, 3 GOFs, 8 GMFs, 13 GRPs and 8 LGTs are ASCII GX text, independent of extension capitalization. Each starts with the declarations `filetype gx;` and `version 2.02;`. The reader preserves comments, whitespace, number spellings, path strings and declaration order. It parses nested delimiters and exposes direct statements without loading include targets. External TPL files are unnecessary for structural editing.

| Extension | Shipped content |
|---|---|
| GAF | Animation name, frame count and array of frames. Frames carry named object poses, visibility and matrix/RST data. |
| GOF | Body geometry and object declarations. KILL.GOF includes vertices and face data. |
| GMF | Named materials, platform/render blocks, colors and texture metadata including authoring paths. |
| GRP | Include lists connecting cameras, lights and objects. |
| LGT | Light templates and instantiated parameters such as brightness, RGB, position or direction. |

Parentheses delimit records, angle brackets delimit array contents, and square brackets mark array fields. Semicolons terminate scalar entries and matrix rows. Record closers can stand without a trailing semicolon. Hash comments run to end of line. Quoted names can contain punctuation. Numeric fields include scientific notation.

## REC transform recordings

All 23 files can be walked exactly to EOF using these little-endian fields. High confidence in byte layout. A file starts with a float32 recording duration in seconds. Tracks follow consecutively with no global count.

| Track-relative offset | Bytes | Interpretation |
|---:|---:|---|
| 0 | 11 | ASCII CAnimation plus NUL. The apparent preceding A in some string dumps belongs to the recording duration. |
| 11 | 50 | NUL-terminated object name followed by opaque bytes, sometimes containing fragments of earlier names. Preserve the whole region. |
| 61 | 1 | Track flag, copied to animation object offset 0x38; meaning unresolved |
| 62 | 3 | Padding, sometimes containing the first three bytes of the name |
| 65 | 4 | float32 track duration, close to the file duration |
| 69 | 4 | uint32 sample count |
| 73 | 52 × count | Consecutive pose samples |

The unpacked executable’s track writer at VA 0x44f7e0 writes the 11-, 50-, 1-, 3-, 4- and 4-byte fields in that order, then writes one 0x34-byte record per sample. The reader at 0x44f971 consumes the same fields and forces the first byte after each transform to 1 in memory.

Each sample begins with 12 float32s. Values are consistent with three 3D basis vectors followed by XYZ translation. Four further bytes follow each transform. Their exact engine semantics and the basis convention are unverified. Timing is approximately 30 samples/s. The first 01-0000 track has 578 samples. The next track begins at file offset 30133. Track counts by filename prefix 01–06 are 12, 39, 33, 61, 12 and 52. These record camera, ball, pins and moving scenery. In particular, 03 contains Ship and cannonballs, and 04 contains manholes and traffic objects. Use names when associating recordings with scenes. Their exact triggering conditions in the frontend remain unverified.

## FNT atlas metrics

Both MEZZ fonts are annotated decimal text with CRLF endings. Their atlases are 256×256 and 64×64. The six header integers give width, height, first and last ASCII code (33–90 inclusive), fallback advance and inter-character spacing. Each row has a count of **present glyphs**, baseline Y, ascent and descent. Following left/right X pairs advance through ASCII slots, including zero-width placeholders that do not consume the row count. Both fonts contain 43 present glyphs. The row supplies the vertical bounds (baseline minus ascent, baseline plus descent). A literal <<EOF>> line terminates the file. The parser preserves original annotations on serialization.

## Installed topscores.dat

The observed 641-byte save starts with three little-endian 16-bit values (0xb1ff, 1, 9). At offset 6 there are 80 little-endian 16-bit scores in eight groups of ten. At offset 166 follow 80 corresponding byte-length-prefixed names, ending exactly at EOF. Names with zero length align with score 999 (empty entry). The populated middle groups have descending scores. Confidence is high for this layout and lower for the header meanings and lane assignment. File length depends on name lengths.

## Commands

Set PYTHONPATH=tools. The PNG command needs Pillow. GX, REC and FNT use the standard library.

```sh
python -m hbtools.misc info "$HB_DATA/01-0000.rec"
python -m hbtools.misc roundtrip "$HB_DATA/CABLE_1.GAF" /tmp/cable.gaf
python -m hbtools.misc png "$HB_DATA/yes.bwl" /tmp/yes.png --matte "$HB_DATA/yes-matte.bwl"
HB_DATA="$HB_DATA" python -m unittest discover -s tests -p test_misc.py -v
```
