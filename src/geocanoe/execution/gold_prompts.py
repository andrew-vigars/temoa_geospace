"""Relay Gold's existing CLI input decisions to a UI or terminal, with audits."""
from collections import deque
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

PROMPT_PREFIX = 'GOLD_INPUT_REQUEST='
OUTLIER_PROMPT = 'Continue the schema build and exclude these outliers? [y/n]: '


def request_input(prompt):
    """Emit a machine-readable Gold decision request and read one response.

    Print the reserved prefix plus a JSON prompt to stdout, then read stdin.
    Return stripped response text; missing input raises ``EOFError``. The
    desktop relay recognizes this protocol without parsing ordinary log text.
    """
    print(PROMPT_PREFIX + json.dumps({'prompt': prompt}), flush=True)
    answer = sys.stdin.readline()
    if not answer:
        raise EOFError('No response supplied to the Gold build decision.')
    return answer.strip()


def run_build(command, root, log_path, *, dialog=False, auto_exclude=False):
    """Relay Gold subprocess logs and explicit outlier decisions, preserving audits.

    ``command`` runs in repository ``root`` with piped text streams. ``log_path``
    receives combined output. With ``dialog=True``, requests are relayed to the
    parent UI; otherwise the terminal asks the user. ``auto_exclude=True`` may
    answer only the recognized graph-snap outlier prompt automatically.

    Return the child exit code. Each decision records its response/source and,
    when available, a copied audit CSV and checksum beside the log. Invalid
    yes/no responses fail; exceptions terminate and wait for the child. This
    wrapper builds Gold through the supplied command and does not launch solves
    on its own.
    """
    context: deque[str] = deque(maxlen=25)
    decisions: list[dict[str, Any]] = []
    if type(auto_exclude) is not bool:
        raise ValueError('Auto-exclude outliers must be true or false.')
    with log_path.open('w', encoding='utf-8') as stream:
        with subprocess.Popen(command, cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', bufsize=1) as child:
            assert child.stdout is not None and child.stdin is not None
            try:
                for line in child.stdout:
                    stream.write(line)
                    stream.flush()
                    if not line.startswith(PROMPT_PREFIX):
                        context.append(line.rstrip())
                        print(line, end='', flush=True)
                        continue
                    request = json.loads(line[len(PROMPT_PREFIX):])
                    request['context'] = '\n'.join(context)
                    automatic = auto_exclude and request['prompt'] == OUTLIER_PROMPT
                    if automatic:
                        answer = 'y'
                        message = 'Auto-excluding graph-snap outliers as selected in the experiment settings.\n'
                        print(message, end='', flush=True)
                        stream.write(message)
                    elif dialog:
                        print(PROMPT_PREFIX + json.dumps(request), flush=True)
                        answer = sys.stdin.readline().strip().lower()
                    else:
                        answer = input(request['prompt']).strip().lower()
                    if answer not in {'y', 'yes', 'n', 'no'}:
                        raise ValueError('Gold decision requires an explicit yes or no response.')
                    decision = {**request, 'answer': answer,
                                'decision_source': 'auto_exclude_all' if automatic else 'interactive'}
                    # Preserve each exact audit before another case overwrites it.
                    for text in reversed(context):
                        if text.startswith('Audit written to: '):
                            audit = Path(text.removeprefix('Audit written to: '))
                            if not audit.is_absolute():
                                audit = root / audit
                            if audit.is_file():
                                copy = log_path.with_name(f'{log_path.stem}_decision_{len(decisions) + 1}.csv')
                                copy.write_bytes(audit.read_bytes())
                                decision['audit_path'] = copy.relative_to(root).as_posix()
                                decision['audit_sha256'] = hashlib.sha256(copy.read_bytes()).hexdigest()
                            break
                    decisions.append(decision)
                    log_path.with_suffix('.decisions.json').write_text(json.dumps(decisions, indent=2) + '\n', encoding='utf-8')
                    child.stdin.write(answer + '\n')
                    child.stdin.flush()
                return child.wait()
            except BaseException:
                child.terminate()
                child.wait()
                raise
