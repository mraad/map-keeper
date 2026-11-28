#!/usr/bin/env python3
"""Download the candidate vehicle models into models/ and check them.

Sources and licences are in MODELS.md. Each file is checked against a pinned
SHA-256, so a changed upstream file fails loudly. `--inspect` prints what
drone-sim's glTF loader needs to know: required extensions and external files.
"""
import hashlib
import json
import struct
import sys
import urllib.request
from pathlib import Path

KHRONOS = "https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models"
KENNEY = "https://raw.githubusercontent.com/KenneyNL/Starter-Kit-Racing/main/models"
MODELS = {  # file name: (url, sha256)
    "kenney-truck-red.glb": (f"{KENNEY}/vehicle-truck-red.glb",
        "eca99bd9ab0a2b02125f915e65d1ec8f1c5a93be7c6d4840efdac6633f47772c",
    ),
    "kenney-truck-yellow.glb": (f"{KENNEY}/vehicle-truck-yellow.glb",
        "1ebd83174eab6d2fdf69eb5d8e32bd06a23a86d9edc4fe915a4160430a7c36a5",
    ),
    "Textures/colormap.png": (f"{KENNEY}/Textures/colormap.png",
        "02bb3fb87365927d16e265d27caae405aeef5819b6bde5a989ff5e435318de4d",
    ),
    "milk-truck.glb": (f"{KHRONOS}/CesiumMilkTruck/glTF-Binary/CesiumMilkTruck.glb",
        "09371b34608116de5842d23abe260bf11acf3e1554daf334a647eb566eee5c49",
    ),
    "car-concept.glb": (f"{KHRONOS}/CarConcept/glTF-Binary/CarConcept.glb",
        "c272098089d78c5cd9fd9f24ff50ee8acf8d932c55f2d55fc10adb6c8998966b",
    ),
    "toy-car.glb": (f"{KHRONOS}/ToyCar/glTF-Binary/ToyCar.glb",
        "01a60862de55cd4b9f3acfab0b0def86451800f9c42467fcd61052c16cb9838c",
    ),
}
OUT = Path(__file__).resolve().parent.parent / "models"


def glb_json(data: bytes) -> dict:
    chunk_len, chunk_type = struct.unpack_from("<I4s", data, 12)
    if data[:4] != b"glTF" or chunk_type != b"JSON":
        raise SystemExit("not a binary glTF file")
    return json.loads(data[20:20 + chunk_len])


def main() -> None:
    inspect = "--inspect" in sys.argv
    failed = False
    for name, (url, sha) in MODELS.items():
        path = OUT / name
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(url, headers={"User-Agent": "map-keeper-model-fetch"})
            with urllib.request.urlopen(req, timeout=180) as resp:
                path.write_bytes(resp.read())
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        ok = digest == sha
        failed |= not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name} {len(data)} bytes sha256 {digest}")
        if not ok:
            path.unlink()  # so the next run downloads it again instead of failing on the same file
            print("     deleted; run again to download it again")
        if inspect and name.endswith(".glb"):
            doc = glb_json(data)
            external = [i["uri"] for i in doc.get("images", []) if "uri" in i and not i["uri"].startswith("data:")]
            print(f"     required extensions: {doc.get('extensionsRequired', [])}; external files: {external}")
    if failed:
        raise SystemExit("checksum mismatch: inspect the file, then update the pinned SHA-256")


if __name__ == "__main__":
    main()
