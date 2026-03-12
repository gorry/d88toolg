#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# D88 floppy disk image packer
# Copyright 20260313a Hiroaki GOTO as GORRY
#

import sys
import os
import argparse
import struct

# -----------------------------------------------------------------------------
# D88 definitions
# -----------------------------------------------------------------------------

# D88 header size
D88_HEADER_SIZE = 688

# D88 disk name size
D88_DISK_NAME_SIZE = 17

# -----------------------------------------------------------------------------
# D88Pack class
# -----------------------------------------------------------------------------

class D88Pack:
    """
    D88 floppy disk image packer class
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
            description="D88 floppy disk image packer",
            add_help=True,
        )

        parser.add_argument("output", help="Output D88 image file name")
        parser.add_argument("inputs", nargs="+", help="Input D88 image file(s)")

        self.args = parser.parse_args()

    def get_disk_type_str(self, disk_type):
        """
        Get disk type string from type byte
        """
        types = {
            0x00: "2D",
            0x10: "2DD",
            0x20: "2HD",
            0x30: "1D",
            0x40: "1DD",
        }
        return types.get(disk_type, f"Unknown ({hex(disk_type)})")

    def validate_header(self, header):
        """
        Validate D88 header
        """
        if len(header) < D88_HEADER_SIZE:
            return False, "Header too short"

        disk_size = struct.unpack('<I', header[0x1c:0x20])[0]
        if disk_size < 32: # Minimum possible size with just basic header
            return False, f"Invalid disk size in header: {disk_size}"

        # トラックオフセットの整合性チェック
        first_track_offset = disk_size
        for i in range(164):
            # 最初のトラックの開始位置より後ろは、オフセットテーブルではない可能性がある
            if 0x20 + i*4 >= first_track_offset:
                break

            offset_bytes = header[0x20 + i*4 : 0x24 + i*4]
            offset = struct.unpack('<I', offset_bytes)[0]
            if offset != 0:
                if offset < 32:
                    return False, f"Invalid track offset at index {i}: {offset}"
                if offset >= disk_size:
                    return False, f"Track offset {offset} at index {i} exceeds disk size {disk_size}"
                
                # 最初のトラックの開始位置を記録
                if offset < first_track_offset:
                    first_track_offset = offset

        return True, ""

    def run(self):
        """
        Main process
        """
        self.parse_args()

        # 出力ファイルが既に存在する場合はエラー
        if os.path.exists(self.args.output):
            print(f"Error: Output file already exists: {self.args.output}", file=sys.stderr)
            sys.exit(1)

        total_disks = 0
        try:
            with open(self.args.output, "wb") as f_out:
                for input_file in self.args.inputs:
                    if not os.path.exists(input_file):
                        print(f"Error: Input file not found: {input_file}", file=sys.stderr)
                        sys.exit(1)

                    print(f"Processing: {input_file}")
                    with open(input_file, "rb") as f_in:
                        file_disk_index = 1
                        while True:
                            current_pos = f_in.tell()
                            header = f_in.read(D88_HEADER_SIZE)
                            if not header:
                                break
                            
                            if len(header) < D88_HEADER_SIZE:
                                # ヘッダが足りないが、ファイル末尾なら正常終了
                                if len(header) == 0:
                                    break
                                # 途中で切れている場合はエラー
                                print(f"Error: Unexpected end of file in {input_file} at disk {file_disk_index}.", file=sys.stderr)
                                sys.exit(1)

                            is_valid, error_msg = self.validate_header(header)
                            if not is_valid:
                                print(f"Error: Invalid D88 image in {input_file} at disk {file_disk_index}: {error_msg}", file=sys.stderr)
                                sys.exit(1)

                            # ディスク情報の取得
                            disk_name_bytes = header[0:D88_DISK_NAME_SIZE]
                            nul_pos = disk_name_bytes.find(b'\x00')
                            if nul_pos != -1:
                                disk_name = disk_name_bytes[:nul_pos].decode('ascii', errors='replace')
                            else:
                                disk_name = disk_name_bytes.decode('ascii', errors='replace')

                            write_protect = header[0x1a]
                            disk_type = header[0x1b]
                            disk_size = struct.unpack('<I', header[0x1c:0x20])[0]

                            print(f"  Disk #{file_disk_index}:")
                            print(f"    Name:          {disk_name}")
                            print(f"    Write Protect: {'Yes' if write_protect else 'No'}")
                            print(f"    Type:          {self.get_disk_type_str(disk_type)}")
                            print(f"    Size:          {disk_size} bytes")

                            # データ全体の読み込みと出力
                            f_in.seek(current_pos)
                            disk_data = f_in.read(disk_size)
                            if len(disk_data) < disk_size:
                                print(f"Error: Could not read full disk data for disk {file_disk_index} in {input_file}.", file=sys.stderr)
                                sys.exit(1)

                            f_out.write(disk_data)

                            # 次のディスクの先頭へ移動
                            f_in.seek(current_pos + disk_size)
                            file_disk_index += 1
                            total_disks += 1

                if total_disks == 0:
                    print("Warning: No disks were found in the input files.", file=sys.stderr)
                else:
                    print(f"\nSuccessfully packed {total_disks} disk(s) into {self.args.output}.")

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
    packer = D88Pack()
    packer.run()
