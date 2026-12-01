#!/usr/bin/env python3
"""A13 accuracy check, step 1 (main Mac, needs internet): fixed 500-image COCO val2017 subset.

  python3 coco_subset.py --out ~/a13            (downloads ~250 MB annotations zip once + 500 images ~80 MB)

Picks 500 image ids from all 5000 val2017 images with random.Random(2026) (fixed, so the subset can be rebuilt),
writes <out>/coco500_instances.json (images/annotations/categories of the subset only, standard COCO format),
<out>/coco500_ids.txt, and the images to <out>/images/. Prints the sha256 of the json (goes into Ch.5).
"""
import argparse, hashlib, json, os, random, urllib.request, zipfile

ANN_URL = "http://images.cocodataset.org/annotations/annotations_trainval2017.zip"
IMG_URL = "http://images.cocodataset.org/val2017/{}"


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.expanduser("~/a13"))
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    os.makedirs(f"{a.out}/images", exist_ok=True)
    full = f"{a.out}/instances_val2017.json"
    if not os.path.exists(full):
        z = f"{a.out}/annotations_trainval2017.zip"
        if not os.path.exists(z):
            print("downloading", ANN_URL); urllib.request.urlretrieve(ANN_URL, z)
        with zipfile.ZipFile(z) as zf:
            with zf.open("annotations/instances_val2017.json") as src, open(full, "wb") as dst:
                dst.write(src.read())
    d = json.load(open(full))
    ids = sorted(im["id"] for im in d["images"])
    pick = sorted(random.Random(a.seed).sample(ids, a.n))
    ps = set(pick)
    sub = {"info": d.get("info", {}), "licenses": d.get("licenses", []), "categories": d["categories"],
           "images": [im for im in d["images"] if im["id"] in ps],
           "annotations": [an for an in d["annotations"] if an["image_id"] in ps]}
    jp = f"{a.out}/coco500_instances.json"
    json.dump(sub, open(jp, "w"))
    open(f"{a.out}/coco500_ids.txt", "w").write("\n".join(map(str, pick)) + "\n")
    for k, im in enumerate(sub["images"]):
        p = f"{a.out}/images/{im['file_name']}"
        if not os.path.exists(p):
            urllib.request.urlretrieve(IMG_URL.format(im["file_name"]), p)
        if k % 100 == 99:
            print(f"  {k+1} images")
    n_ann = sum(1 for an in sub["annotations"] if not an.get("iscrowd", 0))
    print(f"subset: {len(sub['images'])} images, {n_ann} non-crowd boxes, seed {a.seed}")
    print(f"{jp}  sha256 {sha256(jp)}")


if __name__ == "__main__":
    main()
