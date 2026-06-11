"""Check beginning of yaml file."""
import pathlib

path = pathlib.Path(r"d:\Projects\VibeCode\VibeIDEProjects\projects\NotificationService\docs\openapi.yaml")
data = path.read_bytes()
print("First 4 bytes:", data[:4].hex())
print("text[:100]:", data[:100].decode("utf-8"))
print()
# Find 0x98 byte
for i, b in enumerate(data):
    if b == 0x98:
        print(f"Found 0x98 at pos {i}: context = {data[max(0,i-5):i+5]!r}")
        print(f"  decoded: {data[max(0,i-5):i+5].decode('utf-8', errors='replace')!r}")
        break
