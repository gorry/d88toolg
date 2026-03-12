#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# D88 floppy disk image reader
# Copyright 20260313a Hiroaki GOTO as GORRY
#

import sys
import os
import argparse
import struct

# -----------------------------------------------------------------------------
# D88 definitions
# -----------------------------------------------------------------------------

D88_HEADER_SIZE = 688
D88_SECTOR_HEADER_SIZE = 16

# -----------------------------------------------------------------------------
# D88Read class
# -----------------------------------------------------------------------------

class D88Read:
    """
    D88 floppy disk image reader class
    """

    def __init__(self):
        """
        Constructor
        """
        self.args = None

    def parse_args(self):
        """
        Parse command line arguments
        """
        parser = argparse.ArgumentParser(
            description="D88 floppy disk image reader",
            add_help=True,
        )

        parser.add_argument("input", help="Input D88 image file name")
        parser.add_argument("output", help="Output binary file name")
        parser.add_argument("-t", "--track", type=int, required=True, help="Track number to read")
        parser.add_argument("-s", "--sector", type=int, help="Sector index in track (1-based)")
        parser.add_argument("-H", "--sector-header", action="store_true", help="Include sector header (only in sector mode)")

        self.args = parser.parse_args()

    def get_disk_info(self, header):
        """
        Extract disk info and track offsets from header
        """
        disk_size = struct.unpack('<I', header[0x1c:0x20])[0]
        
        # 有効なトラック数と最初のトラックオフセットを判定（切り詰められたテーブルに対応するため）
        first_track_offset = disk_size
        track_offsets = []
        for i in range(164):
            if 0x20 + i*4 >= first_track_offset:
                break
            offset = struct.unpack('<I', header[0x20 + i*4 : 0x24 + i*4])[0]
            track_offsets.append(offset)
            if offset != 0 and offset < first_track_offset:
                first_track_offset = offset
        
        return disk_size, track_offsets

    def run(self):
        """
        Main process
        """
        self.parse_args()

        if not os.path.exists(self.args.input):
            print(f"Error: Input file not found: {self.args.input}", file=sys.stderr)
            sys.exit(1)

        try:
            with open(self.args.input, "rb") as f_in:
                header = f_in.read(D88_HEADER_SIZE)
                if len(header) < 32:
                    print("Error: Input file header is too short.", file=sys.stderr)
                    sys.exit(1)

                disk_size, track_offsets = self.get_disk_info(header)
                
                # トラック番号の妥当性をチェック
                if self.args.track < 0 or self.args.track >= len(track_offsets):
                    print(f"Error: Track {self.args.track} is out of range.", file=sys.stderr)
                    sys.exit(1)

                track_offset = track_offsets[self.args.track]
                if track_offset == 0:
                    print(f"Error: Track {self.args.track} is unformatted (no data).", file=sys.stderr)
                    sys.exit(1)

                # トラックの終端を特定
                track_end = disk_size
                for j in range(self.args.track + 1, len(track_offsets)):
                    if track_offsets[j] != 0:
                        track_end = track_offsets[j]
                        break
                
                f_in.seek(track_offset)
                track_data = f_in.read(track_end - track_offset)

                output_data = b""

                if self.args.sector is None:
                    # トラックモード
                    output_data = track_data
                else:
                    # セクタモード
                    if self.args.sector < 1:
                        print("Error: Sector index must be 1 or greater.", file=sys.stderr)
                        sys.exit(1)

                    pos = 0
                    current_sector = 1
                    found = False
                    
                    while pos < len(track_data):
                        if pos + D88_SECTOR_HEADER_SIZE > len(track_data):
                            break
                        
                        sector_header = track_data[pos : pos + D88_SECTOR_HEADER_SIZE]
                        data_size = struct.unpack('<H', sector_header[0x0e : 0x10])[0]
                        
                        if current_sector == self.args.sector:
                            if self.args.sector_header:
                                output_data = track_data[pos : pos + D88_SECTOR_HEADER_SIZE + data_size]
                            else:
                                output_data = track_data[pos + D88_SECTOR_HEADER_SIZE : pos + D88_SECTOR_HEADER_SIZE + data_size]
                            found = True
                            break
                        
                        pos += D88_SECTOR_HEADER_SIZE + data_size
                        current_sector += 1
                    
                    if not found:
                        print(f"Error: Sector {self.args.sector} not found in track {self.args.track}.", file=sys.stderr)
                        sys.exit(1)

            # 出力を書き出し
            with open(self.args.output, "wb") as f_out:
                f_out.write(output_data)

            print(f"Successfully wrote {len(output_data)} bytes to {self.args.output}.")

        except IOError as e:
            print(f"Error: File I/O error: {e}", file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            print(f"An unexpected error occurred: {e}", file=sys.stderr)
            sys.exit(1)

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    reader = D88Read()
    reader.run()
