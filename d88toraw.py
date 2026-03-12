#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# D88 floppy disk image extractor
# Copyright 20260313a Hiroaki GOTO as GORRY
#

import sys
import os
import argparse
import struct

# -----------------------------------------------------------------------------
# D88 definitions
# -----------------------------------------------------------------------------

D88_HEADER_SIZE = 0x2B0
D88_TRACK_OFFSET_TABLE_START = 0x20
D88_MAX_TRACKS = 164

# -----------------------------------------------------------------------------
# D88 to Raw converter class
# -----------------------------------------------------------------------------

class D88ToRaw:
    """
    D88 to Raw image converter class
    """

    def __init__(self):
        self.args = None
        self.d88_data = None
        self.header = {}
        self.track_offsets = []

    def parse_args(self):
        """
        Parse command line arguments
        """
        parser = argparse.ArgumentParser(
            description="D88 floppy disk image extractor",
            add_help=True,
        )

        parser.add_argument("input_d88", help="Input D88 image file")
        parser.add_argument("output_raw", nargs='?', default=None, help="Output raw image file")
        parser.add_argument("-a", "--all", action="store_true", help="Show all information")
        parser.add_argument("-s", "--start-track", type=int, default=0, help="Start track number")
        parser.add_argument("-e", "--end-track", type=int, default=None, help="End track number")
        parser.add_argument("-q", "--quiet", action="store_true", help="Suppress all output")
        parser.add_argument("-n", "--no-write", action="store_true", help="Do not create raw image (dry run)")
        parser.add_argument("-v", "--even-track", action="store_true", help="Extract even-numbered cylinders only")
        parser.add_argument("-o", "--odd-track", action="store_true", help="Extract odd-numbered cylinders only")

        self.args = parser.parse_args()

        if self.args.even_track and self.args.odd_track:
            parser.error("argument --even-track (-v): not allowed with argument --odd-track (-o)")

    def load_d88(self):
        """
        Load and parse the D88 file
        """
        try:
            with open(self.args.input_d88, "rb") as f:
                self.d88_data = f.read()
        except FileNotFoundError:
            print(f"Error: Input file not found: {self.args.input_d88}", file=sys.stderr)
            return False
        except IOError as e:
            print(f"Error: Failed to read file: {e}", file=sys.stderr)
            return False

        # Parse header
        header_bytes = self.d88_data[:D88_HEADER_SIZE]
        if len(header_bytes) < D88_HEADER_SIZE:
            print("Error: D88 file is too small to be valid.", file=sys.stderr)
            return False

        self.header['name'] = header_bytes[0:17].strip(b'\x00').decode('ascii', 'ignore')
        self.header['disk_type'] = header_bytes[0x1B]
        self.header['disk_size'] = struct.unpack('<I', header_bytes[0x1C:0x20])[0]
        
        # Parse track offset table
        self.track_offsets = list(struct.unpack('<' + 'I' * D88_MAX_TRACKS, header_bytes[D88_TRACK_OFFSET_TABLE_START:]))

        # Determine effective number of tracks
        self.num_tracks = 0
        for i, offset in enumerate(self.track_offsets):
            if offset > 0:
                self.num_tracks = i + 1
        
        # Default end_track is now set in validate_options after it's been checked
        # if self.args.end_track is None:
        #     self.args.end_track = self.num_tracks

        if not self.args.quiet:
            print(f"Disk Name: {self.header['name']}")
            print(f"Disk Size: {self.header['disk_size']} bytes")
            print(f"Disk Type: 0x{self.header['disk_type']:02X}")
            print(f"Tracks: {self.num_tracks}")

        return True

    def validate_options(self):
        """Validate options against D88 properties."""
        num_tracks = self.num_tracks
        MAX_TRACKS_2D = 84
        
        # Determine effective end track, defaulting to file's track count if not specified
        effective_end_track = self.args.end_track if self.args.end_track is not None else num_tracks

        # Type-specific checks and clamping
        if self.header['disk_type'] == 0x00: # 2D
             if self.args.even_track or self.args.odd_track:
                print("Error: --even-track or --odd-track cannot be used with 2D disk images.", file=sys.stderr)
                return False
             if effective_end_track > MAX_TRACKS_2D:
                print(f"Warning: Track range (0-{effective_end_track}) exceeds 2D max ({MAX_TRACKS_2D}). Clamping to {MAX_TRACKS_2D}.")
                effective_end_track = MAX_TRACKS_2D
        
        elif self.header['disk_type'] == 0x10: # 2DD
            if self.args.even_track and self.args.odd_track:
                print("Error: --even-track and --odd-track cannot be used together.", file=sys.stderr)
                return False
        else:
            # This check is not in the spec but is good practice
            if self.args.even_track or self.args.odd_track:
                print(f"Error: --even-track or --odd-track can only be used with 2DD disk images (this is 0x{self.header['disk_type']:02X}).", file=sys.stderr)
                return False

        # Common checks (post-clamping)
        if self.args.start_track >= num_tracks:
            print(f"Error: --start-track ({self.args.start_track}) is out of range for the input disk (0-{num_tracks-1}).", file=sys.stderr)
            return False
        
        if effective_end_track > num_tracks:
            print(f"Error: Effective --end-track ({effective_end_track}) is out of range for the input disk (max {num_tracks}).", file=sys.stderr)
            return False

        if self.args.start_track >= effective_end_track:
            print(f"Error: --start-track ({self.args.start_track}) must be less than --end-track ({effective_end_track}).", file=sys.stderr)
            return False

        self.args.end_track = effective_end_track
        return True

    def run(self):
        """
        Main process
        """
        self.parse_args()
        
        if self.args.output_raw is None:
            self.args.output_raw = os.path.splitext(self.args.input_d88)[0] + ".raw"

        if not self.load_d88():
            sys.exit(1)
        
        if not self.validate_options():
            sys.exit(1)

        first_sector_n = None
        output_data = bytearray()

        for track_idx in range(self.args.start_track, self.args.end_track):
            # Handle even/odd track extraction
            track_c = track_idx // 2
            if self.args.even_track and track_c % 2 != 0:
                continue
            if self.args.odd_track and track_c % 2 == 0:
                continue

            track_offset = self.track_offsets[track_idx]
            if track_offset == 0:
                if not self.args.quiet:
                    print(f"Track {track_idx}: Empty")
                continue

            next_track_offset = self.header['disk_size']
            for next_offset in self.track_offsets[track_idx+1:]:
                if next_offset > 0:
                    next_track_offset = next_offset
                    break
            
            current_pos = track_offset
            sectors = []
            
            while current_pos < next_track_offset:
                sector_header_bytes = self.d88_data[current_pos : current_pos + 16]
                if len(sector_header_bytes) < 16:
                    break
                
                c, h, r, n, num_sectors, dens, del_flag, status, _, data_size = struct.unpack('<BBBBHBBB5sH', sector_header_bytes)
                current_pos += 16
                
                sector_data = self.d88_data[current_pos : current_pos + data_size]
                sectors.append({'c': c, 'h': h, 'r': r, 'n': n, 'data': sector_data, 'size':data_size})
                current_pos += data_size

            if not self.args.quiet and sectors:
                print(f"Track {track_idx}: {len(sectors)} sectors")

            # Validations
            sectors.sort(key=lambda s: s['r'])
            expected_r = -1
            
            for i, s in enumerate(sectors):
                c, h, r, n = s['c'], s['h'], s['r'], s['n']
                
                if first_sector_n is None:
                    first_sector_n = n

                track_c_expected = track_idx // 2
                track_h_expected = track_idx % 2
                
                if c != track_c_expected or h != track_h_expected:
                    if not self.args.quiet:
                        print(f"  Warning: Track {track_idx} Sector {r}: C/H mismatch (is {c}/{h}, expected {track_c_expected}/{track_h_expected})")
                
                if i == 0:
                    expected_r = r
                    if r != 1:
                        if not self.args.quiet:
                            print(f"  Warning: Track {track_idx}: Does not start with sector 1 (starts with {r})")
                
                if r != expected_r:
                    if not self.args.quiet:
                        print(f"  Warning: Track {track_idx}: Sector numbering not sequential (got {r}, expected {expected_r})")
                
                if n != first_sector_n:
                    if not self.args.quiet:
                        print(f"  Warning: Track {track_idx} Sector {r}: Sector size mismatch (is {n}, first was {first_sector_n})")
                
                expected_r = r + 1

                if self.args.all and not self.args.quiet:
                    print(f"  Sector {r}: {s['size']} bytes")
            
            # Write data
            for s in sectors:
                output_data.extend(s['data'])
        
        if not self.args.no_write:
            try:
                with open(self.args.output_raw, "wb") as f:
                    f.write(output_data)
                if not self.args.quiet:
                    print(f"\nSuccessfully created {self.args.output_raw} ({len(output_data)} bytes).")
            except IOError as e:
                print(f"Error: Could not write to file {self.args.output_raw}: {e}", file=sys.stderr)
                sys.exit(1)
        else:
            if not self.args.quiet:
                print("\nDry run complete. No file written.")


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    converter = D88ToRaw()
    converter.run()
