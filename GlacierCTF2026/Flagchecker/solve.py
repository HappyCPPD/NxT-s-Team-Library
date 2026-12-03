import collections
import struct
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "challenge"
data = open(path, "rb").read()

# .rodata starts at file offset 0x2000, virtual 0x402000.
# The table the checker reads lives at virtual 0x402020 -> file offset 0x2020.
TABLE_OFF = 0x2020
ROW_BYTES = 256 * 4          # 256 int32 slots per row
ROWS = 1353                  # main() loops k = 0 .. 0x538 inclusive

rows = []
for k in range(ROWS):
    off = TABLE_OFF + k * ROW_BYTES
    if off + ROW_BYTES > len(data):
        break
    vals = struct.unpack_from("<256I", data, off)
    # each slot is flag_byte ^ 0x12, zero-filled slots decode to 0x12
    text = "".join(chr(v ^ 0x12) for v in vals if 0 < (v ^ 0x12) < 0x100)
    text = text.replace("\x12", "")
    rows.append((k, text))

prefixes = collections.Counter()
for k, text in rows:
    prefixes[text.split("{")[0] + "{"] += 1

print("rows:", len(rows))
for pre, count in prefixes.most_common(8):
    print(f"  {count:5d}  {pre!r}")

print()
for k, text in rows:
    if text.startswith("gctf{"):
        print(f"row {k}: {text}")