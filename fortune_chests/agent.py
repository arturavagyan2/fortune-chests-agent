"""Stable deterministic tool registry shared by CLI and LangGraph; arithmetic stays in Python."""
from .models import DataError
from .reporting import report
from .statistics import analyze


BASE = {"experiment_id": {"type": "string", "description": "Existing SQLite experiment identifier"}}
OPTIONS = {"allow_incomplete": {"type": "boolean", "default": False},
           "assume_iid": {"type": "boolean", "default": False},
           "seed": {"type": "integer", "default": 2026},
           "resamples": {"type": "integer", "minimum": 100, "maximum": 10000, "default": 2000}}
TOOL_DEFINITIONS = [
    {"name": name, "description": description, "parameters": {
        "type": "object", "properties": {**BASE, **(OPTIONS if options else {})},
        "required": ["experiment_id"], "additionalProperties": False}}
    for name, description, options in [
        ("inspect_progress", "Read coverage, gaps, errors, elapsed times and checkpoints.", False),
        ("validate_data", "Inspect SQLite integrity, extraction issues and scope completeness.", False),
        ("calculate_statistics", "Deterministic statistics; refuses incomplete data unless explicitly requested.", True),
        ("generate_report", "Read-only structured report; flags or blocks incomplete samples.", True)]
]


class AgentTools:
    def __init__(self, store):
        self.store = store

    def invoke(self, name, arguments):
        definition = next((d for d in TOOL_DEFINITIONS if d["name"] == name), None)
        if not definition or not isinstance(arguments, dict):
            raise DataError("unknown tool or invalid arguments")
        properties = definition["parameters"]["properties"]
        if set(arguments) - set(properties) or "experiment_id" not in arguments:
            raise DataError("unknown argument or missing experiment_id")
        for key, value in arguments.items():
            required_type = {"string": str, "boolean": bool, "integer": int}[properties[key]["type"]]
            if type(value) is not required_type:
                raise DataError(f"invalid argument type: {key}")
        args = dict(arguments)
        experiment_id = args.pop("experiment_id")
        if name == "inspect_progress":
            return self.store.progress(experiment_id)
        if name == "validate_data":
            return self.store.validate(experiment_id)
        if name == "calculate_statistics":
            return analyze(self.store, experiment_id, **args)
        return report(self.store, experiment_id, **args)
