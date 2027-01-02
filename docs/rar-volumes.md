# Multipart RAR5 compatibility on Windows

For some short final volumes, Windows reports a checksum failure even when all data is intact. Lanes supplies 512 bytes of read-ahead in memory after the final end marker. These bytes are never written to the source parts or included in the extracted file.

This compatibility path requires one stored (uncompressed) RAR5 file spanning two or more consecutive volumes. The last part must be shorter than 512 bytes. Smaller sets use a memory snapshot. When the preceding parts exceed 2 MiB minus 512 bytes, Lanes streams them in chunks and separately validates the short tail. Simple Windows file headers must agree across parts. Lanes verifies each non-final packed CRC and the final whole-file CRC as described in the [RAR5 file header specification](https://www.rarlab.com/technote.htm). Cancellation is checked between parts.

The reader supports up to 4096 volumes. Lanes rechecks the ordered volume names and file information after listing, before extracting and just before publishing. If a part appears, disappears or changes, open the archive again to confirm the new contents. A competing change can still occur after the last check.

Other layouts depend on the installed Windows archive reader. This change does not add support for encrypted archives, new compression methods or reconstruction of missing parts.

Run the offline checks with `python -B tests/run_checks.py --strict archive_reader archive_policy archive_queue`. Generated inputs include 3, 4 and 130 volumes and exercise multi-byte volume numbers, damaged middle headers, limits and cancellation. These tests do not establish compatibility with every third-party archiver.
