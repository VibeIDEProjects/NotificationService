"""Check bytes around position 652."""
import pathlib

path = pathlib.Path(r"d:\Projects\VibeCode\VibeIDEProjects\projects\NotificationService\docs\openapi.yaml")
data = path.read_bytes()
print(f"file size: {len(data)} bytes")
print(f"bytes 645..680:")
for i in range(645, min(680, len(data))):
    ch = data[i]
    print(f"  [{i:4d}] 0x{ch:02X} {chr(ch) if 32 <= ch < 127 else '?'}")
