import argparse
from src.phase1_v4 import build_development

if __name__ == "__main__":
    p=argparse.ArgumentParser(description="Build verified document-based A-D development folds only")
    p.add_argument("--input", required=True)
    p.add_argument("--references", default="references")
    p.add_argument("--out", default="outputs/v4_development_document")
    a=p.parse_args()
    manifest=build_development(a.input,a.references,a.out)
    print("PASS:", {k:v["feature_count"] for k,v in manifest["feature_sets"].items()})
