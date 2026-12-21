"""Credential redaction and conservative ZIP construction for public deliverables."""
import json
import os
from pathlib import Path
import re
import zipfile

from ..models import DataError

KEY_PATTERN=re.compile(r'\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{16,}')
SENSITIVE_KEYS={'api_key','openai_api_key','authorization','password','secret','access_token','refresh_token'}


def secret_values():
    return [v for k,v in os.environ.items() if v and len(v)>=8 and
            (k.endswith(('_API_KEY','_TOKEN','_PASSWORD','_SECRET')) or k=='OPENAI_API_KEY')]


def redact(value):
    if isinstance(value,dict):
        return {k:('[REDACTED]' if str(k).lower() in SENSITIVE_KEYS else redact(v)) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [redact(x) for x in value]
    if isinstance(value,str):
        for secret in secret_values(): value=value.replace(secret,'[REDACTED]')
        value=KEY_PATTERN.sub('[REDACTED]',value)
        return value
    return value


def credential_found(content):
    if isinstance(content,bytes):
        return any(s.encode() in content for s in secret_values()) or bool(KEY_PATTERN.search(content.decode('utf-8',errors='ignore')))
    return redact(content)!=content


def load_environment(path):
    """Explicit file only; parse assignments without executing shell code."""
    allowed={'OPENAI_API_KEY','OPENAI_MODEL','OPENAI_MAX_OUTPUT_TOKENS'}
    values={}
    for line in Path(path).read_text().splitlines():
        line=line.strip()
        if not line or line.startswith('#'):continue
        if line.startswith('export '):line=line[7:].strip()
        if '=' not in line:raise DataError('Environment file must contain KEY=value assignments')
        key,value=line.split('=',1);key=key.strip();value=value.strip()
        if key not in allowed:raise DataError('Environment file contains an unsupported setting')
        if len(value)>=2 and value[0]=='"' and value[-1]=='"':
            try:value=json.loads(value)
            except ValueError as exc:raise DataError('Invalid quoted environment value') from exc
        elif len(value)>=2 and value[0]=="'" and value[-1]=="'":value=value[1:-1]
        if not value or '\x00' in value or '$(' in value or '`' in value:raise DataError('Invalid environment assignment')
        values[key]=value
    os.environ.update(values)
    return sorted(values)  # names only, never values


def safe_package(project,destination):
    """Allow-list deliverable trees; reject credential bytes before any archive write."""
    project=Path(project).resolve();destination=Path(destination).resolve()
    allowed_trees={'fortune_chests','tests','evidence','example_results'}
    allowed_files={'README.md','OBSERVATION.md','AGENT_ARCHITECTURE.md','REAL_LLM_VERIFICATION.md','EXPERIMENT_RESULTS.md','TEST_RESULTS.md','DEMO_GUIDE.md','DEPLOYMENT.md','SUBMISSION_CHECKLIST.md','INGESTION.md','streamlit_app.py','.streamlit/config.toml',
                   'pyproject.toml','requirements.txt','requirements-dev.txt','requirements-tested.txt','.gitignore'}
    included=[];excluded=[]
    for path in sorted(project.rglob('*')):
        if not path.is_file():continue
        rel=path.relative_to(project)
        if path.is_symlink() or any(x in ('work','.git','.venv','__pycache__') or x.endswith('.egg-info') for x in rel.parts):continue
        if rel.parts[0] not in allowed_trees and str(rel) not in allowed_files:continue
        if any(x.startswith('.env') or x.lower().startswith(('credentials','secrets')) for x in rel.parts) or path.suffix.lower() in ('.pem','.key','.p12','.pfx','.pyc','.lock','.zip') or path.name.endswith(('-wal','-shm')):
            excluded.append(str(rel));continue
        content=path.read_bytes()
        if credential_found(content):raise DataError('Credential scan rejected a deliverable; archive was not written')
        included.append((path,rel))
    temp=destination.with_suffix('.tmp')
    try:
        with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as archive:
            for path,rel in included:archive.write(path,Path(project.name)/rel)
        temp.replace(destination)
    finally:
        if temp.exists():temp.unlink()
    return {'included_files':len(included),'excluded_sensitive_file_names':excluded,'credential_scan':'passed'}
