import yaml
from pathlib import Path


yaml_path = Path("storage") / "catalog.yaml"

with yaml_path.open(encoding="utf-8") as f:
    catalog = yaml.safe_load(f)

mclaren_catalog = catalog.get("Mclaren", {})
models = mclaren_catalog.get("models", [])

print(mclaren_catalog)
print(models)