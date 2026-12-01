"""Inspect a case, or validate and write its final result with the standard library."""
import argparse
import json
from pathlib import Path

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=reject_constant)

def reject_constant(value):
    raise ValueError(f"Non-finite JSON number {value}")

def required_fields(contract):
    if isinstance(contract, dict):
        if isinstance(contract.get("required"), list):
            return {x for x in contract["required"] if isinstance(x, str)}
        kind_keys = {"type", "properties", "additionalProperties", "$schema", "title", "description"}
        return set(contract) if not (set(contract) & kind_keys) else set()
    if isinstance(contract, list):
        return {x if isinstance(x, str) else x["name"] for x in contract
                if isinstance(x, str) or isinstance(x, dict) and isinstance(x.get("name"), str)}
    return set()

def check_schema(value, schema, label, errors):
    if not isinstance(schema, dict):
        return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{label} not in enum")
    if "const" in schema and value != schema["const"]:
        errors.append(f"{label} violates const")
    kinds = {"object": dict, "array": list, "string": str, "number": (int, float),
             "integer": int, "boolean": bool, "null": type(None)}
    expected = schema.get("type")
    expected = [expected] if isinstance(expected, str) else expected or []
    if expected and not any(isinstance(value, kinds.get(k, object)) and
                            not (k in ("number", "integer") and isinstance(value, bool))
                            for k in expected):
        errors.append(f"{label} has wrong type: expected {expected}")
        return
    if isinstance(value, dict):
        for key in set(schema.get("required", [])) - set(value):
            errors.append(f"{label}.{key} missing")
        for key, child in schema.get("properties", {}).items():
            if key in value:
                check_schema(value[key], child, f"{label}.{key}", errors)
        if schema.get("additionalProperties") is False:
            for key in set(value) - set(schema.get("properties", {})):
                errors.append(f"{label}.{key} is unexpected")
    if isinstance(value, list):
        for index, item in enumerate(value):
            check_schema(item, schema.get("items"), f"{label}[{index}]", errors)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["inspect", "finish"])
    parser.add_argument("--case", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--draft", type=Path)
    parser.add_argument("--out", type=Path, default=Path("/app/output"))
    parser.add_argument("--artifact", action="append", default=[])
    args = parser.parse_args()
    case = read_json(args.case)
    if args.mode == "inspect":
        print(json.dumps({"case_id": case.get("case_id"), "keys": list(case),
                          "output_contract": case.get("output_contract")},
                         indent=2, ensure_ascii=False))
        return
    if args.draft is None:
        parser.error("finish requires --draft")
    result = read_json(args.draft)
    if not isinstance(result, dict):
        parser.error("result must be a JSON object")
    errors = []
    if "case_id" not in case or result.get("case_id") != case["case_id"]:
        errors.append("case_id missing or differs from the input")
    contract = case.get("output_contract")
    for name in sorted(required_fields(contract) - set(result)):
        errors.append(f"result.{name} missing")
    check_schema(result, contract, "result", errors)
    artifact_errors = []
    for name in args.artifact:
        candidate = (args.out / name).resolve()
        if not candidate.is_relative_to(args.out.resolve()) or not candidate.is_file() or not candidate.stat().st_size:
            artifact_errors.append(f"missing, empty, or out-of-directory artifact: {name}")
    if errors or artifact_errors:
        parser.error("\n".join(errors + artifact_errors))
    args.out.mkdir(parents=True, exist_ok=True)
    temporary = args.out / ".result.tmp"
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                         encoding="utf-8")
    temporary.replace(args.out / "result.json")

if __name__ == "__main__":
    main()
