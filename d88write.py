#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# D88 floppy disk image writer
# Copyright 20260313a Hiroaki GOTO as GORRY
#

import sys
import os
import argparse
import struct
import tempfile
import shutil

# -----------------------------------------------------------------------------
# D88 definitions
# -----------------------------------------------------------------------------

D88_HEADER_SIZE = 688
D88_SECTOR_HEADER_SIZE = 16

# -----------------------------------------------------------------------------
# D88Write class
# -----------------------------------------------------------------------------

class D88Write:
    """
    D88 floppy disk image writer class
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
            description="D88 floppy disk image writer",
            add_help=True,
        )

        parser.add_argument("d88file", help="D88 image file to modify")
        parser.add_argument("inputbin", help="Input binary file (or 'unformat' for track mode)")
        parser.add_argument("-t", "--track", type=int, required=True, help="Track number to write")
        parser.add_argument("-s", "--sector", type=int, help="Sector index in track (1-based)")
        parser.add_argument("-H", "--sector-header", action="store_true", help="Include sector header in input.bin (sector mode only)")
        parser.add_argument("-m", "--match-header", action="store_true", help="Update C/H in headers to match track number")

        self.args = parser.parse_args()

    def get_disk_info(self, header):
        """
        Extract disk info and track offsets from header
        """
        disk_size = struct.unpack('<I', header[0x1c:0x20])[0]
        
        # 有効なトラック数と最初のトラックオフセットを判定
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

    def validate_track_data(self, data):
        """
        Validate that the data follows D88 track format (header + data)
        """
        pos = 0
        while pos < len(data):
            if pos + D88_SECTOR_HEADER_SIZE > len(data):
                return False, "Truncated sector header"
            sec_header = data[pos : pos + D88_SECTOR_HEADER_SIZE]
            sec_size = struct.unpack('<H', sec_header[0x0e : 0x10])[0]
            pos += D88_SECTOR_HEADER_SIZE + sec_size
        
        if pos != len(data):
            return False, f"Data size mismatch: expected {pos}, got {len(data)}"
        return True, ""

    def rewrite_headers(self, data, track_num):
        """
        Update C/H in all sector headers within the data
        """
        new_data = bytearray(data)
        c = track_num // 2
        h = track_num % 2
        pos = 0
        while pos < len(new_data):
            new_data[pos] = c     # シリンダ (C)
            new_data[pos+1] = h   # ヘッド (H)
            sec_size = struct.unpack('<H', new_data[pos+0x0e : pos+0x10])[0]
            pos += D88_SECTOR_HEADER_SIZE + sec_size
        return bytes(new_data)

    def run(self):
        """
        Main process
        """
        self.parse_args()

        if not os.path.exists(self.args.d88file):
            print(f"Error: D88 file not found: {self.args.d88file}", file=sys.stderr)
            sys.exit(1)

        try:
            with open(self.args.d88file, "rb") as f_d88:
                header = f_d88.read(D88_HEADER_SIZE)
                if len(header) < 32:
                    print("Error: D88 file header is too short.", file=sys.stderr)
                    sys.exit(1)

                disk_size, track_offsets = self.get_disk_info(header)
                
                # 複数ディスクが含まれていないかチェック
                f_d88.seek(0, os.SEEK_END)
                file_size = f_d88.tell()
                if file_size > disk_size:
                    if file_size - disk_size >= 32:
                        print("Error: Multi-disk images are not supported.", file=sys.stderr)
                        sys.exit(1)

                if self.args.track < 0 or self.args.track >= len(track_offsets):
                    print(f"Error: Track {self.args.track} is out of range.", file=sys.stderr)
                    sys.exit(1)

                # 全てのトラックデータを読み込む
                all_tracks = []
                for i, offset in enumerate(track_offsets):
                    if offset == 0:
                        all_tracks.append(None)
                    else:
                        f_d88.seek(offset)
                        end = disk_size
                        for j in range(i + 1, len(track_offsets)):
                            if track_offsets[j] != 0:
                                end = track_offsets[j]
                                break
                        all_tracks.append(f_d88.read(end - offset))

            # 入力データを準備
            input_data = b""
            if self.args.inputbin.lower() != "unformat":
                if not os.path.exists(self.args.inputbin):
                    print(f"Error: Input binary file not found: {self.args.inputbin}", file=sys.stderr)
                    sys.exit(1)
                with open(self.args.inputbin, "rb") as f_in:
                    input_data = f_in.read()

            # 変更処理を実行
            if self.args.sector is None:
                # トラックモード
                if self.args.inputbin.lower() == "unformat" or len(input_data) == 0:
                    all_tracks[self.args.track] = None
                else:
                    is_valid, err = self.validate_track_data(input_data)
                    if not is_valid:
                        print(f"Error: Invalid track data in {self.args.inputbin}: {err}", file=sys.stderr)
                        sys.exit(1)
                    
                    if self.args.match_header:
                        input_data = self.rewrite_headers(input_data, self.args.track)
                    all_tracks[self.args.track] = input_data
            else:
                # セクタモード
                if all_tracks[self.args.track] is None:
                    print(f"Error: Track {self.args.track} is unformatted.", file=sys.stderr)
                    sys.exit(1)
                
                track_data = bytearray(all_tracks[self.args.track])
                pos = 0
                current_sector = 1
                found = False
                
                while pos < len(track_data):
                    sec_header = track_data[pos : pos + D88_SECTOR_HEADER_SIZE]
                    sec_size = struct.unpack('<H', sec_header[0x0e : 0x10])[0]
                    
                    if current_sector == self.args.sector:
                        found = True
                        if self.args.sector_header:
                            # ヘッダとデータを置換
                            if len(input_data) == 0:
                                print(f"Error: Input data is empty.", file=sys.stderr)
                                sys.exit(1)
                            is_valid, err = self.validate_track_data(input_data)
                            if not is_valid:
                                print(f"Error: Invalid sector data: {err}", file=sys.stderr)
                                sys.exit(1)
                            
                            if self.args.match_header:
                                input_data = self.rewrite_headers(input_data, self.args.track)
                            
                            all_tracks[self.args.track] = bytes(track_data[:pos]) + input_data + bytes(track_data[pos + D88_SECTOR_HEADER_SIZE + sec_size:])
                        else:
                            # データをインプレースで置換
                            size_to_copy = min(len(input_data), sec_size)
                            track_data[pos + D88_SECTOR_HEADER_SIZE : pos + D88_SECTOR_HEADER_SIZE + size_to_copy] = input_data[:size_to_copy]
                            all_tracks[self.args.track] = bytes(track_data)
                        break
                    
                    pos += D88_SECTOR_HEADER_SIZE + sec_size
                    current_sector += 1
                
                if not found:
                    print(f"Error: Sector {self.args.sector} not found in track {self.args.track}.", file=sys.stderr)
                    sys.exit(1)

            # 出力を書き出し
            with tempfile.NamedTemporaryFile(delete=False) as f_tmp:
                tmp_name = f_tmp.name
                f_tmp.write(header[:0x1c])
                f_tmp.write(struct.pack('<I', 0)) # プレースホルダ
                new_offsets = [0] * 164
                f_tmp.write(struct.pack('<164I', *new_offsets))
                
                current_pos = D88_HEADER_SIZE
                for i, t_data in enumerate(all_tracks):
                    if t_data:
                        new_offsets[i] = current_pos
                        f_tmp.write(t_data)
                        current_pos += len(t_data)
                
                f_tmp.seek(0x1c)
                f_tmp.write(struct.pack('<I', current_pos))
                f_tmp.write(struct.pack('<164I', *new_offsets))

            shutil.move(tmp_name, self.args.d88file)
            print(f"Successfully updated {self.args.d88file}.")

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
    writer = D88Write()
    writer.run()
