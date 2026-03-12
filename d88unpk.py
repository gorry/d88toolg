#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# D88 floppy disk image unpacker
# Copyright 20260313a Hiroaki GOTO as GORRY
#

import sys
import os
import argparse
import struct
import re

# -----------------------------------------------------------------------------
# D88 definitions
# -----------------------------------------------------------------------------

# D88 header size
D88_HEADER_SIZE = 688

# D88 disk name size
D88_DISK_NAME_SIZE = 17

# -----------------------------------------------------------------------------
# D88Unpack class
# -----------------------------------------------------------------------------

class D88Unpack:
    """
    D88 floppy disk image unpacker class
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
            description="D88 floppy disk image unpacker",
            add_help=True,
        )

        parser.add_argument("input", help="Input D88 image file name")
        parser.add_argument("-c", "--check", action="store_true", help="Check only, do not unpack")
        parser.add_argument("-n", "--name", help="Base name for unpacked files (ASCII only)")
        parser.add_argument("-d", "--outdir", default=".", help="Output directory")

        self.args = parser.parse_args()

        if self.args.name and not all(ord(c) < 128 for c in self.args.name):
            print("Error: --name must contain only ASCII characters.", file=sys.stderr)
            sys.exit(1)

    def sanitize_filename(self, name):
        """
        Sanitize filename by replacing invalid characters with '_'
        """
        # ファイル名として使用不可能な文字を置換
        invalid_chars = r'[\\/*?:"<>|]'
        sanitized = re.sub(invalid_chars, '_', name)
        # 末尾のスペースやドットを削除（Windows等でのトラブル回避）
        sanitized = sanitized.strip().rstrip('.')
        if not sanitized:
            sanitized = "unnamed"
        return sanitized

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
        if disk_size < D88_HEADER_SIZE:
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

        if not os.path.exists(self.args.input):
            print(f"Error: Input file not found: {self.args.input}", file=sys.stderr)
            sys.exit(1)

        # 出力ディレクトリの準備
        if not os.path.isdir(self.args.outdir):
            try:
                os.makedirs(self.args.outdir, exist_ok=True)
            except Exception as e:
                print(f"Error: Could not create output directory {self.args.outdir}: {e}", file=sys.stderr)
                sys.exit(1)

        try:
            with open(self.args.input, "rb") as f_in:
                disk_index = 1
                while True:
                    current_pos = f_in.tell()
                    header = f_in.read(D88_HEADER_SIZE)
                    if not header:
                        break
                    
                    if len(header) < D88_HEADER_SIZE:
                        print(f"Error: Unexpected end of file at disk {disk_index}.", file=sys.stderr)
                        sys.exit(1)

                    is_valid, error_msg = self.validate_header(header)
                    if not is_valid:
                        print(f"Error: Invalid D88 image at disk {disk_index}: {error_msg}", file=sys.stderr)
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

                    print(f"Disk #{disk_index}:")
                    print(f"  Name:          {disk_name}")
                    print(f"  Write Protect: {'Yes' if write_protect else 'No'}")
                    print(f"  Type:          {self.get_disk_type_str(disk_type)}")
                    print(f"  Size:          {disk_size} bytes")

                    if not self.args.check:
                        # 出力ファイル名の決定
                        if self.args.name:
                            # [NAME_001] 形式
                            output_base = f"{self.args.name}_{disk_index:03d}"
                            # ヘッダ書き換え用のバイト列作成
                            new_name_bytes = output_base.encode('ascii')[:16]
                            new_name_bytes = new_name_bytes.ljust(D88_DISK_NAME_SIZE, b'\x00')
                            # ヘッダのディスク名を置換
                            header = new_name_bytes + header[D88_DISK_NAME_SIZE:]
                        else:
                            output_base = disk_name

                        filename = self.sanitize_filename(output_base)
                        if not filename.lower().endswith(".d88"):
                            filename += ".d88"
                        
                        output_path = os.path.join(self.args.outdir, filename)

                        # ファイル重複チェック
                        if os.path.exists(output_path):
                            print(f"Error: Output file already exists: {output_path}", file=sys.stderr)
                            sys.exit(1)

                        print(f"  Extracting to: {output_path}")

                        try:
                            # ディスクデータ全体の読み込み
                            f_in.seek(current_pos)
                            disk_data = f_in.read(disk_size)
                            if len(disk_data) < disk_size:
                                print(f"Error: Could not read full disk data for disk {disk_index}.", file=sys.stderr)
                                sys.exit(1)

                            # ヘッダが修正されている場合は反映
                            if self.args.name:
                                disk_data = header + disk_data[D88_HEADER_SIZE:]

                            with open(output_path, "wb") as f_out:
                                f_out.write(disk_data)
                        except IOError as e:
                            print(f"Error: Write error for {output_path}: {e}", file=sys.stderr)
                            sys.exit(1)

                    # 次のディスクの先頭へ移動
                    f_in.seek(current_pos + disk_size)
                    disk_index += 1

                if disk_index == 1:
                    print("No disks found in the input file.", file=sys.stderr)
                else:
                    print(f"\nSuccessfully processed {disk_index - 1} disk(s).")

        except Exception as e:
            print(f"An unexpected error occurred: {e}", file=sys.stderr)
            sys.exit(1)

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    unpacker = D88Unpack()
    unpacker.run()
